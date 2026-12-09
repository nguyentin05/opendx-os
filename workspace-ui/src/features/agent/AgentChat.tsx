// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors
import { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { dateTimeFormat } from "../../core/labels";
import {
  AgentClient,
  AgentError,
  Citation,
  CitationPreview,
  Conversation,
  errorMessage,
  Message,
  Result,
} from "./client";
import { AgentIcon, AgentIconButton } from "./AgentIcons";
import { CopyButton, MarkdownRenderer } from "./MarkdownRenderer";
import { SourceViewer } from "./SourceViewer";

const skills = [{ command: "/personal", description: "Tìm trong thư viện cá nhân" }];

export type AgentLayout = "drawer" | "expanded" | "fullscreen";
export type Pending = { query: string; key: string };
export type AgentWindowControls = {
  fullscreen: boolean;
  canExpand: boolean;
  canFullscreen: boolean;
  expanded: boolean;
  onToggleExpand: () => void;
  onToggleFullscreen: () => void;
  onClose: () => void;
};

function mergeMessages(messages: Message[], incoming: Message[]): Message[] {
  const sequences = new Set(incoming.map((message) => message.seq));
  return [
    ...messages.filter((message) => !message.seq || !sequences.has(message.seq)),
    ...incoming,
  ].sort(
    (a, b) =>
      (a.seq || Number.MAX_SAFE_INTEGER) -
      (b.seq || Number.MAX_SAFE_INTEGER),
  );
}

function emptyResultMessage(result: Result, incomplete: boolean) {
  switch (result.reason) {
    case "MODEL_CALL_UNCERTAIN":
      return "Chưa xác định: chưa xác nhận được kết quả gọi mô hình.";
    case "TURN_PENDING":
      return "Lượt hỏi đang chờ";
    case "SEARCH_UNAVAILABLE":
      return "Tìm kiếm tạm thời không khả dụng.";
    case "INVALID_MODEL_OUTPUT":
      return "Mô hình đã phản hồi, nhưng trợ lý không đọc được câu trả lời theo định dạng yêu cầu. Hãy gửi lại câu hỏi.";
    case "INVALID_TOOL_CALL":
      return "Mô hình đã gửi yêu cầu gọi công cụ không hợp lệ. Hãy gửi lại câu hỏi.";
    case "AUTHORIZATION_CHANGED":
      return "Quyền truy cập đã thay đổi. Hãy gửi lại câu hỏi để nhận câu trả lời mới.";
    case "MODEL_INPUT_TOO_LARGE":
      return "Câu hỏi và ngữ cảnh vượt quá giới hạn xử lý. Hãy đặt câu hỏi ngắn hơn.";
    case "MODEL_PROCESSING_DENIED":
      return "Chính sách hiện tại không cho phép xử lý nội dung này. Hãy hỏi thông tin chung hoặc liên hệ quản trị viên.";
  }
  if (result.status === "NO_EVIDENCE")
    return incomplete
      ? "Trợ lý chưa tìm thấy đủ bằng chứng trong các nguồn bạn được xem để trả lời câu hỏi nội bộ. Hãy hỏi cụ thể hơn hoặc thêm tài liệu vào Thư viện cá nhân."
      : "Trợ lý chưa tìm thấy nguồn bạn được xem để trả lời câu hỏi nội bộ. Hãy hỏi cụ thể hơn hoặc thêm tài liệu vào Thư viện cá nhân.";
  return "Chưa có câu trả lời được tạo.";
}

const defaultTitle = "Cuộc trò chuyện riêng";
const defaultTitleEnglish = "Private conversation";
const titleRefreshInterval = 2_000;
const titleRefreshLimit = 135_000;

function isDefaultTitle(title: string | undefined) {
  return title === defaultTitle || title === defaultTitleEnglish;
}

function conversationTitle(title: string) {
  return isDefaultTitle(title) ? defaultTitle : title;
}

const historyDate = new Intl.DateTimeFormat("vi-VN", { dateStyle: "medium" });

function groupHistory(conversations: Conversation[]) {
  const today = new Date();
  const yesterday = new Date(today);
  yesterday.setDate(today.getDate() - 1);
  const groups = new Map<string, Conversation[]>();
  for (const conversation of conversations) {
    const date = conversation.created_at ? new Date(conversation.created_at) : null;
    const day = date?.toDateString();
    const label = day === today.toDateString() ? "Hôm nay"
      : day === yesterday.toDateString() ? "Hôm qua"
      : date && Number.isFinite(date.getTime()) ? historyDate.format(date) : "";
    const entries = groups.get(label) ?? [];
    entries.push(conversation);
    groups.set(label, entries);
  }
  return groups;
}

type CitationRef = { citation: Citation; number: number };
type CitationGroup = { key: string; title: string; refs: CitationRef[] };

function citationDetail(citation: Citation) {
  return [
    citation.section_path,
    citation.pages?.length ? `tr. ${citation.pages.join(", ")}` : "",
  ].filter(Boolean).join(" · ");
}

function citationGroups(citations: Citation[]): CitationGroup[] {
  const groups = new Map<string, CitationGroup>();
  citations.forEach((citation, index) => {
    const key = citation.document_id || citation.title || citation.id || `#${index}`;
    const group = groups.get(key)
      ?? { key, title: citation.title || citation.id || "Trích dẫn", refs: [] };
    group.refs.push({ citation, number: index + 1 });
    groups.set(key, group);
  });
  return [...groups.values()];
}

export function AgentChat({
  token,
  pendingTurns,
  visible = true,
  layout = "drawer",
  windowControls,
}: {
  token: string;
  pendingTurns?: Record<string, Pending>;
  visible?: boolean;
  layout?: AgentLayout;
  windowControls?: AgentWindowControls;
}) {
  const client = useMemo(() => new AgentClient(token), [token]);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [titleWindows, setTitleWindows] = useState<Record<string, number>>({});
  const [cursor, setCursor] = useState<string | null>(null);
  const [selected, setSelected] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const [after, setAfter] = useState<number | null>(null);
  const [question, setQuestion] = useState("");
  const [showSkills, setShowSkills] = useState(false);
  const suggestions = showSkills && question.startsWith("/")
    ? skills.filter(({ command }) => command.startsWith(question))
    : [];
  const [pending, setPending] = useState<Pending | null>(null);
  const [recoveredKey, setRecoveredKey] = useState<string>();
  const [listLoading, setListLoading] = useState(false);
  const [transcriptLoading, setTranscriptLoading] = useState(false);
  const [waiting, setWaiting] = useState(false);
  const [narrowHistory, setNarrowHistory] = useState(false);
  const [wideHistory, setWideHistory] = useState(true);
  const fullscreen = layout === "fullscreen";
  const showHistory = fullscreen ? wideHistory : narrowHistory;
  const [menuOpen, setMenuOpen] = useState(false);
  const header = useRef<HTMLElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const removeAction = useRef<HTMLButtonElement>(null);
  const menuID = useId();
  const menuButton = () => menu.current?.querySelector("button");
  const [showLatest, setShowLatest] = useState(false);
  const transcript = useRef<HTMLDivElement>(null);
  const composer = useRef<HTMLTextAreaElement>(null);
  const draftRevision = useRef(0);
  function selectSkill(command: string) {
    draftRevision.current++;
    setQuestion(command + " ");
    setShowSkills(false);
    composer.current?.focus();
  }
  const composing = useRef(false);
  const followLatest = useRef(true);
  const historyID = useId();
  const questionID = useId();
  const showChat = !showHistory || fullscreen;
  const [listReady, setListReady] = useState(false);
  const [transcriptReady, setTranscriptReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [preview, setPreview] = useState<CitationPreview | null>(null);
  const [previewError, setPreviewError] = useState("");
  const [source, setSource] = useState<Blob | null>(null);
  const [sourceLoading, setSourceLoading] = useState(false);
  const [sourceError, setSourceError] = useState(false);
  const scope = useRef(new AbortController());
  const pendingByConversation = useRef<Record<string, Pending>>(
    pendingTurns ?? {},
  );
  const previewRequest = useRef(0);
  const previewSource = useRef<HTMLButtonElement | null>(null);
  const activeConversation = conversations.find((conversation) => conversation.id === selected);
  const pendingTitleUntil = isDefaultTitle(activeConversation?.title) ? titleWindows[selected] : undefined;
  const wasVisible = useRef(visible);
  const latestSeq = useRef(0);
  // A recovered turn has no sequence until replay completes. Keep any matching
  // canonical question visible while the server checks the key.
  const awaitingReplay = waiting && pending && pending.key === recoveredKey
    && messages.some((message) => message.role.toLowerCase() === "user" && message.content === pending.query);

  const clearPreview = useCallback(() => {
    previewRequest.current++;
    previewSource.current = null;
    setPreview(null);
    setPreviewError("");
    setSource(null);
    setSourceLoading(false);
    setSourceError(false);
  }, []);

  const updateTitle = useCallback((id: string, title: string | undefined) => {
    if (!title || isDefaultTitle(title)) return;
    setConversations((current) => current.map((conversation) =>
      conversation.id === id && conversation.title !== title ? { ...conversation, title } : conversation
    ));
  }, []);

  const fullscreenMode = windowControls?.fullscreen ?? fullscreen;
  useLayoutEffect(() => {
    if (!fullscreenMode) setWideHistory(true);
  }, [fullscreenMode]);

  useLayoutEffect(() => {
    if (visible && document.activeElement === document.body) {
      header.current?.querySelector<HTMLButtonElement>(".agent-close")?.focus();
    }
  }, [visible]);

  useEffect(() => {
    if (!menuOpen) return;
    removeAction.current?.focus();
    function outside(event: PointerEvent) {
      if (!menu.current?.contains(event.target as Node)) {
        menuButton()?.focus();
        setMenuOpen(false);
      }
    }
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [menuOpen]);

  useLayoutEffect(() => {
    latestSeq.current = messages.reduce((latest, message) => Math.max(latest, message.seq), 0);
  }, [messages]);

  useLayoutEffect(() => {
    const reopening = visible && !wasVisible.current;
    wasVisible.current = visible;
    if (!visible || !selected || !transcriptReady) return;
    const deadline = pendingTitleUntil && pendingTitleUntil > Date.now() ? pendingTitleUntil : 0;
    if (!deadline && !reopening) return;

    const thread = scope.current.signal;
    const controller = new AbortController();
    let next: ReturnType<typeof setTimeout> | undefined;
    const expires = setTimeout(() => controller.abort(), deadline ? deadline - Date.now() : 10_000);
    const active = () => !thread.aborted && !controller.signal.aborted
      && (!deadline || Date.now() < deadline);
    async function readTitle() {
      try {
        const { title } = await client.transcript(selected, controller.signal, latestSeq.current);
        if (!active()) return;
        if (title && !isDefaultTitle(title)) {
          updateTitle(selected, title);
          return;
        }
      } catch (error) {
        if (!active()) return;
        if (error instanceof AgentError && [401, 403, 404].includes(error.status)) {
          if (deadline) setTitleWindows((current) => ({ ...current, [selected]: 0 }));
          return;
        }
      }
      if (active() && Date.now() + titleRefreshInterval < deadline) {
        next = setTimeout(() => void readTitle(), titleRefreshInterval);
      }
    }

    void readTitle();
    return () => {
      controller.abort();
      clearTimeout(expires);
      clearTimeout(next);
    };
  }, [client, pendingTitleUntil, selected, transcriptReady, updateTitle, visible]);
  function scrollLatest() {
    followLatest.current = true;
    setShowLatest(false);
    if (transcript.current) transcript.current.scrollTop = transcript.current.scrollHeight;
  }

  useLayoutEffect(() => {
    if (visible && showChat && followLatest.current && transcript.current) {
      transcript.current.scrollTop = transcript.current.scrollHeight;
    }
  }, [messages, waiting, visible, showChat]);

  useLayoutEffect(() => {
    const field = composer.current;
    const box = field?.parentElement;
    if (!visible || !showChat || !field || !box) return;
    const fit = () => {
      field.style.height = "auto";
      field.style.height = `${field.scrollHeight + 2}px`;
    };
    fit();
    if (typeof ResizeObserver !== "function") return;
    let width = box.clientWidth;
    const observer = new ResizeObserver(() => {
      if (box.clientWidth === width) return;
      width = box.clientWidth;
      fit();
    });
    observer.observe(box);
    return () => observer.disconnect();
  }, [question, selected, visible, showChat, layout]);

  useEffect(() => {
    if (visible) return;
    setMenuOpen(false);
    // Reopening a protected preview requires a fresh authorization check.
    clearPreview();
  }, [visible, clearPreview]);

  useEffect(() => {
    const controller = new AbortController();
    scope.current = controller;
    setConversations([]);
    setTitleWindows({});
    setListReady(false);
    setSelected("");
    setListLoading(true);
    void client
      .list(controller.signal)
      .then((r) => {
        if (!controller.signal.aborted) {
          setConversations(r.conversations);
          setListReady(true);
          setCursor(r.next_cursor);
        }
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(errorMessage(e));
      })
      .finally(() => {
        if (!controller.signal.aborted) setListLoading(false);
      });
    return () => {
      controller.abort();
      scope.current.abort();
    };
  }, [client]);
  const choose = (id: string) => {
    if (!fullscreen) setNarrowHistory(false);
    setMenuOpen(false);
    clearPreview();
    if (id === selected && (transcriptReady || transcriptLoading)) return;

    scope.current.abort();
    const controller = new AbortController();
    scope.current = controller;
    setSelected(id);
    followLatest.current = true;
    setShowLatest(false);
    setWaiting(false);
    setMessages([]);
    setTranscriptReady(false);
    setAfter(null);
    const savedTurn = pendingByConversation.current[id];
    setPending(savedTurn ?? null);
    setRecoveredKey(savedTurn?.key);
    setQuestion(savedTurn?.query ?? "");
    setError("");
    setBusy(false);
    setListLoading(false);
    setTranscriptLoading(true);
    void client
      .transcript(id, controller.signal)
      .then((r) => {
        if (!controller.signal.aborted) {
          updateTitle(id, r.title);
          setMessages(r.messages);
          setAfter(r.next_after_seq);
          setTranscriptReady(true);
        }
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(errorMessage(e));
      })
      .finally(() => {
        if (!controller.signal.aborted) setTranscriptLoading(false);
      });
  };
  const run = async (fn: (signal: AbortSignal) => Promise<void>) => {
    const signal = scope.current.signal;
    setBusy(true);
    setError("");
    try {
      await fn(signal);
    } catch (e) {
      if (!signal.aborted) setError(errorMessage(e));
    } finally {
      if (!signal.aborted) setBusy(false);
    }
  };
  const send = () => {
    const query = question.trim();
    if (
      !query ||
      !selected ||
      busy ||
      !transcriptReady ||
      (pending && pending.query !== query)
    )
      return;
    const turn =
      pending?.query === query ? pending : { query, key: crypto.randomUUID() };
    const revision = draftRevision.current;
    scrollLatest();
    setQuestion("");
    setWaiting(true);
    setPending(turn);
    pendingByConversation.current[selected] = turn;
    void run(async (signal) => {
      let accepted = false;
      try {
        const result = await client.send(
          selected,
          turn.query,
          turn.key,
          signal,
        );
        if (signal.aborted) return;
        if (result.reason === "TURN_PENDING") {
          setError(
            "Lượt hỏi này đang chờ. Hãy gửi lại đúng câu hỏi để kiểm tra kết quả.",
          );
          return;
        }
        if (result.reason === "MODEL_CALL_UNCERTAIN" && !result.message_seq) {
          setError(emptyResultMessage(result, false));
          return;
        }
        delete pendingByConversation.current[selected];
        setPending(null);
        if (result.reason === "AUTHORIZATION_CHANGED" && !result.message_seq) {
          setError(emptyResultMessage(result, false));
          return;
        }
        if (result.message_seq === 2 && result.status === "ANSWERED"
          && !messages.some((message) => message.seq === 2)
          && isDefaultTitle(activeConversation?.title)) {
          setTitleWindows((current) => selected in current
            ? current : { ...current, [selected]: Date.now() + titleRefreshLimit });
        }
        setMessages((messages) =>
          mergeMessages(messages, [
            {
              id: turn.key + "u",
              seq: result.message_seq ? result.message_seq - 1 : 0,
              role: "USER",
              content: turn.query,
              status: "COMPLETE",
            },
            {
              id: turn.key + "a",
              seq: result.message_seq ?? 0,
              role: "ASSISTANT",
              content: result.answer ?? "",
              status: "COMPLETE",
              response: result,
            },
          ]),
        );
        accepted = true;
      } catch (e) {
        if (!signal.aborted) {
          setError(
            e instanceof TypeError
              ? "Chưa xác định: yêu cầu có thể đã được xử lý. Hãy gửi lại đúng câu hỏi để kiểm tra kết quả."
              : errorMessage(e),
          );
        }
      } finally {
        if (!signal.aborted) {
          if (!accepted && draftRevision.current === revision) setQuestion(question);
          setWaiting(false);
        }
      }
    });
  };
  const showCitation = (citation: Citation, source: HTMLButtonElement) => {
    previewSource.current = source;
    const request = ++previewRequest.current;
    setPreview(null);
    setPreviewError("");
    setSource(null);
    setSourceLoading(false);
    setSourceError(false);
    const signal = scope.current.signal;
    const openable = (value: CitationPreview) =>
      Boolean(value.read_role) &&
      (value.media_type === "application/pdf" || value.media_type === "text/markdown") &&
      Boolean(value.document_id);
    void client
      .preview(selected, citation.url, signal)
      .then(async (value) => {
        if (signal.aborted || request !== previewRequest.current) return;
        setPreview(value);
        if (!openable(value)) return;
        setSourceLoading(true);
        try {
          const blob = await client.original(value.document_id, value.read_role!, signal);
          if (signal.aborted || request !== previewRequest.current) return;
          setSource(blob);
        } catch {
          if (signal.aborted || request !== previewRequest.current) return;
          setSourceError(true);
        } finally {
          if (!signal.aborted && request === previewRequest.current) setSourceLoading(false);
        }
      })
      .catch(() => {
        if (!signal.aborted && request === previewRequest.current)
          setPreviewError(
            "Trích dẫn này không khả dụng hoặc quyền truy cập đã thay đổi.",
          );
      });
  };
  function createConversation() {
    void run(async (signal) => {
      const conversation = await client.create(signal);
      if (!signal.aborted) {
        setConversations((current) => [conversation, ...current]);
        choose(conversation.id);
      }
    });
  }

  function deleteConversation() {
    void run(async (signal) => {
      await client.delete(selected, signal);
      if (!signal.aborted) {
        setConversations((current) => current.filter((conversation) => conversation.id !== selected));
        delete pendingByConversation.current[selected];
        setTitleWindows(({ [selected]: _deleted, ...current }) => current);
        setPending(null);
        setQuestion("");
        clearPreview();
        scope.current.abort();
        scope.current = new AbortController();
        setBusy(false);
        setSelected("");
        setMessages([]);
        setNarrowHistory(false);
      }
    });
  }

  return (
    <section className="agent-chat">
      <header className="agent-chat-header" ref={header}>
        <span className="agent-mark" aria-hidden="true">AI</span>
        <div className="agent-heading">
          <span className="agent-name">Trợ lý AI</span>
          {activeConversation && <h1 title={conversationTitle(activeConversation.title)}>{conversationTitle(activeConversation.title)}</h1>}
        </div>
        <div className="agent-toolbar" role="group" aria-label="Điều khiển trợ lý">
          <AgentIconButton icon="history" label="Lịch sử trò chuyện" aria-controls={historyID} aria-expanded={showHistory}
            onClick={() => fullscreen ? setWideHistory(!showHistory) : setNarrowHistory(!showHistory)} />
          <AgentIconButton icon="new" label="Cuộc trò chuyện mới" disabled={busy || listLoading} onClick={createConversation} />
          {windowControls?.canExpand && !windowControls.fullscreen &&
            <AgentIconButton icon={windowControls.expanded ? "restore" : "expand"}
              label={windowControls.expanded ? "Thu gọn trợ lý" : "Mở rộng trợ lý"} onClick={windowControls.onToggleExpand} />}
          {windowControls?.canFullscreen &&
            <AgentIconButton icon={windowControls.fullscreen ? "exit" : "fullscreen"}
              label={windowControls.fullscreen ? "Thoát toàn màn hình" : "Toàn màn hình"} onClick={windowControls.onToggleFullscreen} />}
          <div className="agent-overflow" ref={menu} onBlur={(event) => {
            if (!event.currentTarget.contains(event.relatedTarget)) setMenuOpen(false);
          }} onKeyDown={(event) => {
            if (event.key === "Escape" && menuOpen && !event.nativeEvent.isComposing) {
              event.preventDefault();
              setMenuOpen(false);
              menuButton()?.focus();
            }
          }}>
            <AgentIconButton icon="more" label="Tuỳ chọn cuộc trò chuyện" aria-expanded={menuOpen}
              aria-controls={menuID} disabled={!selected || busy} onClick={() => setMenuOpen(!menuOpen)} />
            <div className="agent-popover" id={menuID} hidden={!menuOpen}>
              <button type="button" ref={removeAction} onClick={() => {
                setMenuOpen(false);
                menuButton()?.focus();
                if (window.confirm("Xoá cuộc trò chuyện này?")) deleteConversation();
              }}>Xoá cuộc trò chuyện</button>
            </div>
          </div>
          {windowControls && <AgentIconButton className="agent-close" icon="close" label="Đóng trợ lý" onClick={windowControls.onClose} />}
        </div>
      </header>
      {error && <p className="agent-error" role="alert">{error}</p>}
      <div className={`agent-chat-body agent-chat-${layout}`}>
        <aside className="agent-history" id={historyID} aria-label="Lịch sử trò chuyện" hidden={!showHistory}>
          <button type="button" disabled={busy || listLoading} onClick={createConversation}>Bắt đầu cuộc trò chuyện</button>
          {listLoading && <p role="status">Đang tải cuộc trò chuyện…</p>}
          {!listLoading && listReady && !conversations.length && <p>Chưa có cuộc trò chuyện nào.</p>}
          {[...groupHistory(conversations)].map(([date, entries]) => (
            <div key={date}>
              {date && <h2>{date}</h2>}
              <ul className="agent-conversations">
                {entries.map((conversation) => (
                  <li key={conversation.id}>
                    <button type="button" aria-current={selected === conversation.id ? "page" : undefined}
                      title={conversationTitle(conversation.title)}
                      aria-label={conversation.created_at && Number.isFinite(Date.parse(conversation.created_at))
                        ? `${conversationTitle(conversation.title)} · ${dateTimeFormat.format(new Date(conversation.created_at))}`
                        : conversationTitle(conversation.title)}
                      onClick={() => choose(conversation.id)}>
                      <AgentIcon name="chat" />
                      <span>{conversationTitle(conversation.title)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ))}
          {cursor && (
            <button type="button" disabled={busy} onClick={() => void run(async (signal) => {
              const page = await client.list(signal, cursor);
              if (!signal.aborted) {
                setConversations((current) => [...current, ...page.conversations]);
                setCursor(page.next_cursor);
              }
            })}>
              Tải thêm cuộc trò chuyện
            </button>
          )}
        </aside>
        <div className="agent-thread" hidden={!showChat}>
          {!selected ? <div className="agent-welcome">
            <span className="agent-mark" aria-hidden="true">AI</span>
            <h2>Trợ lý có thể giúp gì cho bạn?</h2>
            <button type="button" disabled={busy || listLoading} onClick={createConversation}>Bắt đầu cuộc trò chuyện</button>
          </div> : (
            <>
              <div className="agent-transcript" ref={transcript} role="region"
                aria-label="Nội dung trao đổi" tabIndex={0}
                onScroll={(event) => {
                  const { scrollHeight, clientHeight, scrollTop } = event.currentTarget;
                  followLatest.current = scrollHeight - clientHeight - scrollTop <= 80;
                  setShowLatest(!followLatest.current);
                }}>
                <div className="agent-transcript-content">
                  {transcriptLoading && <p role="status">Đang tải nội dung trao đổi…</p>}
                  {transcriptReady && !messages.length && !waiting && <p>Chưa có tin nhắn nào.</p>}
                  <ol className="agent-messages">
                    {messages.map((message) => {
                      const role = message.role.toLowerCase();
                      const result = role === "assistant" ? message.response : undefined;
                      const answer = result?.answer ?? (result ? "" : message.content);
                      const incomplete = result?.warnings?.includes("SEARCH_INCOMPLETE") ?? false;
                      const citations = (result?.citations ?? []).filter(
                        (citation): citation is Citation & { id: string } => Boolean(citation.id),
                      );
                      const citationMap = Object.fromEntries(
                        citations.map((citation) => [citation.id, citation]),
                      );
                      const references = result?.citations ?? [];
                      const sourceGroups = citationGroups(references);
                      return (
                        <li key={message.id} className={role === "user" ? "agent-user-message" : "agent-message"}>
                          {role === "assistant" && <span className="agent-mark agent-avatar" aria-hidden="true">AI</span>}
                          <div className="agent-message-content">
                            <span className="agent-sr-only">{role === "user" ? "Bạn" : role === "assistant" ? "Trợ lý" : "Tin nhắn"}</span>
                            {role === "assistant" && answer
                              ? <MarkdownRenderer content={answer} citations={citationMap}
                                  onCitation={(citation, source) => showCitation(citation, source)} />
                              : <p className="agent-plain">{result ? emptyResultMessage(result, incomplete) : message.content}</p>}
                            {incomplete && <p>Một số nguồn chưa tìm được. Hãy thử lại.</p>}
                            {references.length > 0 && (
                              <div className="agent-citations">
                                <p>Nguồn</p>
                                {sourceGroups.map((group) => (
                                  <div className="agent-source-group" key={group.key}>
                                    <p className="agent-source-title">
                                      <AgentIcon name="file" />
                                      <span>{group.title}</span>
                                    </p>
                                    <div className="agent-source-refs">
                                      {group.refs.map(({ citation, number }) => {
                                        const detail = citationDetail(citation);
                                        return (
                                          <button className="agent-source-ref" type="button" key={number}
                                            aria-label={`Nguồn ${number}: ${citation.title || "Trích dẫn"}`}
                                            aria-description="Xem trích dẫn tài liệu"
                                            onClick={(event) => showCitation(citation, event.currentTarget)}>
                                            <strong>{number}</strong>
                                            {detail && <span>{detail}</span>}
                                          </button>
                                        );
                                      })}
                                    </div>
                                  </div>
                                ))}
                              </div>
                            )}
                            {role === "assistant" && answer &&
                              <CopyButton label="Sao chép câu trả lời" text={() => answer} />}
                          </div>
                        </li>
                      );
                    })}
                    {waiting && pending && (
                      <>
                        {!awaitingReplay && <li className="agent-user-message">
                          <span className="agent-sr-only">Bạn</span>
                          <p className="agent-plain">{pending.query}</p>
                        </li>}
                        <li className="agent-message">
                          <span className="agent-mark agent-avatar" aria-hidden="true">AI</span>
                          <div className="agent-waiting" role="status" aria-label="Đang chờ trợ lý trả lời…">
                            <span className="agent-sr-only">Đang chờ trợ lý trả lời…</span>
                            <span aria-hidden="true"><i /><i /><i /></span>
                          </div>
                        </li>
                      </>
                    )}
                  </ol>
                  {after !== null && (
                    <button type="button" disabled={busy} onClick={() => void run(async (signal) => {
                      const page = await client.transcript(selected, signal, after);
                      if (!signal.aborted) {
                        updateTitle(selected, page.title);
                        setMessages((current) => mergeMessages(current, page.messages));
                        setAfter(page.next_after_seq);
                      }
                    })}>
                      Tải thêm tin nhắn
                    </button>
                  )}
                </div>
              </div>
              {showLatest && <button type="button" className="agent-latest" onClick={scrollLatest}>Đến tin nhắn mới nhất</button>}
              {previewError && <p className="agent-preview-error" role="alert">{previewError}</p>}
              {sourceLoading && <p className="agent-preview-status" role="status">Đang mở tài liệu…</p>}
              {preview && source && (
                <SourceViewer blob={source} preview={preview} onClose={() => {
                  previewSource.current?.focus();
                  clearPreview();
                }} />
              )}
              {preview && !source && !sourceLoading && (
                <aside className="agent-preview" aria-label="Trích dẫn tài liệu">
                  <div className="agent-preview-heading">
                    <h3>{preview.title}</h3>
                    <AgentIconButton icon="close" label="Đóng trích dẫn" onClick={() => {
                      previewSource.current?.focus();
                      clearPreview();
                    }} />
                  </div>
                  <p>{preview.snippet}</p>
                  {sourceError && <p>Không mở được tệp gốc; đang hiển thị đoạn trích.</p>}
                </aside>
              )}
              <div className="agent-composer" onBlur={(event) => {
                if (!event.currentTarget.contains(event.relatedTarget)) setShowSkills(false);
              }}>
                {pending && !waiting && (
                  <div className="agent-actions">
                    {pending.query !== question.trim() && <button type="button" disabled={busy} onClick={() => {
                      setQuestion(pending.query);
                      composer.current?.focus();
                    }}>Khôi phục câu hỏi đang chờ</button>}
                    <button type="button" disabled={busy} onClick={() => {
                      delete pendingByConversation.current[selected];
                      setPending(null);
                    }}>Bỏ lượt hỏi đang chờ</button>
                  </div>
                )}
                {suggestions.length > 0 && (
                  <div className="agent-skill-suggestions" role="group" aria-label="Gợi ý kỹ năng">
                    {suggestions.map(({ command, description }) => (
                      <button key={command} type="button" onClick={() => selectSkill(command)}>
                        <strong>{command}</strong> {description}
                      </button>
                    ))}
                  </div>
                )}
                <div className="agent-composer-input">
                  <label className="agent-sr-only" htmlFor={questionID}>Câu hỏi</label>
                  <textarea id={questionID} ref={composer} rows={1} maxLength={2000} value={question}
                    placeholder="Hỏi trợ lý bất kỳ điều gì..."
                    onChange={(event) => {
                      draftRevision.current++;
                      setShowSkills(true);
                      setQuestion(event.target.value);
                    }}
                    onCompositionStart={() => { composing.current = true; }}
                    onCompositionEnd={() => { composing.current = false; }}
                    onBlur={() => { composing.current = false; }}
                    onKeyDown={(event) => {
                      if (composing.current || event.nativeEvent.isComposing || event.keyCode === 229) return;
                      if (suggestions.length && event.key === "Escape") {
                        event.stopPropagation();
                        setShowSkills(false);
                        return;
                      }
                      if (event.shiftKey || event.key !== "Enter") return;
                      if (suggestions.length) {
                        event.preventDefault();
                        if (!event.repeat) selectSkill(suggestions[0].command);
                        return;
                      }
                      event.preventDefault();
                      if (!event.repeat) send();
                    }} />
                  <AgentIconButton icon="send" className="agent-send"
                    label={pending && !waiting ? "Thử lại" : "Gửi"} disabled={
                      busy || !transcriptReady || !question.trim() || Boolean(pending && pending.query !== question.trim())
                    } onClick={send} />
                </div>
                <p className="agent-disclaimer">AI có thể mắc lỗi. Hãy kiểm tra thông tin quan trọng.</p>
              </div>
            </>
          )}
        </div>
      </div>
    </section>
  );
}
