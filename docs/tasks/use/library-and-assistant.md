---
title: Library and Assistant
description: Upload and search your private documents, and ask the Assistant about them.
diataxis: how-to
status: active
last_reviewed: 2026-12-03
---

# Library and Assistant

Goal: keep private documents in your Personal Library and ask the Assistant
about them.

Your Personal Library is an owner-only knowledge collection. It's separate from
application knowledge: an application can enable the library, but it never
reads your documents. The Assistant can search the library and the application
knowledge that you may read, and answer with citations.

## Before you begin

- The AI services must be running (`make ai-up`). See the
  [AI installation](../administer/ai-models.md#compose-installation).
- You need the role `role_library_user` of the Personal Library application
  (`personal_library`). The demo seed grants it to the five business accounts;
  otherwise, ask a platform operator.
- Indexing and search need an active `EMBEDDING` model. `make ai-up` binds no
  model; a platform operator binds one in **Quản trị AI** (AI Management).
  Until one is bound,
  documents show **Đang chờ mô hình embedding** (waiting for an embedding
  model). If that model is hosted, a platform operator must also turn on
  **Tri thức cá nhân** (personal knowledge); until then documents show **Đang
  chờ quản trị viên bật tri thức cho mô hình bên ngoài** (waiting for an
  administrator to allow knowledge for an external model).
- The Assistant needs an active `LLM` slot. Search and citations work without
  one; generated answers don't.

## Upload and search

1. Choose **Trung tâm tri thức** (Knowledge Center) in the Workspace sidebar,
   then the **Thư viện cá nhân** (personal library) tab. It opens independently
   of the current application view.
2. Under **Tải tài liệu lên** (upload a document), choose a Markdown (`.md`,
   `text/markdown`) or PDF (`application/pdf`) file up to 20 MiB. Other formats, such as DOCX or images, are refused with `415`
   and the code `UNSUPPORTED_FORMAT`, which lists the accepted types. The File
   Service stores an immutable owner-only original and quarantines it for
   scanning.
3. When the scan is clean, Workspace registers the document. Registering a
   file that the scan rejected answers `422` with the code `FILE_INFECTED`. A
   file that's still being scanned answers `422` with `FILE_NOT_SCANNED`. The
   worker extracts text and provenance through Docling, including English and Vietnamese OCR
   for scanned PDFs. The list shows **Đang chờ đánh chỉ mục** (waiting for
   indexing), **Đang đánh chỉ mục** (indexing), **Sẵn sàng** (ready), or
   **Đánh chỉ mục thất bại** (indexing failed).
4. Search with **Tìm trong tài liệu của bạn** (search your documents), open a citation for a protected preview, or download the
   original. Search and citations become available when the current embedding
   index is complete. If indexing fails, choose **Thử lại** *document* (retry)
   on its row.
5. To remove a document from new retrieval and citations, choose **Xoá**
   *document* (delete) on its row. The File
   Service retains the protected original.

If the last model call for a document has an unknown outcome, **Thử lại** first
asks you to confirm, because another call may use provider resources or incur
costs. Accept the browser dialog to retry. If the hosted knowledge switch denied a
document's indexing, the document stays visible with `MODEL_PROCESSING_DENIED`
and resumes when a platform operator turns on the switch.

## Ask the Assistant

The **Trợ lý** (Assistant) button in the top bar opens conversations,
transcripts, and citations. On desktop, resize or expand the drawer alongside
your work, or switch to fullscreen. Escape exits fullscreen and restores the
previous drawer width. On a narrow screen, the Assistant opens as a
viewport-sized modal. Escape or **Đóng trợ lý** (close assistant) closes the
drawer and returns focus to the trigger. The conversation and your draft remain
available when you reopen it in the current session.

Use **Lịch sử trò chuyện** (conversation history) to switch conversations. Enter sends the question, and
Shift+Enter adds a line break. Answers support Markdown, including tables and
fenced code, and you can copy the whole answer or one code block. After the
first answer, the conversation can get a title generated from your first
question. If the model can't generate one, the default title stays.

- Ask a general question directly or ask about knowledge you can read. To
  search only your Personal Library, start the question with `/personal`.
- An answer may include citations. When evidence is missing, the Assistant can
  explain the limitation or ask a follow-up question.
- Citations are checked against your **current** access each time you open one.
  Losing a role removes new access to the cited original, even if the answer is
  still in your transcript.
- Each conversation belongs to one owner. A message may keep its historical
  snapshot, but the citation still needs a live read.
- A turn that the Assistant can't complete returns `UNAVAILABLE` with a reason:
    - `MODEL_UNAVAILABLE`: no model is bound, or the model is unavailable.
    - `MODEL_CALL_UNCERTAIN`: a call may have reached the provider, and the
      Assistant doesn't send it again.
    - `AUTHORIZATION_CHANGED`: access changed before the answer was stored or
      replayed. Submit a new question to get an answer with your current access.
    - `MODEL_INPUT_TOO_LARGE`: the question and its required context don't fit
      the
      [working context limit](../administer/ai-models.md#assistant-working-context).
- Authorized search results without an answer (`SEARCH_ONLY`) come from
  fixed-scope application answers, not from the Assistant.

Record and work views remain available if the Assistant service is interrupted.

## Privacy and limits

- Only the current owner can read personal knowledge. Holding `role_operator`
  doesn't change this. A revoked library role or a disabled account removes new
  content access even if the document was already indexed.
- Reading a document and sending it to a hosted model are separate decisions.
  Hosted processing of personal content needs the installation-wide
  `Tri thức cá nhân` switch; the default is off.
- The Assistant sends data only through the audited Model Gateway. An operation
  that may have been sent is never resent.
- Supported formats, OCR limits, and the parser trust boundary are in the
  [AI guide](../administer/ai-models.md) and
  [ADR 0011](../../adr/0011-python-intelligence-runtime.md).

## Verification

Run `make test-ai` for PostgreSQL role, ingestion, and citation checks. The Core
File Service path remains separately covered by `scripts/test-rag.sh source` on a
configured installation. The exact authorization predicates are in the
[RAG authorization reference](../../reference/rag/authorization.md).
