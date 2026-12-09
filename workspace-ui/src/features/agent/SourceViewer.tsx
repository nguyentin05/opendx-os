// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors
import { useEffect, useRef, useState } from "react";
import type {
  PDFDocumentLoadingTask,
  PDFDocumentProxy,
  RenderTask,
} from "pdfjs-dist";
import type { TextItem } from "pdfjs-dist/types/src/display/api";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import { AgentIconButton } from "./AgentIcons";
import { MarkdownRenderer } from "./MarkdownRenderer";
import type { CitationPreview } from "./client";
import { findSnippet, normalize } from "./locate";

const markdownBlocks = "p, li, td, th, pre, blockquote";
const markdownHeadings = "h1, h2, h3, h4, h5, h6";
const notLocated = "Không định vị chính xác được đoạn trích dẫn.";

function citedPage(preview: CitationPreview) {
  const page = preview.positions[0]?.page_no;
  return page && page > 0 ? page : 1;
}

let pdfjs: Promise<typeof import("pdfjs-dist")> | undefined;

function loadPdf() {
  pdfjs ??= import("pdfjs-dist").then((module) => {
    module.GlobalWorkerOptions.workerSrc = workerUrl;
    return module;
  });
  return pdfjs;
}

function pageText(items: TextItem[]) {
  const spans: Array<{ start: number; end: number }> = [];
  let text = "";
  for (const item of items) {
    const piece = normalize(item.str);
    if (text && piece) text += " ";
    spans.push({ start: text.length, end: text.length + piece.length });
    text += piece;
  }
  return { text, spans };
}

function MarkdownSource({
  blob,
  preview,
}: {
  blob: Blob;
  preview: CitationPreview;
}) {
  const [content, setContent] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [missing, setMissing] = useState(false);
  const panel = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let active = true;
    void blob
      .text()
      .then((text) => {
        if (active) setContent(text);
      })
      .catch(() => {
        if (active) setFailed(true);
      });
    return () => {
      active = false;
    };
  }, [blob]);

  useEffect(() => {
    const root = panel.current;
    if (content === null || !root) return;
    const trail = preview.section_path;
    const section = trail && trail.length ? trail[trail.length - 1] : undefined;
    const heading = section
      ? [...root.querySelectorAll<HTMLElement>(markdownHeadings)].find(
          (element) => normalize(element.textContent ?? "") === normalize(section),
        )
      : undefined;
    const blocks = [...root.querySelectorAll<HTMLElement>(markdownBlocks)].filter(
      (element) =>
        !heading ||
        Boolean(
          heading.compareDocumentPosition(element) &
            Node.DOCUMENT_POSITION_FOLLOWING,
        ),
    );
    const snippet = preview.snippet ?? "";
    const hit = snippet
      ? blocks.find((element) => findSnippet(element.textContent ?? "", snippet))
      : undefined;
    if (hit) {
      hit.classList.add("source-hit");
      hit.scrollIntoView?.({ block: "center" });
    } else if (heading) {
      heading.scrollIntoView?.({ block: "center" });
    }
    setMissing(!hit && !heading && Boolean(snippet));
  }, [content, preview]);

  return (
    <div className="source-scroll" ref={panel}>
      {content !== null && <MarkdownRenderer content={content} />}
      {(failed || missing) && <p>{notLocated}</p>}
    </div>
  );
}

function PdfSource({
  blob,
  preview,
  page,
  onPages,
}: {
  blob: Blob;
  preview: CitationPreview;
  page: number;
  onPages: (pages: number) => void;
}) {
  const [doc, setDoc] = useState<PDFDocumentProxy | null>(null);
  const [loading, setLoading] = useState(true);
  const [missing, setMissing] = useState(false);
  const canvas = useRef<HTMLCanvasElement>(null);
  const layer = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let active = true;
    let task: PDFDocumentLoadingTask | undefined;
    void (async () => {
      const module = await loadPdf();
      const data = new Uint8Array(await blob.arrayBuffer());
      task = module.getDocument({ data });
      const pdf = await task.promise;
      if (!active) return;
      onPages(pdf.numPages);
      setDoc(pdf);
    })().catch(() => {
      if (active) {
        setLoading(false);
        setMissing(true);
      }
    });
    return () => {
      active = false;
      void task?.destroy().catch(() => {
        // A failed load has nothing left to release.
      });
    };
  }, [blob, onPages]);

  useEffect(() => {
    if (!doc) return;
    let active = true;
    let task: RenderTask | undefined;
    setLoading(true);
    setMissing(false);
    void (async () => {
      const module = await loadPdf();
      const current = await doc.getPage(page);
      const width = layer.current?.clientWidth || 640;
      const base = current.getViewport({ scale: 1 });
      const viewport = current.getViewport({ scale: width / base.width });
      const ratio = window.devicePixelRatio || 1;
      const output = canvas.current;
      if (!output) return;
      output.width = Math.floor(viewport.width * ratio);
      output.height = Math.floor(viewport.height * ratio);
      output.style.width = `${viewport.width}px`;
      output.style.height = `${viewport.height}px`;
      task = current.render({
        canvas: output,
        viewport,
        transform: ratio === 1 ? undefined : [ratio, 0, 0, ratio, 0, 0],
      });
      await task.promise;
      if (!active) return;
      setLoading(false);

      const container = layer.current;
      for (const node of container?.querySelectorAll(".source-hit") ?? [])
        node.remove();
      if (!container || page !== citedPage(preview)) return;
      const text = await current.getTextContent();
      if (!active) return;
      const items = text.items.filter(
        (item): item is TextItem => "str" in item,
      );
      const { text: words, spans } = pageText(items);
      const match = findSnippet(words, preview.snippet ?? "");
      if (!match) {
        setMissing(Boolean(preview.snippet));
        return;
      }
      items.forEach((item, index) => {
        const span = spans[index];
        if (span.end <= match.start || span.start >= match.end) return;
        const box = module.Util.transform(viewport.transform, item.transform);
        const height = Math.hypot(box[2], box[3]);
        const hit = document.createElement("div");
        hit.className = "source-hit";
        hit.style.left = `${box[4]}px`;
        hit.style.top = `${box[5] - height}px`;
        hit.style.width = `${item.width * viewport.scale}px`;
        hit.style.height = `${height}px`;
        container.append(hit);
      });
      container
        .querySelector<HTMLElement>(".source-hit")
        ?.scrollIntoView?.({ block: "center" });
    })().catch(() => {
      if (!active) return;
      setLoading(false);
      setMissing(true);
    });
    return () => {
      active = false;
      task?.cancel();
    };
  }, [doc, page, preview]);

  return (
    <div className="source-scroll">
      {loading && <p role="status">Đang mở tài liệu…</p>}
      <div className="source-page" ref={layer}>
        <canvas ref={canvas} aria-label={`Trang ${page}`} />
      </div>
      {missing && !loading && <p>{notLocated}</p>}
    </div>
  );
}

export function SourceViewer({
  blob,
  preview,
  onClose,
}: {
  blob: Blob;
  preview: CitationPreview;
  onClose: () => void;
}) {
  const [page, setPage] = useState(() => citedPage(preview));
  const [pages, setPages] = useState(0);
  const pdf = preview.media_type === "application/pdf";

  return (
    <aside className="agent-preview source-viewer" aria-label="Tài liệu gốc">
      <div className="agent-preview-heading">
        <h3>{preview.title}</h3>
        {pdf && (
          <span className="source-pages">
            Trang {page}
            {pages > 0 && `/${pages}`}
          </span>
        )}
        {pdf && (
          <div className="source-page-buttons">
            <button type="button" disabled={page <= 1} onClick={() => setPage(page - 1)}>
              Trang trước
            </button>
            <button
              type="button"
              disabled={pages > 0 && page >= pages}
              onClick={() => setPage(page + 1)}
            >
              Trang sau
            </button>
          </div>
        )}
        <AgentIconButton icon="close" label="Đóng tài liệu" onClick={onClose} />
      </div>
      {pdf && (
        <PdfSource blob={blob} preview={preview} page={page} onPages={setPages} />
      )}
      {preview.media_type === "text/markdown" && (
        <MarkdownSource blob={blob} preview={preview} />
      )}
    </aside>
  );
}
