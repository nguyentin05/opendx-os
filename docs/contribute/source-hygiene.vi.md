---

title: Duy trì chất lượng mã nguồn
description: Các SPDX header, kiểu kết thúc dòng và metadata bắt buộc của repository.
diataxis: how-to
audience: [platform-developer]
status: active
owner: platform
last_reviewed: 2026-11-18
---


# Cấp phép và duy trì chất lượng mã nguồn

Áp dụng khi tạo/chỉnh sửa tệp mã nguồn, metadata phân phối hoặc chuẩn bị phát hành. Apache-2.0 là giấy phép được lựa chọn cho mã nguồn do dự án tự viết. Mục tiêu PoF là "50/50"; việc chấm điểm yêu cầu phải có bộ quy tắc chính thức, phiên bản áp dụng và bằng chứng tương ứng, không được suy luận rằng dự án đạt mục tiêu chỉ vì có một checklist.

## Header theo định dạng tệp

| Loại tệp tự viết | Quy tắc |
| --- | --- |
| `.go`, `.ts`, `.tsx` | Đặt comment `// SPDX-License-Identifier: Apache-2.0` và dòng bản quyền ở đầu tệp; giữ nguyên các phần mở đầu hợp lệ và chỉ thị build |
| `.py`, `.sh` | Giữ shebang ở dòng 1 nếu có; giữ khai báo encoding hợp lệ; đặt comment `# SPDX-License-Identifier: Apache-2.0` và dòng bản quyền ngay sau phần mở đầu |
| `.sql` | Sử dụng comment `--` cho SPDX và thông tin bản quyền |
| `.yaml`, `.yml`, `Makefile`, `Dockerfile` | Sử dụng comment `#` cho SPDX và thông tin bản quyền |
| JSON, lockfile, Markdown, `SKILL.md`, binary/image | Không chèn header nội tuyến; giữ định dạng/parser hợp lệ và ghi nhận phạm vi giấy phép/ghi công thông qua metadata phân phối phù hợp |

Thông tin bản quyền dành cho mã nguồn tự viết: `Copyright 2026 DX-OS Open-Core Contributors`. Toàn văn giấy phép nằm trong `LICENSE`; không cần sao chép nội dung này vào từng tệp. Các tệp được tạo tự động hoặc của bên thứ ba phải giữ nguyên metadata từ nguồn hoặc công cụ tạo ra chúng và không được chuyển sang giấy phép bản quyền của dự án. `SKILL.md` phải giữ YAML frontmatter ở đầu tệp.

## Kiểm tra tự động

`make check-hygiene` chạy `scripts/check_hygiene.py` và chỉ sử dụng thư viện tiêu chuẩn của Python. Công cụ xác minh rằng:

- Các metadata phân phối bắt buộc tồn tại và không rỗng: `LICENSE`, `NOTICE`, `COPYRIGHT.txt`, `README.md`, `CHANGELOG.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md` và `SECURITY.md`;
- Các định dạng mã nguồn tự viết được liệt kê ở trên có SPDX header và dòng bản quyền;
- Các tệp văn bản sử dụng UTF-8 và ký tự xuống dòng LF.

Bước kiểm tra này không kiểm tra cấu hình editor hoặc ignore, giấy phép của dependency hay ranh giới kiến trúc. Việc ghi nhận thông tin về dependency vẫn thuộc quy trình review phát hành, còn `make check-architecture` chịu trách nhiệm kiểm tra ranh giới giữa các Tier.

## Chất lượng mã nguồn và artifact

- Các tệp văn bản sử dụng UTF-8 và LF. Không thay đổi kiểu kết thúc dòng của các tệp binary. Khôi phục dependency từ manifest/lockfile; không commit `node_modules/`, `vendor/` hoặc `.venv/`, và không sao chép mã thư viện vào mã nguồn của dự án.

Nội dung artifact, SBOM, các quy tắc loại trừ archive và bằng chứng cài đặt được quy định trong [phát hành](releasing.vi.md). Khi chưa có bộ quy tắc PoF chính thức, chỉ báo cáo những yêu cầu thực tế của dự án đã được kiểm tra; không có checklist nào bảo đảm đạt được một mức điểm cụ thể.
