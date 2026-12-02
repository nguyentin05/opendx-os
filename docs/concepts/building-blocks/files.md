---
title: Files
description: How files are uploaded, scanned, attached to records, and served under the record's permissions.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
---

# Files

A file enters the platform untrusted. `cap-process` stores it in private object
storage as `QUARANTINED`, scans it with ClamAV in the background, and serves it
only when it is `CLEAN` and the caller may read it. An application never stores
file bytes in its own tables: a domain column holds the file id, and the
platform decides who can attach, use, and download it.

## Lifecycle

```mermaid
stateDiagram-v2
    [*] --> QUARANTINED: upload (stored, hashed)
    QUARANTINED --> QUARANTINED: scanner error, retry with backoff
    QUARANTINED --> CLEAN: ClamAV reports OK
    QUARANTINED --> INFECTED: ClamAV reports a signature
    CLEAN --> [*]
    INFECTED --> [*]
```

1. **Upload.** `POST /api/cap/process/files/upload` takes a multipart form with
   `app_id` and `file`. The caller must hold a role in that application. The
   content type is detected from the bytes, not the file name: attachments may
   be PDF, PNG, or JPEG, at most 20 MiB. cap-process writes the object to
   `<app_id>/<file_id>` in the bucket and records its SHA-256 hash, size, type,
   and uploader in a `core.files` row with `scan_status = QUARANTINED`. If the
   row write fails, cap-process removes the object.
2. **Scan.** Every second cap-process claims up to 50 due quarantined files. It
   reads each object back, checks the hash, and streams it to ClamAV. Only an
   explicit clean or infected answer changes the status, and only if the row
   still matches what was claimed. A scanner error leaves the file quarantined
   and retries it later, waiting up to about four minutes between attempts.
3. **Attach.** The client stores the file id in a declared attachment column,
   such as `quote_file_id`. A database trigger accepts only a file of the same
   application that the acting user uploaded, so nobody can attach someone
   else's file and then read it through their own record.
4. **Use.** cap-process refuses a command listed in the column's
   `requireCleanOnCommands` with `422` unless the attached file is `CLEAN`.
5. **Download.** `GET /api/cap/process/files/{file_id}` serves the bytes to the
   uploader, or to a caller whose role can read a record that holds the file in
   an attachment column visible to that role. The file must be `CLEAN`.
   cap-process checks the hash again and checks access a second time after it
   reads the object, so a revocation during the download is honored.

`core.files` identity and content metadata (id, application, object key, name,
hash, type, size, uploader) are immutable. Replacing a file means uploading a
new one, which gets a new id and its own scan.

## Example: the vendor quote

A requester uploads the vendor's quote PDF and puts its id in
`quote_file_id` on a draft request. Every procurement role can read the
quote's `file_name` and `scan_status` through `sharedAccess` on `core.files`.
If the requester presses **Submit** before the scan finishes, cap-process
refuses `submit` with `422`; a moment later it succeeds. The department manager opens the request and downloads the
quote: they did not upload it, but their role can read the request and its
`quote_file_id` column. A manager of another department gets `404`, as if the
file did not exist. `approve` and `approve_budget` check again that the quote is
still `CLEAN`.

## Personal Library files

The personal library uses the same store with a different read policy.
`RAG_PRIVATE_UPLOAD_ENABLED` turns on
`POST /api/cap/process/files/private/upload`, which accepts PDF or UTF-8
Markdown for an application that enables the personal library. Such a file is `OWNER_ONLY`: only its uploader
can download it. The cap-ai worker reads it through a separate internal
listener, never the gateway, and only with a short-lived delegation for that
exact clean file and hash. [Knowledge sources](../intelligence/knowledge-sources.md)
explains the rest.

## What guarantees you get

- No file is served, or accepted by a command that requires it clean, before
  ClamAV has reported it clean.
- The bytes served are the bytes that were scanned: the hash recorded at upload
  is checked before scanning and on every download.
- A file is readable only by its uploader or through a record the caller can
  read now; a refusal looks the same as a missing file.
- Only its uploader can attach a file to a record.

## Limits

- Attachments are limited to PDF, PNG, and JPEG up to 20 MiB; there is no
  preview, conversion, or OCR on the attachment path.
- A file stays quarantined for as long as ClamAV is unreachable; there is no
  timeout that marks it failed.
- The platform does not delete files: infected and unattached objects stay
  in storage, unreadable through the API. There is no retention policy yet.
- One attachment column holds one file id.

## Related

- [Files, OT, and BI](../../reference/data-contracts/files-ot-bi.md#files)
- [Capability routes](../../reference/api/capability-routes.md)
- [Attachments in the manifest schema](../../reference/manifest/schema.md#tables)
- [Requests](../../tasks/use/requests.md#attach-the-quote)
- [Commands and states](commands-and-states.md)
- [Security model](../security/index.md), [Authorization](../security/authorization.md),
  and [Audit](../security/audit.md)
