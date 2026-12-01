// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 DX-OS Open-Core Contributors
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.

package files

import (
	"bytes"
	"errors"
	"testing"
)

func TestOversizeUploadRejected(t *testing.T) {
	if _, _, e := readContent(bytes.NewReader(append([]byte("%PDF-1.7\n"), make([]byte, MaxSize)...))); e == nil {
		t.Fatal("oversize accepted")
	}
}
func TestContentAllowlist(t *testing.T) {
	for _, b := range [][]byte{[]byte("hello"), []byte("<html>bad</html>")} {
		if _, _, e := readContent(bytes.NewReader(b)); e == nil {
			t.Fatal("unsupported MIME accepted")
		}
	}
	if _, m, e := readContent(bytes.NewBufferString("%PDF-1.7\n")); e != nil || m != "application/pdf" {
		t.Fatalf("PDF: %s %v", m, e)
	}
}

func TestUnsupportedFormatsAreNamed(t *testing.T) {
	docx := []byte("PK\x03\x04\x14\x00\x06\x00word/document.xml")
	if _, _, e := readContent(bytes.NewReader(docx)); !errors.Is(e, ErrFormat) || !errors.Is(e, ErrContent) {
		t.Fatalf("DOCX attachment: %v", e)
	}
	if _, _, e := readPrivateContent("notes.docx", bytes.NewReader(docx)); !errors.Is(e, ErrFormat) {
		t.Fatalf("DOCX library file: %v", e)
	}
	// The library parses PDF and Markdown only, so an image is refused there.
	png := []byte("\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
	if _, _, e := readPrivateContent("scan.png", bytes.NewReader(png)); !errors.Is(e, ErrFormat) {
		t.Fatalf("PNG library file: %v", e)
	}
	if _, m, e := readPrivateContent("notes.md", bytes.NewBufferString("# Notes\n")); e != nil || m != "text/markdown" {
		t.Fatalf("Markdown: %s %v", m, e)
	}
	// Invalid Markdown text is a content refusal, not a format one.
	if _, _, e := readPrivateContent("notes.md", bytes.NewBufferString("a\x00b")); !errors.Is(e, ErrContent) || errors.Is(e, ErrFormat) {
		t.Fatalf("Markdown with NUL: %v", e)
	}
}
