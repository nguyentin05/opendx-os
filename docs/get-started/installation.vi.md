---
title: Cài đặt
description: Cài OpenDX-OS trên một máy với Docker Compose.
diataxis: tutorial
audience: [evaluator, operator]
status: active
owner: platform
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Cài đặt

Hướng dẫn này cài OpenDX-OS trên một máy với Docker Compose và kiểm tra mọi
service đều trả lời. Với bản release archive, một deployment Compose production
hoặc Kubernetes, dùng [Cài bằng Compose](../tasks/operate/install-compose.md)
hoặc [Triển khai trên Kubernetes](../tasks/operate/deploy-kubernetes.md).

## Bạn cần gì

Một máy có:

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
[Cài bằng Compose](../tasks/operate/install-compose.md#out-of-tree-archive-installation).

## Khởi động stack

Từ thư mục gốc của repository:

```bash
scripts/init-env.sh          # ghi .env với secret ngẫu nhiên
docker compose up -d --build
scripts/test-compose.sh      # chờ service và kiểm tra từng entry point
```

Lần khởi động đầu tiên tạo cơ sở dữ liệu, bật các capability trong
`ENABLED_CAPABILITIES` và cài các gói ứng dụng dưới `apps/`. Mật khẩu cơ sở dữ
liệu và database của Kestra chỉ được tạo một lần cho mỗi data volume; sau khi
đổi chúng, phải tạo lại volume bằng `docker compose down -v`.

## Những gì đang chạy

| Service | Địa chỉ trên máy |
| --- | --- |
| Workspace UI (App Shell) | <http://localhost:5173> |
| API gateway (APISIX) | <http://localhost:9080> |
| Hasura GraphQL API (console bị tắt) | <http://localhost:8080> |
| Keycloak admin | <http://localhost:8085/admin> |
| Kestra | <http://localhost:8082> |
| cap-process (gọi trực tiếp; client đi qua gateway) | <http://localhost:8091> |
| PostgreSQL | `localhost:5432` |

Đây là các cổng mặc định; nếu `.env` đặt giá trị `*_PORT` khác, hãy dùng các cổng đó
([cổng khác](#other-ports)).

Các service tri thức (cap-ai, thư viện cá nhân và Trợ lý) không nằm trong stack
này. Khởi động chúng bằng `make ai-up`; [hướng dẫn AI](../tasks/administer/ai-models.md#compose-installation)
trình bày các credential và service bổ sung.

Service `operator` đối soát `apps/` mỗi 30 giây. Nó cài gói mới hoặc đã đổi,
triển khai workflow của gói lên Kestra và sửa metadata Hasura bị thay đổi bằng
tay. Theo dõi bằng:

```bash
docker compose logs -f operator
```

Khi Operator dừng, các ứng dụng đã cài vẫn tiếp tục phục vụ; service runtime
không gọi Operator theo từng request.

## Kiểm tra cài đặt

```bash
scripts/test-compose.sh
docker compose ps
```

Nếu một service không healthy, xem log trước khi đổi cấu hình:

```bash
docker compose logs --tail=100 <service>
```

[Hướng dẫn xử lý sự cố](../tasks/operate/troubleshooting.md) liệt kê những lỗi
thường chặn lần cài đặt đầu tiên.

## Dừng hoặc đặt lại

```bash
docker compose down       # dừng, giữ cơ sở dữ liệu và object store
docker compose down -v    # dừng và xoá volume
```

`down -v` xoá toàn bộ dữ liệu. Chỉ dùng khi bạn muốn bắt đầu từ một cài đặt
trống, ví dụ sau khi đổi mật khẩu cơ sở dữ liệu.

Tiếp theo: [hoàn thành đề nghị đầu tiên](quickstart.md).
