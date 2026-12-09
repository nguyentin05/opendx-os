// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors
// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { AgentChat } from "./AgentChat";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});
it("continues a conversation with cited answers and safely handles denied previews", async () => {
  const calls: { url: string; init?: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      calls.push({ url, init });
      if (url.includes("/citations/")) return new Response("", { status: 404 });
      if (init?.method === "POST")
        return Response.json({
          status: "ANSWERED",
          answer: "## Across apps",
          reason: null,
          citations: [
            {
              title: "Policy",
              url: "/api/cap/ai/conversations/c1/citations/k?document_id=d&version_id=v&message_seq=2",
            },
          ],
          message_seq: 2,
        });
      if (url.endsWith("/c1"))
        return Response.json({ messages: [], next_after_seq: null });
      return Response.json({
        conversations: [{ id: "c1", title: "Existing" }],
        next_cursor: null,
      });
    }),
  );
  render(<AgentChat token="token" />);
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  fireEvent.click(await screen.findByRole("button", { name: "Existing" }));
  fireEvent.change(await screen.findByLabelText("Câu hỏi"), {
    target: { value: "What changed?" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Gửi" }));
  await screen.findByRole("heading", { name: "Across apps" });
  fireEvent.click(screen.getByRole("button", { name: "Nguồn 1: Policy" }));
  await screen.findByText(/Trích dẫn này không khả dụng/);
  expect(screen.queryByRole("combobox")).toBeNull();
  expect(
    calls.every(
      (c) => new Headers(c.init?.headers).get("X-Hasura-Role") === null,
    ),
  ).toBe(true);
});
it("dismisses an authenticated citation preview and clears it on thread selection", async () => {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url.includes("/citations/")) {
      expect(new Headers(init?.headers).get("Authorization")).toBe("Bearer token");
      return Response.json({ title: "Source excerpt", snippet: "Protected text" });
    }
    if (url.endsWith("/c1")) return Response.json({
      next_after_seq: null,
      messages: [{ id: "answer", seq: 2, role: "ASSISTANT", response: {
        status: "ANSWERED", answer: "A reply", citations: [{
          title: "Source",
          url: "/api/cap/ai/conversations/c1/citations/k?document_id=d&version_id=v&message_seq=2",
        }],
      } }],
    });
    if (url.endsWith("/c2")) return Response.json({ messages: [], next_after_seq: null });
    return Response.json({
      conversations: [{ id: "c1", title: "First" }, { id: "c2", title: "Second" }], next_cursor: null,
    });
  }));
  render(<AgentChat token="token" />);
  const history = screen.getByRole("button", { name: "Lịch sử trò chuyện" });
  fireEvent.click(history);
  fireEvent.click(await screen.findByRole("button", { name: "First" }));
  expect(await screen.findByText("Nguồn")).toBeTruthy();
  const source = screen.getByRole("button", { name: "Nguồn 1: Source" });
  expect(source.getAttribute("aria-description")).toBe("Xem trích dẫn tài liệu");
  fireEvent.click(source);
  await screen.findByText("Protected text");
  fireEvent.click(screen.getByRole("button", { name: "Đóng trích dẫn" }));
  expect(screen.queryByText("Protected text")).toBeNull();
  expect(document.activeElement).toBe(source);
  fireEvent.click(source);
  await screen.findByText("Protected text");
  fireEvent.click(history);
  fireEvent.click(screen.getByRole("button", { name: "Second" }));
  await screen.findByText("Chưa có tin nhắn nào.");
  expect(screen.queryByText("Protected text")).toBeNull();
});
it("opens a Markdown original with the named role and marks the cited paragraph", async () => {
  const originals: RequestInit[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url.endsWith("/documents/d/original")) {
      originals.push(init ?? {});
      return new Response("# Intro\n\nFirst part.\n\n## Safety\n\nClose the valve before you start.\n");
    }
    if (url.includes("/citations/")) return Response.json({
      title: "Handbook", snippet: "Close the valve before you start.", section_path: ["Safety"],
      document_id: "d", version_id: "v", media_type: "text/markdown",
      positions: [{ provenance: "STRUCTURE" }], read_role: "role_reader",
    });
    if (url.endsWith("/c1")) return Response.json({
      next_after_seq: null,
      messages: [{ id: "answer", seq: 2, role: "ASSISTANT", response: {
        status: "ANSWERED", answer: "A reply", citations: [{
          title: "Handbook",
          url: "/api/cap/ai/conversations/c1/citations/k?document_id=d&version_id=v&message_seq=2",
        }],
      } }],
    });
    return Response.json({ conversations: [{ id: "c1", title: "First" }], next_cursor: null });
  }));
  render(<AgentChat token="token" />);
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  fireEvent.click(await screen.findByRole("button", { name: "First" }));
  fireEvent.click(await screen.findByRole("button", { name: "Nguồn 1: Handbook" }));
  const viewer = await screen.findByRole("complementary", { name: "Tài liệu gốc" });
  const cited = await within(viewer).findByText("Close the valve before you start.");
  await waitFor(() => expect(cited.classList.contains("source-hit")).toBe(true));
  expect(within(viewer).getByText("First part.").classList.contains("source-hit")).toBe(false);
  expect(new Headers(originals[0].headers).get("X-Hasura-Role")).toBe("role_reader");
  fireEvent.click(within(viewer).getByRole("button", { name: "Đóng tài liệu" }));
  expect(screen.queryByRole("complementary", { name: "Tài liệu gốc" })).toBeNull();
});

const inlineKey = "33333333-3333-4333-8333-333333333333";

function inlineCitationThread(answer: string) {
  return { status: "ANSWERED", answer, message_seq: 2, citations: [{
    id: inlineKey,
    title: "Safety handbook",
    section_path: "Safety > Valves",
    snippet: "Wear gloves.",
    url: `/api/cap/ai/conversations/c1/citations/${inlineKey}?document_id=d&version_id=v&message_seq=2`,
  }] };
}

async function openInlineThread(response: object) {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    if (String(input).endsWith("/c1"))
      return Response.json({ messages: [
        { id: "a", seq: 2, role: "ASSISTANT", status: "COMPLETE", content: "", response },
      ], next_after_seq: null });
    return Response.json({ conversations: [{ id: "c1", title: "Existing" }], next_cursor: null });
  }));
  render(<AgentChat token="token" />);
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  fireEvent.click(await screen.findByRole("button", { name: "Existing" }));
}

it("keeps the source list visible alongside an inline citation link", async () => {
  await openInlineThread(inlineCitationThread(
    `Wear gloves ([Valves](#cite-${inlineKey})).`,
  ));
  const valves = await screen.findByRole("button", { name: "Valves" });
  expect(valves.getAttribute("title")).toBe("Safety handbook — Safety > Valves");
  expect(await screen.findByText("Nguồn")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Nguồn 1: Safety handbook" })).toBeTruthy();
});

it("keeps the source list when the answer has no inline links", async () => {
  await openInlineThread(inlineCitationThread("Wear gloves."));
  expect(await screen.findByText("Nguồn")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Nguồn 1: Safety handbook" })).toBeTruthy();
});

it("groups citations of one document under a single source title", async () => {
  const secondKey = "44444444-4444-4444-8444-444444444444";
  await openInlineThread({
    status: "ANSWERED", answer: "Wear gloves.", message_seq: 2,
    citations: [
      { ...inlineCitationThread("").citations[0], document_id: "doc-1" },
      {
        id: secondKey,
        title: "Safety handbook",
        document_id: "doc-1",
        section_path: "Safety > Gloves",
        pages: [4],
        snippet: "Wear rated gloves.",
        url: `/api/cap/ai/conversations/c1/citations/${secondKey}?document_id=d&version_id=v&message_seq=2`,
      },
    ],
  });
  expect(await screen.findByText("Nguồn")).toBeTruthy();
  expect(screen.getAllByText("Safety handbook")).toHaveLength(1);
  const first = screen.getByRole("button", { name: "Nguồn 1: Safety handbook" });
  const second = screen.getByRole("button", { name: "Nguồn 2: Safety handbook" });
  expect(first.textContent).toBe("1Safety > Valves");
  expect(second.textContent).toBe("2Safety > Gloves · tr. 4");
  expect(first.getAttribute("aria-description")).toBe("Xem trích dẫn tài liệu");
});

it("numbers numeric citation chips and groups one document in the source list", async () => {
  const requested: string[] = [];
  const keyA = "55555555-5555-4555-8555-555555555555";
  const keyB = "66666666-6666-4666-8666-666666666666";
  const url = (key: string) =>
    `/api/cap/ai/conversations/c1/citations/${key}?document_id=d&version_id=v&message_seq=2`;
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const target = String(input);
    if (target.includes("/citations/")) {
      requested.push(target);
      return Response.json({ title: "Safety handbook", snippet: "Wear rated gloves." });
    }
    if (target.endsWith("/c1"))
      return Response.json({ messages: [
        { id: "a", seq: 2, role: "ASSISTANT", status: "COMPLETE", content: "",
          response: {
            status: "ANSWERED", message_seq: 2,
            answer: `Wear gloves [1](#cite-${keyA}) and check logs [2](#cite-${keyB}).`,
            citations: [
              { id: keyA, title: "Safety handbook", document_id: "doc-1",
                section_path: "Safety > Valves", url: url(keyA) },
              { id: keyB, title: "Safety handbook", document_id: "doc-1",
                section_path: "Safety > Gloves", pages: [2], url: url(keyB) },
            ],
          } },
      ], next_after_seq: null });
    return Response.json({ conversations: [{ id: "c1", title: "Existing" }], next_cursor: null });
  }));
  render(<AgentChat token="token" />);
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  fireEvent.click(await screen.findByRole("button", { name: "Existing" }));
  expect(await screen.findByText("Nguồn")).toBeTruthy();
  expect(screen.getAllByText("Safety handbook")).toHaveLength(1);
  const sourceList = screen.getByText("Nguồn").closest(".agent-citations") as HTMLElement;
  const refs = within(sourceList).getAllByRole("button");
  expect(refs.map((ref) => ref.getAttribute("aria-label"))).toEqual([
    "Nguồn 1: Safety handbook",
    "Nguồn 2: Safety handbook",
  ]);
  fireEvent.click(within(sourceList).getByRole("button", { name: "Nguồn 2: Safety handbook" }));
  expect(await screen.findByText("Wear rated gloves.")).toBeTruthy();
  expect(requested).toEqual([url(keyB)]);
});

it("opens the citation preview from an inline chip", async () => {
  const requested: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.includes("/citations/")) {
      requested.push(url);
      return Response.json({ title: "Safety handbook", snippet: "Wear rated gloves." });
    }
    if (url.endsWith("/c1"))
      return Response.json({ messages: [
        { id: "a", seq: 2, role: "ASSISTANT", status: "COMPLETE", content: "",
          response: inlineCitationThread(`Wear gloves ([Valves](#cite-${inlineKey})).`) },
      ], next_after_seq: null });
    return Response.json({ conversations: [{ id: "c1", title: "Existing" }], next_cursor: null });
  }));
  render(<AgentChat token="token" />);
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  fireEvent.click(await screen.findByRole("button", { name: "Existing" }));
  fireEvent.click(await screen.findByRole("button", { name: "Valves" }));
  expect(await screen.findByText("Wear rated gloves.")).toBeTruthy();
  expect(requested).toEqual([
    `/api/cap/ai/conversations/c1/citations/${inlineKey}?document_id=d&version_id=v&message_seq=2`,
  ]);
});

it("does not display a delayed response after unmount", async () => {
  let resolve!: (r: Response) => void;
  vi.stubGlobal(
    "fetch",
    vi.fn(
      () =>
        new Promise<Response>((r) => {
          resolve = r;
        }),
    ),
  );
  const view = render(<AgentChat token="token" />);
  view.unmount();
  resolve(
    Response.json({
      conversations: [{ id: "c", title: "Secret" }],
      next_cursor: null,
    }),
  );
  await waitFor(() => expect(screen.queryByText("Secret")).toBeNull());
});

it("retries a pending or uncertain turn with the same idempotency key", async () => {
  const keys: string[] = [];
  let tries = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (init?.method === "POST") {
        keys.push(new Headers(init.headers).get("Idempotency-Key")!);
        tries++;
        if (tries === 1) throw new TypeError("network");
        if (tries === 2)
          return Response.json({ detail: "Turn is pending" }, { status: 409 });
        return Response.json({
          status: "ANSWERED",
          answer: "Hoàn tất",
          reason: null,
          citations: [],
          message_seq: 2,
        });
      }
      if (url.endsWith("/c1"))
        return Response.json({ messages: [], next_after_seq: null });
      return Response.json({
        conversations: [{ id: "c1", title: "Existing" }],
        next_cursor: null,
      });
    }),
  );
  render(<AgentChat token="token" />);
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  fireEvent.click(await screen.findByRole("button", { name: "Existing" }));
  fireEvent.change(await screen.findByLabelText("Câu hỏi"), {
    target: { value: "Câu hỏi" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Gửi" }));
  await screen.findByText(/Chưa xác định/);
  fireEvent.click(screen.getByRole("button", { name: "Thử lại" }));
  await screen.findByRole("alert", { name: "" });
  expect(screen.getByRole("alert").textContent).toMatch(/có lượt hỏi đang chờ/);
  fireEvent.click(screen.getByRole("button", { name: "Thử lại" }));
  await screen.findByText("Hoàn tất");
  expect(new Set(keys).size).toBe(1);
});
it("rejects an external citation without sending credentials", async () => {
  const fetcher = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.endsWith("/c1"))
      return Response.json({
        messages: [
          {
            id: "m",
            seq: 2,
            role: "ASSISTANT",
            content: "",
            status: "COMPLETE",
            response: {
              status: "ANSWERED",
              answer: "Old answer",
              citations: [
                { title: "External", url: "https://example.invalid/steal" },
              ],
            },
          },
        ],
        next_after_seq: null,
      });
    return Response.json({
      conversations: [{ id: "c1", title: "Existing" }],
      next_cursor: null,
    });
  });
  vi.stubGlobal("fetch", fetcher);
  render(<AgentChat token="secret" />);
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  fireEvent.click(await screen.findByRole("button", { name: "Existing" }));
  fireEvent.click(await screen.findByRole("button", { name: "Nguồn 1: External" }));
  await screen.findByText(/Trích dẫn này không khả dụng/);
  expect(fetcher).toHaveBeenCalledTimes(2);
});
it("cancels the active transcript when leaving after selecting a conversation", async () => {
  let signal: AbortSignal | undefined;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input).endsWith("/c1")) {
        signal = init?.signal as AbortSignal;
        return new Promise<Response>(() => {});
      }
      return Response.json({
        conversations: [{ id: "c1", title: "Existing" }],
        next_cursor: null,
      });
    }),
  );
  const view = render(<AgentChat token="token" />);
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  fireEvent.click(await screen.findByRole("button", { name: "Existing" }));
  await waitFor(() => expect(signal).toBeDefined());
  view.unmount();
  expect(signal!.aborted).toBe(true);
});
it("can create another conversation after deletion", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === "DELETE") return new Response(null, { status: 204 });
      if (String(input).endsWith("/c1"))
        return Response.json({ messages: [], next_after_seq: null });
      return Response.json({
        conversations: [{ id: "c1", title: "Existing" }],
        next_cursor: null,
      });
    }),
  );
  render(<AgentChat token="token" />);
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  fireEvent.click(await screen.findByRole("button", { name: "Existing" }));
  const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
  const overflow = screen.getByRole("button", { name: "Tuỳ chọn cuộc trò chuyện" });
  expect(screen.queryByRole("button", { name: "Xoá cuộc trò chuyện" })).toBeNull();
  fireEvent.click(overflow);
  const remove = () => screen.getByRole("button", { name: "Xoá cuộc trò chuyện" });
  fireEvent.keyDown(remove(), { key: "Escape" });
  expect(document.activeElement).toBe(overflow);
  expect(screen.queryByRole("button", { name: "Xoá cuộc trò chuyện" })).toBeNull();
  fireEvent.click(overflow);
  fireEvent.pointerDown(document.body);
  expect(screen.queryByRole("button", { name: "Xoá cuộc trò chuyện" })).toBeNull();
  fireEvent.click(overflow);
  fireEvent.click(remove());
  expect(confirm).toHaveBeenCalledOnce();
  expect(screen.getByRole("heading", { name: "Existing" })).toBeTruthy();
  fireEvent.click(overflow);
  fireEvent.click(remove());
  await waitFor(() => expect(screen.queryByRole("heading", { name: "Existing" })).toBeNull());
  confirm.mockRestore();
  await waitFor(() =>
    expect(
      (
        screen.getByRole("button", {
          name: "Cuộc trò chuyện mới",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(false),
  );
});
it("shows a stored uncertain model call in the transcript without resending", async () => {
  let sent = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === "POST") {
        sent++;
        return Response.json({
          status: "UNAVAILABLE",
          answer: null,
          citations: [],
          reason: "MODEL_CALL_UNCERTAIN",
          message_seq: 2,
        });
      }
      if (String(input).endsWith("/c1"))
        return Response.json({ messages: [], next_after_seq: null });
      return Response.json({
        conversations: [{ id: "c1", title: "Existing" }],
        next_cursor: null,
      });
    }),
  );
  render(<AgentChat token="token" />);
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  fireEvent.click(await screen.findByRole("button", { name: "Existing" }));
  fireEvent.change(await screen.findByLabelText("Câu hỏi"), {
    target: { value: "Câu hỏi" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Gửi" }));
  await screen.findByText(/Chưa xác định/);
  expect(within(screen.getByRole("region", { name: "Nội dung trao đổi" }))
    .getByText(/Chưa xác định/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Thử lại" })).toBeNull();
  expect(sent).toBe(1);
});
it("shows the public uncertainty HTTP code and does not resubmit on 503", async () => {
  let sent = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (init?.method === "POST") {
        sent++;
        return Response.json(
          {
            error: {
              code: "MODEL_CALL_UNCERTAIN",
              message: "Service Unavailable",
            },
          },
          { status: 503 },
        );
      }
      if (String(input).endsWith("/c1"))
        return Response.json({ messages: [], next_after_seq: null });
      return Response.json({
        conversations: [{ id: "c1", title: "Existing" }],
        next_cursor: null,
      });
    }),
  );
  render(<AgentChat token="token" />);
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  fireEvent.click(await screen.findByRole("button", { name: "Existing" }));
  fireEvent.change(await screen.findByLabelText("Câu hỏi"), {
    target: { value: "Câu hỏi" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Gửi" }));
  await screen.findByText(/Chưa xác định: chưa xác nhận được kết quả gọi mô hình/);
  expect(sent).toBe(1);
});
it("merges a sent turn with its canonical transcript when paging", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (init?.method === "POST")
        return Response.json({
          status: "ANSWERED",
          answer: "New answer",
          citations: [],
          message_seq: 4,
        });
      if (url.includes("after_seq="))
        return Response.json({
          messages: [
            {
              id: "u2",
              seq: 3,
              role: "USER",
              content: "New question",
              status: "COMPLETE",
            },
            {
              id: "a2",
              seq: 4,
              role: "ASSISTANT",
              content: "New answer",
              status: "COMPLETE",
              response: {
                status: "ANSWERED",
                answer: "New answer",
                citations: [],
              },
            },
          ],
          next_after_seq: null,
        });
      if (url.endsWith("/c1"))
        return Response.json({
          messages: [
            {
              id: "u1",
              seq: 1,
              role: "USER",
              content: "Old question",
              status: "COMPLETE",
            },
          ],
          next_after_seq: 1,
        });
      return Response.json({
        conversations: [{ id: "c1", title: "Existing" }],
        next_cursor: null,
      });
    }),
  );
  render(<AgentChat token="token" />);
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  fireEvent.click(await screen.findByRole("button", { name: "Existing" }));
  fireEvent.change(await screen.findByLabelText("Câu hỏi"), {
    target: { value: "New question" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Gửi" }));
  await screen.findByText("New answer");
  fireEvent.click(screen.getByRole("button", { name: "Tải thêm tin nhắn" }));
  await waitFor(() =>
    expect(screen.getAllByText("New answer")).toHaveLength(1),
  );
  expect(screen.getAllByText("New question")).toHaveLength(1);
});
it("waits for the initial transcript before allowing a send", async () => {
  let resolve!: (r: Response) => void;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) =>
      String(input).endsWith("/c1")
        ? new Promise<Response>((r) => {
            resolve = r;
          })
        : Response.json({
            conversations: [{ id: "c1", title: "Existing" }],
            next_cursor: null,
          }),
    ),
  );
  render(<AgentChat token="token" />);
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  fireEvent.click(await screen.findByRole("button", { name: "Existing" }));
  fireEvent.change(screen.getByLabelText("Câu hỏi"), {
    target: { value: "Câu hỏi" },
  });
  expect(
    (screen.getByRole("button", { name: "Gửi" }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  resolve(Response.json({ messages: [], next_after_seq: null }));
  await waitFor(() =>
    expect(
      (screen.getByRole("button", { name: "Gửi" }) as HTMLButtonElement)
        .disabled,
    ).toBe(false),
  );
});
it("rejects redirects on the actual protected preview request", async () => {
  let redirect: RequestRedirect | undefined;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.includes("/citations/")) {
        redirect = init?.redirect;
        return new Response(null, {
          status: 302,
          headers: { Location: "/elsewhere" },
        });
      }
      if (url.endsWith("/c1"))
        return Response.json({
          messages: [
            {
              id: "a",
              seq: 2,
              role: "ASSISTANT",
              status: "COMPLETE",
              content: "",
              response: {
                status: "ANSWERED",
                answer: "Answer",
                citations: [
                  {
                    title: "Source",
                    url: "/api/cap/ai/conversations/c1/citations/k?document_id=d&version_id=v&message_seq=2",
                  },
                ],
              },
            },
          ],
          next_after_seq: null,
        });
      return Response.json({
        conversations: [{ id: "c1", title: "Existing" }],
        next_cursor: null,
      });
    }),
  );
  render(<AgentChat token="token" />);
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  fireEvent.click(await screen.findByRole("button", { name: "Existing" }));
  fireEvent.click(await screen.findByRole("button", { name: "Nguồn 1: Source" }));
  await screen.findByText(/Trích dẫn này không khả dụng/);
  expect(redirect).toBe("error");
});
it("preserves two identical sent turns while canonical pages arrive separately", async () => {
  let sends = 0;
  let pages = 0;
  const result = (seq: number) => ({
    status: "ANSWERED",
    answer: "Same answer",
    citations: [],
    message_seq: seq,
  });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (init?.method === "POST")
        return Response.json(result(++sends * 2 + 2));
      if (url.includes("after_seq=")) {
        pages++;
        let seq = pages === 1 ? 3 : 5;
        return Response.json({
          messages: [
            {
              id: "u" + seq,
              seq,
              role: "USER",
              content: "Same question",
              status: "COMPLETE",
            },
            {
              id: "a" + seq,
              seq: seq + 1,
              role: "ASSISTANT",
              content: "Same answer",
              status: "COMPLETE",
              response: result(seq + 1),
            },
          ],
          next_after_seq: pages === 1 ? 4 : null,
        });
      }
      if (url.endsWith("/c1"))
        return Response.json({
          messages: [
            {
              id: "old",
              seq: 1,
              role: "USER",
              content: "Old",
              status: "COMPLETE",
            },
          ],
          next_after_seq: 1,
        });
      return Response.json({
        conversations: [{ id: "c1", title: "Existing" }],
        next_cursor: null,
      });
    }),
  );
  render(<AgentChat token="token" />);
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  fireEvent.click(await screen.findByRole("button", { name: "Existing" }));
  await screen.findByText("Old");
  for (let i = 0; i < 2; i++) {
    fireEvent.change(screen.getByLabelText("Câu hỏi"), {
      target: { value: "Same question" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Gửi" }));
    await waitFor(() =>
      expect(screen.getAllByText("Same answer")).toHaveLength(i + 1),
    );
  }
  fireEvent.click(screen.getByRole("button", { name: "Tải thêm tin nhắn" }));
  await waitFor(() => expect(pages).toBe(1));
  expect(screen.getAllByText("Same answer")).toHaveLength(2);
  fireEvent.click(screen.getByRole("button", { name: "Tải thêm tin nhắn" }));
  await waitFor(() => expect(pages).toBe(2));
  expect(screen.getAllByText("Same answer")).toHaveLength(2);
});

const storedResult = { status: "ANSWERED", answer: "Stored answer", reason: null, citations: [], message_seq: 2 };
it.each([
  { outcome: "an accepted replay", response: storedResult, denied: false },
  {
    outcome: "a replay denied after authorization changes",
    response: { status: "UNAVAILABLE", answer: null, reason: "AUTHORIZATION_CHANGED", citations: [] },
    denied: true,
  },
])("keeps a reopened completed turn singular after $outcome", async ({ response, denied }) => {
  let finish!: (response: Response) => void;
  const keys: (string | null)[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === "POST") {
      keys.push(new Headers(init.headers).get("Idempotency-Key"));
      return new Promise<Response>(resolve => { finish = resolve; });
    }
    if (String(input).endsWith("/c1")) {
      return Response.json({
        messages: [
          { id: "u1", seq: 1, role: "USER", content: "Stored question", status: "COMPLETE" },
          { id: "a1", seq: 2, role: "ASSISTANT", content: "Stored answer", status: "ANSWERED", response: storedResult },
        ],
        next_after_seq: null,
      });
    }
    return Response.json({ conversations: [{id: "c1", title: "Existing"}], next_cursor: null });
  }));
  render(<AgentChat token="token" pendingTurns={{c1: {query: "Stored question", key: "accepted-key"}}} />);
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  fireEvent.click(await screen.findByRole("button", { name: "Existing" }));
  await screen.findByText("Stored answer");
  fireEvent.click(screen.getByRole("button", { name: "Thử lại" }));
  const thread = within(screen.getByRole("region", { name: "Nội dung trao đổi" }));
  expect(thread.getByRole("status", { name: "Đang chờ trợ lý trả lời…" })).toBeTruthy();
  expect(thread.getAllByText("Stored question")).toHaveLength(1);
  await act(async () => finish(Response.json(response)));
  expect(keys).toEqual(["accepted-key"]);
  expect(thread.getAllByText("Stored question")).toHaveLength(1);
  expect(thread.getAllByText("Stored answer")).toHaveLength(1);
  expect(screen.queryByRole("button", { name: "Thử lại" })).toBeNull();
  if (denied) {
    expect(screen.getByRole("alert").textContent).toMatch(/Quyền truy cập đã thay đổi/);
    expect(thread.queryByText(/Quyền truy cập đã thay đổi/)).toBeNull();
    expect(screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Câu hỏi" }).value).toBe("Stored question");
    fireEvent.click(screen.getByRole("button", { name: "Gửi" }));
    expect(keys[1]).toBeTruthy();
    expect(keys[1]).not.toBe(keys[0]);
    await act(async () => finish(Response.json({ ...storedResult, answer: "New answer", message_seq: 4 })));
    expect(thread.getByText("New answer")).toBeTruthy();
  }
});

it.each([
  {
    example: "a clarifying question",
    status: "ANSWERED", reason: null, answer: "Bạn muốn xem quy trình của ứng dụng nào?",
    expected: /Bạn muốn xem quy trình của ứng dụng nào/,
  },
  {
    example: "a limitation",
    status: "ANSWERED", reason: null, answer: "Tôi chỉ có thể giải thích quy trình chung.",
    expected: /Tôi chỉ có thể giải thích quy trình chung/,
  },
  {
    example: "a context limit failure",
    status: "UNAVAILABLE", reason: "MODEL_INPUT_TOO_LARGE", answer: null,
    expected: /Hãy đặt câu hỏi ngắn hơn/,
  },
  {
    example: "a processing denial",
    status: "UNAVAILABLE", reason: "MODEL_PROCESSING_DENIED", answer: null,
    expected: /Hãy hỏi thông tin chung hoặc liên hệ quản trị viên/,
  },
  {
    example: "a malformed model output",
    status: "UNAVAILABLE", reason: "INVALID_MODEL_OUTPUT", answer: null,
    expected: /Mô hình đã phản hồi/,
  },
  {
    example: "an invalid tool call",
    status: "UNAVAILABLE", reason: "INVALID_TOOL_CALL", answer: null,
    expected: /yêu cầu gọi công cụ không hợp lệ/,
  },
  {
    example: "a generic Assistant failure",
    status: "UNAVAILABLE", reason: "ASSISTANT_UNAVAILABLE", answer: null,
    expected: /Chưa có câu trả lời được tạo/,
  },
  {
    example: "an unexpected failure reason",
    status: "UNAVAILABLE", reason: "Internal model provider failure", answer: null,
    expected: /Chưa có câu trả lời được tạo/,
  },
  {
    example: "an authorization change stored with the turn",
    status: "UNAVAILABLE", reason: "AUTHORIZATION_CHANGED", answer: null,
    expected: /Quyền truy cập đã thay đổi/,
  },
])("renders $example safely in the conversation", async ({ example: _example, expected, ...response }) => {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === "POST")
      return Response.json({ ...response, citations: [], message_seq: 2 });
    if (String(input).endsWith("/c1"))
      return Response.json({ title: "Existing", messages: [], next_after_seq: null });
    return Response.json({ conversations: [{ id: "c1", title: "Existing" }], next_cursor: null });
  }));
  render(<AgentChat token="token" />);
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  fireEvent.click(await screen.findByRole("button", { name: "Existing" }));
  fireEvent.change(screen.getByLabelText("Câu hỏi"), { target: { value: "Giải thích giúp tôi" } });
  await waitFor(() => expect((screen.getByRole("button", { name: "Gửi" }) as HTMLButtonElement).disabled).toBe(false));
  fireEvent.click(screen.getByRole("button", { name: "Gửi" }));
  const thread = within(screen.getByRole("region", { name: "Nội dung trao đổi" }));
  expect(await thread.findByText(expected)).toBeTruthy();
  expect(thread.queryByText("Nguồn")).toBeNull();
  expect(Boolean(thread.queryByRole("button", { name: "Sao chép câu trả lời" }))).toBe(response.status === "ANSWERED");
  if (response.reason) expect(thread.queryByText(response.reason)).toBeNull();
});

it("shows search outage and partial coverage without implying all sources were searched", async () => {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    if (String(input).endsWith("/c1")) {
      const common = { role: "ASSISTANT", content: "", status: "COMPLETE" };
      return Response.json({ messages: [
        { ...common, id: "a1", seq: 2, response: { status: "SEARCH_ONLY", reason: "SEARCH_UNAVAILABLE", answer: null, citations: [] } },
        { ...common, id: "a2", seq: 4, response: { status: "NO_EVIDENCE", mode: "INSUFFICIENT", warnings: ["SEARCH_INCOMPLETE"], answer: null, citations: [] } },
      ], next_after_seq: null });
    }
    return Response.json({ conversations: [{id: "c1", title: "Existing"}], next_cursor: null });
  }));
  render(<AgentChat token="token" />);
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  fireEvent.click(await screen.findByRole("button", { name: "Existing" }));
  expect(await screen.findByText("Tìm kiếm tạm thời không khả dụng.")).toBeTruthy();
  expect(screen.getByText("Một số nguồn chưa tìm được. Hãy thử lại.")).toBeTruthy();
  expect(screen.getByText("Trợ lý chưa tìm thấy đủ bằng chứng trong các nguồn bạn được xem để trả lời câu hỏi nội bộ. Hãy hỏi cụ thể hơn hoặc thêm tài liệu vào Thư viện cá nhân.")).toBeTruthy();
});

it("renders a stored English default title in Vietnamese with a vi-VN time", async () => {
  const createdAt = "2026-11-17T03:00:00Z";
  vi.stubGlobal("fetch", vi.fn(async () => Response.json({
    conversations: [{ id: "c1", title: "Private conversation", created_at: createdAt }],
    next_cursor: null,
  })));
  render(<AgentChat token="token" />);
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  const entry = await screen.findByRole("button", { name: /^Cuộc trò chuyện riêng/ });
  expect(entry.textContent).toBe("Cuộc trò chuyện riêng");
  expect(await screen.findByRole("heading", { name: new Intl.DateTimeFormat("vi-VN", { dateStyle: "medium" }).format(new Date(createdAt)) })).toBeTruthy();
});

it("groups local today and yesterday and appends a page of history", async () => {
  const today = new Date();
  const yesterday = new Date(today);
  yesterday.setDate(today.getDate() - 1);
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => Response.json(
    String(input).endsWith("?cursor=next")
      ? { conversations: [{ id: "previous", title: "Earlier chat", created_at: yesterday.toISOString() }], next_cursor: null }
      : { conversations: [{ id: "current", title: "Current chat", created_at: today.toISOString() }], next_cursor: "next" },
  )));
  render(<AgentChat token="token" />);
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  expect(await screen.findByRole("heading", { name: "Hôm nay" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Tải thêm cuộc trò chuyện" }));
  expect(await screen.findByRole("heading", { name: "Hôm qua" })).toBeTruthy();
  expect(screen.getByRole("button", { name: /Earlier chat/ })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Tải thêm cuộc trò chuyện" })).toBeNull();
});

it("distinguishes conversations with the same default title by creation time", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => Response.json({
    conversations: [
      { id: "c1", title: "Private conversation", created_at: "2026-11-17T03:00:00Z" },
      { id: "c2", title: "Private conversation", created_at: "2026-11-18T04:00:00Z" },
    ],
    next_cursor: null,
  })));
  render(<AgentChat token="token" />);
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  const entries = await screen.findAllByRole("button", { name: /^Cuộc trò chuyện riêng/ });
  expect(entries).toHaveLength(2);
  expect(entries[0].getAttribute("aria-label")).not.toBe(entries[1].getAttribute("aria-label"));
});

it("keeps a failed transcript distinct from an empty conversation", async () => {
  vi.stubGlobal("fetch", async (input: RequestInfo | URL) =>
    String(input).endsWith("/c1")
      ? new Response(null, { status: 503 })
      : Response.json({
          conversations: [{ id: "c1", title: "Existing" }],
          next_cursor: null,
        }),
  );
  render(<AgentChat token="token" />);
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  fireEvent.click(await screen.findByRole("button", { name: "Existing" }));
  await screen.findByRole("alert");
  expect(screen.queryByText("Chưa có tin nhắn nào.")).toBeNull();
});

it("renders historic lowercase roles safely and copies the raw assistant answer", async () => {
  const writeText = vi.fn().mockResolvedValueOnce(undefined).mockRejectedValueOnce(new Error());
  vi.stubGlobal("navigator", { clipboard: { writeText } });
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) =>
    String(input).endsWith("/c1")
      ? Response.json({
        messages: [
          { id: "u", seq: 1, role: "user", content: "# Plain user question" },
          { id: "a", seq: 2, role: "assistant", content: "# Stored answer" },
          { id: "x", seq: 3, role: "other", content: "# Plain unknown role" },
        ],
        next_after_seq: null,
      })
      : Response.json({ conversations: [{ id: "c1", title: "Existing" }], next_cursor: null }),
  ));
  render(<AgentChat token="token" />);
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  fireEvent.click(await screen.findByRole("button", { name: "Existing" }));
  await screen.findByRole("heading", { name: "Stored answer" });
  expect(screen.getByText("Bạn")).toBeTruthy();
  expect(screen.getByText("# Plain user question")).toBeTruthy();
  expect(screen.getByText("# Plain unknown role")).toBeTruthy();
  const copy = screen.getByRole("button", { name: "Sao chép câu trả lời" });
  fireEvent.click(copy);
  await screen.findByText("Đã sao chép.");
  expect(writeText).toHaveBeenCalledWith("# Stored answer");
  fireEvent.click(copy);
  await screen.findByText("Không sao chép được.");
});

it("toggles history without dropping draft and submits with Enter after composing", async () => {
  const fetcher = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === "POST") {
      return Response.json({ status: "ANSWERED", answer: "## Reply", citations: [], message_seq: 2 });
    }
    return String(input).endsWith("/c1")
      ? Response.json({ messages: [], next_after_seq: null })
      : Response.json({ conversations: [{ id: "c1", title: "Existing" }], next_cursor: null });
  });
  vi.stubGlobal("fetch", fetcher);
  render(<AgentChat token="token" />);
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  fireEvent.click(await screen.findByRole("button", { name: "Existing" }));
  await screen.findByText("Chưa có tin nhắn nào.");
  const question = screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Câu hỏi" });
  fireEvent.keyDown(question, { key: "Enter" });
  fireEvent.change(question, { target: { value: "Câu hỏi" } });
  expect(fireEvent.keyDown(question, { key: "Enter", shiftKey: true })).toBe(true);
  fireEvent.compositionStart(question);
  expect(fireEvent.keyDown(question, { key: "Enter", isComposing: true })).toBe(true);
  fireEvent.compositionEnd(question);
  expect(fireEvent.keyDown(question, { key: "Enter", keyCode: 229 })).toBe(true);
  const history = screen.getByRole("button", { name: "Lịch sử trò chuyện" });
  fireEvent.click(history);
  expect(screen.getByRole("button", { name: "Existing" }).getAttribute("aria-current")).toBe("page");
  fireEvent.click(history);
  expect(screen.getByRole("textbox", { name: "Câu hỏi" })).toBe(question);
  expect(question.value).toBe("Câu hỏi");
  expect(fetcher.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(0);
  fireEvent.keyDown(question, { key: "Enter" });
  await screen.findByRole("heading", { name: "Reply" });
  expect(fetcher.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(1);
});

it("returns from narrow history to the current draft and in-flight turn", async () => {
  let finish!: (response: Response) => void;
  const historyReads = vi.fn(() => Response.json({ messages: [], next_after_seq: null }));
  await openDefaultThread(vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === "POST") return new Promise<Response>(resolve => { finish = resolve; });
    if (String(input).endsWith("/c1")) return historyReads();
    return Response.json({ conversations: [{ id: "c1", title: defaultTitle }], next_cursor: null });
  }));
  const returnFromHistory = () => {
    fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
    fireEvent.click(screen.getByRole("button", { name: defaultTitle }));
  };
  const field = screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Câu hỏi" });
  fireEvent.change(field, { target: { value: "Draft to keep" } });
  returnFromHistory();
  expect(field.value).toBe("Draft to keep");
  fireEvent.keyDown(field, { key: "Enter" });
  returnFromHistory();
  expect(screen.getByRole("status", { name: "Đang chờ trợ lý trả lời…" })).toBeTruthy();
  await act(async () => finish(Response.json({ status: "ANSWERED", answer: "Reply", citations: [] })));
  expect(screen.getByText("Reply")).toBeTruthy();
  expect(historyReads).toHaveBeenCalledOnce();
});

it("preserves an older reading position when paging and follows an explicit send", async () => {
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === "POST")
      return Response.json({ status: "ANSWERED", answer: "Sent", citations: [], message_seq: 4 });
    if (String(input).includes("after_seq"))
      return Response.json({ messages: [{ id: "a", seq: 2, role: "assistant", content: "Paged" }], next_after_seq: null });
    return String(input).endsWith("/c1")
      ? Response.json({ messages: [{ id: "u", seq: 1, role: "user", content: "Earlier" }], next_after_seq: 1 })
      : Response.json({ conversations: [{ id: "c1", title: "Existing" }], next_cursor: null });
  }));
  render(<AgentChat token="token" />);
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  fireEvent.click(await screen.findByRole("button", { name: "Existing" }));
  await screen.findByText("Earlier");
  const transcript = screen.getByRole("region", { name: "Nội dung trao đổi" });
  Object.defineProperties(transcript, { scrollHeight: { value: 1000 }, clientHeight: { value: 300 } });
  transcript.scrollTop = 100;
  fireEvent.scroll(transcript);
  fireEvent.click(screen.getByRole("button", { name: "Tải thêm tin nhắn" }));
  await screen.findByText("Paged");
  expect(transcript.scrollTop).toBe(100);
  fireEvent.click(screen.getByRole("button", { name: "Đến tin nhắn mới nhất" }));
  expect(transcript.scrollTop).toBe(1000);
  transcript.scrollTop = 100;
  fireEvent.scroll(transcript);
  fireEvent.change(screen.getByLabelText("Câu hỏi"), { target: { value: "Question" } });
  fireEvent.click(screen.getByRole("button", { name: "Gửi" }));
  await screen.findByText("Sent");
  expect(transcript.scrollTop).toBe(1000);
});

const defaultTitle = "Cuộc trò chuyện riêng";

async function openDefaultThread(fetcher: typeof fetch) {
  vi.stubGlobal("fetch", fetcher);
  const view = render(<AgentChat token="token" />);
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  fireEvent.click(await screen.findByRole("button", { name: defaultTitle }));
  await screen.findByText("Chưa có tin nhắn nào.");
  return view;
}

function sendQuestion(query = "Question") {
  fireEvent.change(screen.getByLabelText("Câu hỏi"), { target: { value: query } });
  fireEvent.click(screen.getByRole("button", { name: "Gửi" }));
}

it("updates the header and history after a first terminal turn without replacing the transcript", async () => {
  let reads = 0;
  const fetcher = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (init?.method === "POST")
      return Response.json({ status: "ANSWERED", answer: "Reply", citations: [], message_seq: 2 });
    if (url.includes("/c1")) {
      reads++;
      return Response.json({
        title: reads >= 3 ? "Generated title" : defaultTitle,
        messages: [], next_after_seq: null,
      });
    }
    return Response.json({ conversations: [{ id: "c1", title: defaultTitle }], next_cursor: null });
  });
  await openDefaultThread(fetcher);
  vi.useFakeTimers();
  await act(async () => sendQuestion());
  expect(screen.getByText("Reply")).toBeTruthy();
  expect(screen.getByRole("heading", { name: defaultTitle })).toBeTruthy();
  expect(fetcher.mock.calls.some(([url]) => String(url).endsWith("/c1?after_seq=2"))).toBe(true);
  await act(async () => vi.advanceTimersByTimeAsync(2000));
  expect(screen.getByRole("heading", { name: "Generated title" })).toBeTruthy();
  expect(screen.getByText("Reply")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  expect(screen.getByRole("button", { name: "Generated title" })).toBeTruthy();
  await act(async () => vi.advanceTimersByTimeAsync(150000));
  expect(reads).toBe(3);
  expect(fetcher.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(1);
});

it("aborts title refresh when hidden and reads the saved title when reopened", async () => {
  let finish!: (response: Response) => void;
  let titleSignal!: AbortSignal;
  let reads = 0;
  const fetcher = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === "POST")
      return Response.json({ status: "ANSWERED", answer: "Reply", citations: [], message_seq: 2 });
    if (String(input).includes("/c1")) {
      reads++;
      if (reads === 2) {
        titleSignal = init?.signal as AbortSignal;
        return new Promise<Response>(resolve => { finish = resolve; });
      }
      return Response.json({
        title: reads === 3 ? "Saved title" : defaultTitle,
        messages: [], next_after_seq: null,
      });
    }
    return Response.json({ conversations: [{ id: "c1", title: defaultTitle }], next_cursor: null });
  });
  const view = await openDefaultThread(fetcher);
  await act(async () => sendQuestion());
  expect(titleSignal.aborted).toBe(false);
  view.rerender(<AgentChat token="token" visible={false} />);
  expect(titleSignal.aborted).toBe(true);
  view.rerender(<AgentChat token="token" visible />);
  await screen.findByRole("heading", { name: "Saved title" });
  await act(async () => finish(Response.json({ title: "Stale title", messages: [], next_after_seq: null })));
  expect(screen.queryByText("Stale title")).toBeNull();
  expect(screen.getByText("Reply")).toBeTruthy();
});

it("ends a hung first-turn refresh at the deadline and never starts another window for a replay", async () => {
  let titleSignal!: AbortSignal;
  let polls = 0;
  let sends = 0;
  const fetcher = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === "POST") {
      sends++;
      return Response.json({
        status: "ANSWERED", answer: "Reply", citations: [], message_seq: sends < 3 ? 2 : 4,
      });
    }
    if (String(input).includes("after_seq")) {
      polls++;
      titleSignal = init?.signal as AbortSignal;
      return new Promise<Response>(() => {});
    }
    if (String(input).endsWith("/c1")) return Response.json({ messages: [], next_after_seq: null });
    return Response.json({ conversations: [{ id: "c1", title: defaultTitle }], next_cursor: null });
  });
  await openDefaultThread(fetcher);
  vi.useFakeTimers();
  await act(async () => sendQuestion());
  expect(polls).toBe(1);
  await act(async () => vi.advanceTimersByTimeAsync(135000));
  expect(titleSignal.aborted).toBe(true);
  await act(async () => sendQuestion("Replay"));
  await act(async () => sendQuestion("Later"));
  await act(async () => vi.advanceTimersByTimeAsync(150000));
  expect(polls).toBe(1);
  expect(screen.getByRole("heading", { name: defaultTitle })).toBeTruthy();
  expect(screen.getAllByText("Reply")).toHaveLength(2);
});

it("discards a switched thread's title response and stops on denial or deletion", async () => {
  let stale!: (response: Response) => void;
  let signal!: AbortSignal;
  let polls = 0;
  const fetcher = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (init?.method === "DELETE") return new Response(null, { status: 204 });
    if (init?.method === "POST") {
      return Response.json({ status: "ANSWERED", answer: "Reply", citations: [], message_seq: 2 });
    }
    if (url.includes("after_seq")) {
      polls++;
      if (polls === 1) {
        signal = init?.signal as AbortSignal;
        return new Promise<Response>(resolve => { stale = resolve; });
      }
      return new Response(null, { status: 403 });
    }
    if (url.endsWith("/c1") || url.endsWith("/c2"))
      return Response.json({
        messages: url.endsWith("/c1") && polls
          ? [{ id: "a", seq: 2, role: "assistant", content: "Reply" }] : [],
        next_after_seq: null,
      });
    return Response.json({
      conversations: [{ id: "c1", title: defaultTitle }, { id: "c2", title: "Second chat" }],
      next_cursor: null,
    });
  });
  await openDefaultThread(fetcher);
  vi.useFakeTimers();
  await act(async () => sendQuestion());
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  await act(async () => fireEvent.click(screen.getByRole("button", { name: "Second chat" })));
  expect(signal.aborted).toBe(true);
  await act(async () => stale(Response.json({ title: "Stale title", messages: [], next_after_seq: null })));
  expect(screen.getByRole("heading", { name: "Second chat" })).toBeTruthy();
  expect(screen.queryByText("Stale title")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  await act(async () => fireEvent.click(screen.getByRole("button", { name: defaultTitle })));
  expect(polls).toBe(2);
  await act(async () => vi.advanceTimersByTimeAsync(2000));
  expect(polls).toBe(2);
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
  fireEvent.click(screen.getByRole("button", { name: "Tuỳ chọn cuộc trò chuyện" }));
  await act(async () => fireEvent.click(screen.getByRole("button", { name: "Xoá cuộc trò chuyện" })));
  confirm.mockRestore();
  await act(async () => vi.advanceTimersByTimeAsync(150000));
  expect(polls).toBe(2);
  expect(screen.queryByRole("button", { name: defaultTitle })).toBeNull();
});

it("projects a waiting turn and restores the exact draft for a manual retry", async () => {
  let finish!: (response: Response) => void;
  const keys: (string | null)[] = [];
  await openDefaultThread(vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === "POST") {
      keys.push(new Headers(init.headers).get("Idempotency-Key"));
      return new Promise<Response>(resolve => { finish = resolve; });
    }
    if (String(input).includes("/c1")) {
      return Response.json({ messages: [], next_after_seq: null });
    }
    return Response.json({ conversations: [{ id: "c1", title: defaultTitle }], next_cursor: null });
  }));
  const field = screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Câu hỏi" });
  const thread = within(screen.getByRole("region", {name: "Nội dung trao đổi"}));
  expect(field.placeholder).toBe("Hỏi trợ lý bất kỳ điều gì...");
  sendQuestion("  Chờ phản hồi  ");
  expect(field.value).toBe("");
  expect(thread.getAllByText("Chờ phản hồi")).toHaveLength(1);
  expect(screen.getByRole("status", { name: "Đang chờ trợ lý trả lời…" })).toBeTruthy();
  await act(async () => finish(Response.json({ detail: "Turn is pending" }, { status: 409 })));
  expect(field.value).toBe("  Chờ phản hồi  ");
  expect(thread.queryByText("Chờ phản hồi")).toBeNull();
  fireEvent.click(screen.getByRole("button", {name: "Thử lại"}));
  expect(thread.getAllByText("Chờ phản hồi")).toHaveLength(1);
  await act(async () => finish(Response.json({ status: "ANSWERED", answer: "Phản hồi", reason: null, citations: [], message_seq: 2 })));
  expect(thread.getAllByText("Chờ phản hồi")).toHaveLength(1);
  expect(thread.getAllByText("Phản hồi")).toHaveLength(1);
  expect(keys).toEqual([keys[0], keys[0]]);
  expect(keys[0]).toBeTruthy();
});

it("keeps a switched thread free of the previous waiting turn and retry draft", async () => {
  let finish!: (response: Response) => void;
  await openDefaultThread(vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === "POST") return new Promise<Response>(resolve => { finish = resolve; });
    if (/\/c[12]$/.test(String(input))) return Response.json({ messages: [], next_after_seq: null });
    return Response.json({ conversations: [{ id: "c1", title: defaultTitle }, { id: "c2", title: "Second chat" }], next_cursor: null });
  }));
  sendQuestion("Private pending");
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  fireEvent.click(screen.getByRole("button", { name: "Second chat" }));
  const field = screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Câu hỏi" });
  fireEvent.change(field, { target: { value: "Second draft" } });
  await act(async () => finish(new Response(null, { status: 503 })));
  expect(field.value).toBe("Second draft");
  expect(screen.queryByText("Private pending")).toBeNull();
  expect(screen.queryByRole("alert")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  fireEvent.click(screen.getByRole("button", { name: defaultTitle }));
  expect(field.value).toBe("Private pending");
  expect(await screen.findByRole("button", { name: "Thử lại" })).toBeTruthy();
});

it("preserves a new draft typed while a submitted question is running", async () => {
  let finish!: (response: Response) => void;
  await openDefaultThread(vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === "POST") return new Promise<Response>(resolve => { finish = resolve; });
    if (String(input).endsWith("/c1")) return Response.json({ messages: [], next_after_seq: null });
    return Response.json({ conversations: [{ id: "c1", title: defaultTitle }], next_cursor: null });
  }));
  sendQuestion("First question");
  const field = screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Câu hỏi" });
  fireEvent.change(field, { target: { value: "Next draft" } });
  finish(Response.json({ status: "ANSWERED", answer: "Reply", citations: [] }));
  await screen.findByText("Reply");
  expect(field.value).toBe("Next draft");
});


it("suggests slash skills and inserts the selected command into the draft", async () => {
  vi.stubGlobal("fetch", vi.fn(async (url) => Response.json(String(url).endsWith("/c1")
    ? { messages: [], next_after_seq: null }
    : { conversations: [{ id: "c1", title: "Existing" }], next_cursor: null })));
  render(<AgentChat token="token" />);
  fireEvent.click(screen.getByRole("button", { name: "Lịch sử trò chuyện" }));
  fireEvent.click(await screen.findByRole("button", { name: "Existing" }));
  const input = await screen.findByLabelText<HTMLTextAreaElement>("Câu hỏi");
  const type = (value: string) => fireEvent.change(input, { target: { value } });
  type("/");
  fireEvent.click(screen.getByRole("button", { name: /\/personal Tìm trong thư viện/ }));
  expect(input.value).toBe("/personal ");
  expect(document.activeElement).toBe(input);
  type("/per");
  fireEvent.keyDown(input, { key: "Escape" });
  expect(screen.queryByRole("group", { name: "Gợi ý kỹ năng" })).toBeNull();
  type("/pers");
  fireEvent.keyDown(input, { key: "Enter" });
  expect(input.value).toBe("/personal ");
  type("giải thích /personal");
  expect(screen.queryByRole("group", { name: "Gợi ý kỹ năng" })).toBeNull();
});
