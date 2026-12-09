// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors

const wordCounts = [12, 8, 5];

export function normalize(text: string): string {
  return text
    .toLowerCase()
    .normalize("NFC")
    .replace(/\u00ad/g, "")
    .replace(/-\r?\n/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

function words(text: string): string[] {
  return text ? text.split(" ") : [];
}

export function findSnippet(
  haystack: string,
  snippet: string,
): { start: number; end: number } | null {
  const text = normalize(haystack);
  const target = normalize(snippet);
  if (!text || !target) return null;
  const parts = words(target);
  for (const count of wordCounts) {
    const probe = parts.slice(0, count).join(" ");
    if (!probe) continue;
    const start = text.indexOf(probe);
    if (start === -1) continue;
    return {
      start,
      end: start + Math.min(target.length, text.length - start),
    };
  }
  return null;
}
