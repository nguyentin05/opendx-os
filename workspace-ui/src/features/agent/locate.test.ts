// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors
import { expect, it } from "vitest";
import { findSnippet, normalize } from "./locate";

it("collapses whitespace, joins a hyphenated line break, and applies NFC", () => {
  expect(normalize("  Nhà   máy\u00ad sản xuất \n\t van  ")).toBe(
    "nhà máy sản xuất van",
  );
  expect(normalize("docu-\nment")).toBe("document");
  expect(normalize("VA\u0301N")).toBe("ván");
  expect(normalize("VA\u0301N")).toBe(normalize("VÁN"));
});

it("finds an exact paragraph and reports the range in the normalized text", () => {
  const haystack = "Đầu\n\nĐoạn   cần tìm nằm ở đây.\n\nCuối";
  const match = findSnippet(haystack, "Đoạn cần tìm nằm ở đây.");
  expect(match).not.toBeNull();
  const text = normalize(haystack);
  expect(text.slice(match!.start, match!.end)).toBe("đoạn cần tìm nằm ở đây.");
  expect(match!.end - match!.start).toBe("đoạn cần tìm nằm ở đây.".length);
});

it("falls back to the first 8 words when the full snippet differs", () => {
  const haystack =
    "Mở đầu. Đơn xin nghỉ phép cần quản lý trực tiếp phê duyệt trước hai ngày làm việc và còn nhiều nội dung khác.";
  const snippet =
    "Đơn xin nghỉ phép cần quản lý trực tiếp phê duyệt trước ba ngày.";
  const match = findSnippet(haystack, snippet);
  expect(match).not.toBeNull();
  const text = normalize(haystack);
  const probe = "đơn xin nghỉ phép cần quản lý trực tiếp phê duyệt";
  expect(text.slice(match!.start, match!.start + probe.length)).toBe(probe);
  expect(match!.end - match!.start).toBe(normalize(snippet).length);
});

it("falls back to the first 5 words when even 8 words do not match", () => {
  const haystack = "Quy trình phê duyệt chi phí bắt đầu từ phòng ban.";
  const snippet = "Quy trình phê duyệt chi phí cần gửi trước.";
  const match = findSnippet(haystack, snippet);
  expect(match).not.toBeNull();
  const text = normalize(haystack);
  expect(text.slice(match!.start, match!.start + 23)).toBe(
    "quy trình phê duyệt chi",
  );
});

it("returns null when no window matches", () => {
  expect(findSnippet("Một văn bản khác.", "Đoạn trích không có ở đây.")).toBeNull();
  expect(findSnippet("", "bất kỳ")).toBeNull();
  expect(findSnippet("bất kỳ", "")).toBeNull();
});
