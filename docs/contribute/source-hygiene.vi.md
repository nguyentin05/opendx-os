---
title: Quản lý mã nguồn
description: Header SPDX, line ending và metadata kho bắt buộc.
diataxis: how-to
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Giấy phép và quản lý mã nguồn

Tuân thủ các quy tắc này khi bạn tạo hoặc sửa tệp nguồn, thay đổi metadata phân
phối hoặc chuẩn bị một bản phát hành. Mã nguồn của chính dự án sử dụng giấy phép
Apache-2.0.

“50/50” là mục tiêu PoF. Điểm số chỉ có ý nghĩa khi có quy tắc chính thức,
phiên bản áp dụng và bằng chứng phù hợp; một checklist không tự chứng minh điểm
số đó.

## Header theo định dạng {#headers-by-format}

| Self-written file type | Rule |
| --- | --- |
| `.go`, `.ts`, `.tsx` | Phải có comment `// SPDX-License-Identifier: Apache-2.0` và dòng copyright ở đầu tệp; giữ nguyên prologue và build directive hợp lệ |
| `.py`, `.sh` | Giữ shebang ở dòng 1 nếu có; giữ nguyên khai báo encoding hợp lệ; đặt comment `# SPDX-License-Identifier: Apache-2.0` và copyright ngay sau prologue |
| `.sql` | Dùng comment `--` cho SPDX và copyright |
| `.yaml`, `.yml`, `Makefile`, `Dockerfile` | Dùng comment `#` cho SPDX và copyright |
| JSON, lockfile, Markdown, `SKILL.md`, binary và image | Không chèn header nội tuyến; giữ định dạng hợp lệ cho parser và ghi phạm vi license cùng attribution trong metadata phân phối phù hợp |

Dòng copyright cho code tự viết là
`Copyright 2026 DX-OS Open-Core Contributors`. Nội dung license đầy đủ nằm trong
`LICENSE`; không sao chép license đó vào từng tệp. Các tệp được tạo ra hoặc của
bên thứ ba giữ metadata từ nguồn hoặc công cụ tạo; không cấp lại license cho
chúng theo copyright của dự án. `SKILL.md` giữ YAML front matter ở đầu tệp.

## Kiểm tra tự động {#automated-checks}

`make check-hygiene` chạy `scripts/check_hygiene.py` chỉ bằng thư viện chuẩn của
Python. Script kiểm tra rằng:

- Metadata phân phối bắt buộc tồn tại và không trống: `LICENSE`, `NOTICE`,
  `COPYRIGHT.txt`, `README.md`, `CHANGELOG.md`, `CONTRIBUTING.md`,
  `CODE_OF_CONDUCT.md` và `SECURITY.md`.
- Các định dạng source do dự án tự viết nêu trên mang header SPDX và dòng
  copyright.
- Tệp văn bản dùng UTF-8 và line ending LF.

Kiểm tra không xem xét thiết lập editor hoặc ignore, license dependency, hoặc
ranh giới kiến trúc. Attribution của dependency là một phần trong quá trình rà
soát phát hành, còn `make check-architecture` kiểm tra ranh giới Tier.

## Quản lý mã nguồn và artifact {#hygiene-and-artifacts}

Tệp văn bản dùng UTF-8 và LF. Không thay đổi line ending của binary. Khôi phục
dependency từ manifest và lockfile; không commit `node_modules/`, `vendor/`
hoặc `.venv/`, đồng thời không sao chép code thư viện vào mã nguồn dự án.

[Phát hành](releasing.md) định nghĩa nội dung artifact, SBOM, phần loại trừ của
archive và bằng chứng cài đặt. Khi chưa có quy tắc PoF chính thức, chỉ báo cáo
những yêu cầu của dự án mà bạn thực sự đã kiểm tra; không checklist nào tự bảo
đảm được điểm số.
