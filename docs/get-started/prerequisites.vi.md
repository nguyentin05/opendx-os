---
title: Yêu cầu
description: Docker, Compose và các công cụ cần có trước khi bắt đầu hướng dẫn.
diataxis: tutorial
audience: [evaluator, operator]
status: active
owner: platform
last_reviewed: 2026-11-29
source_reviewed: 2026-11-29
---

# Yêu cầu

Máy của bạn cần có:

- Docker Engine 24 trở lên và Docker Compose v2;
- ít nhất 8 GB RAM dành cho Docker (khuyến nghị 16 GB);
- các cổng `5173`, `5432`, `8080`, `8082`, `8085`, `8091` và `9080` đang trống,
  hoặc đã đổi các giá trị `*_PORT` tương ứng trong `.env` (xem [cổng khác](#other-ports));
- `bash`, `curl` và `git`.

Công cụ không bắt buộc:

- Go 1.24+ và Node.js 22+, chỉ khi bạn build Operator hoặc UI bên ngoài Compose;
- Python 3.12+ kèm PyYAML để chạy bộ kiểm thử Python và tạo dữ liệu demo;
- `postgresql-client` để xem trực tiếp cơ sở dữ liệu.

Mặc định stack chỉ mở cổng trên `127.0.0.1`. Không đưa stack ra mạng không tin
cậy. Tài khoản demo và dữ liệu mẫu chỉ dùng để đánh giá trên máy cá nhân.

## Cổng khác {#other-ports}

Đặt các giá trị `*_PORT` trong `.env` trước lần khởi động đầu tiên. Các địa chỉ
có chứa cổng sẽ đi theo các giá trị này, trừ khi `.env` tự đặt chúng:

| Cổng | Đi theo cổng |
| --- | --- |
| `KEYCLOAK_PORT` | `OIDC_ISSUER_URL` (`http://localhost:<port>/realms/dxos`), `KEYCLOAK_HOSTNAME` và `DXOS_OIDC_ORIGIN` (`http://localhost:<port>`) |
| `WORKSPACE_UI_PORT` | `DXOS_APP_URL` (`http://localhost:<port>`): địa chỉ chuyển hướng đăng nhập mà realm chấp nhận và origin trình duyệt duy nhất mà gateway cho phép |

- File `.env` tạo từ `.env.example` cũ đặt `OIDC_ISSUER_URL` và
  `KEYCLOAK_HOSTNAME` ở cổng `8085`. Hãy xóa hai dòng đó, hoặc đổi chúng cùng
  với `KEYCLOAK_PORT`.
- Keycloak chỉ đọc `DXOS_APP_URL` khi nhập realm vào một volume `keycloak-data`
  mới. Sau khi đổi `WORKSPACE_UI_PORT` trên stack đã có, chạy
  `docker compose down -v` (lệnh này xóa dữ liệu), hoặc thêm địa chỉ mới vào
  client `dxos-portal` trong trang quản trị Keycloak.
- Mở Workspace UI tại `http://localhost:<WORKSPACE_UI_PORT>`. Realm chỉ chấp
  nhận `127.0.0.1` trên cổng `5173` và `15173`.
- Biến được export trong shell thắng giá trị trong `.env`.

Để phục vụ nền tảng trên tên máy khác, xem
[cài đặt](../operations/installation.md#out-of-tree-archive-installation).

Tiếp theo: [chạy stack trên máy](local-stack.md).
