---
title: Giới thiệu
description: OpenDX-OS là gì, dành cho ai và nên bắt đầu từ đâu.
diataxis: tutorial
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Giới thiệu

OpenDX-OS là nền tảng mã nguồn mở theo ba tầng dành cho các ứng dụng nghiệp
vụ nội bộ. Một ứng dụng là gói khai báo gồm dữ liệu, vai trò, lệnh, workflow,
màn hình và tri thức. Nền tảng sinh và phục vụ ứng dụng từ các khai báo đó mà
không cần backend riêng cho từng ứng dụng.

Nền tảng có ba tầng:

- **Tầng 1** là hạ tầng dùng chung: PostgreSQL (cơ sở dữ liệu), Hasura (API
  GraphQL), Keycloak (đăng nhập), `dxos-authz` (xác định các vai trò mà người
  gọi đang có), APISIX (API gateway), Kestra (workflow engine), SeaweedFS (lưu
  trữ đối tượng) và ClamAV (quét virus).
- **Tầng 2** là các capability service có thể tái sử dụng (Human, Process,
  Data và Intelligence) cùng App Shell — Workspace UI dựng màn hình của từng
  ứng dụng từ các khai báo.
- **Tầng 3** là gói ứng dụng: manifest khai báo dữ liệu, vai trò, lệnh và màn
  hình. Workflow và tri thức là phần bổ sung tùy chọn. Gói không chứa mã
  service.

Operator là chương trình Go (`dxos-operator`) nằm ngoài luồng xử lý request.
Nó xác thực và lập kế hoạch cho gói, tạo các bảng SQL (DDL) và quyền Hasura,
rồi cài đặt, nâng cấp hoặc gỡ gói. Khi Operator dừng, các ứng dụng đã cài vẫn
tiếp tục phục vụ.

[Bảng thuật ngữ](../reference/glossary.md) định nghĩa các thuật ngữ khác dùng
trong tài liệu, như capability, command và work item.

## Dành cho ai {#who-its-for}

- **Người đánh giá** cài stack trên một máy trạm và chạy một đề nghị mua sắm
  qua chuỗi phê duyệt trong tổ chức demo.
- **Người phát triển ứng dụng** thêm ứng dụng bằng cách khai báo bảng, vai
  trò, lệnh và màn hình, đồng thời bổ sung tri thức cho ứng dụng.
- **Người dùng cuối** làm việc trong các ứng dụng đã cài và, khi dịch vụ tri
  thức đang chạy, sử dụng thư viện riêng cùng Trợ lý.
- **Điều hành viên nền tảng** có vai trò `role_operator`: họ cấp vai trò, xếp
  mọi người vào phòng ban và quản lý model AI.
- **Kỹ sư vận hành** chạy cùng nền tảng bằng Docker Compose hoặc trên
  Kubernetes.

OpenDX-OS đang được phát triển. Một số hợp đồng đã được triển khai, một số
khác đang được lên kế hoạch. Mọi nội dung được mô tả trong các trang Bắt đầu
đều hoạt động hiện nay; [lộ trình](https://github.com/nguyentin05/opendx-os/blob/main/ROADMAP.md)
theo dõi các phần dự kiến triển khai.

## Bắt đầu tại đây {#start-here}

1. [Cài đặt OpenDX-OS](installation.md) trên máy trạm bằng Docker Compose.
2. [Chạy hướng dẫn bắt đầu nhanh](quickstart.md): tạo dữ liệu tổ chức demo,
   dùng script chạy một đề nghị mua sắm qua chuỗi phê duyệt và kiểm tra kết quả
   trong Workspace UI. Phần tùy chọn hướng dẫn bạn tự gửi và phê duyệt một đề
   nghị.

Bạn cần Docker Engine với Docker Compose v2, `bash`, `curl`, `git` và Python
3.12 trở lên. Trang [Yêu cầu](installation.md#what-you-need) nêu chi tiết.
Bạn không cần biết trước về dự án.

## Tiếp theo nên xem gì {#where-to-go-next}

| Bạn muốn | Truy cập |
| --- | --- |
| Hiểu thiết kế trước khi sử dụng | [Khái niệm](../concepts/index.md) |
| Từng bước xây dựng ứng dụng | [Hướng dẫn](../tutorials/index.md) |
| Thực hiện một công việc cụ thể | [Tác vụ](../tasks/index.md) |
| Tra cứu hợp đồng, trường hoặc lệnh | [Tham chiếu](../reference/index.md) |
| Đọc quyết định và lý do đưa ra quyết định | [Quyết định thiết kế](../adr/index.md) |
| Thay đổi chính nền tảng | [Đóng góp](../contribute/index.md) |
