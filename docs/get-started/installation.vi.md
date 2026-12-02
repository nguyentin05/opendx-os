---
title: Cài đặt
description: Cài OpenDX-OS trên một máy trạm bằng Docker Compose.
diataxis: tutorial
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Cài đặt

Hướng dẫn này cài OpenDX-OS trên một máy trạm bằng Docker Compose và kiểm tra
từng service có phản hồi. Nếu cần cài từ release archive, triển khai Compose
production hoặc Kubernetes, hãy xem [Cài bằng Compose](../tasks/operate/install-compose.md)
hoặc [Triển khai trên Kubernetes](../tasks/operate/deploy-kubernetes.md).

## Yêu cầu {#what-you-need}

Máy trạm cần có:

- Docker Engine 24 trở lên và Docker Compose v2.
- Ít nhất 8 GB RAM dành cho Docker (khuyến nghị 16 GB).
- Kết nối Internet trong lần khởi động đầu tiên để tải container image.
- Các cổng `5173`, `5432`, `8080`, `8082`, `8085`, `8091` và `9080` chưa được
  sử dụng, hoặc các giá trị `*_PORT` tương ứng đã được đổi trong `.env` (xem
  [Cổng khác](#other-ports)).
- `bash`, `curl` và `git`. Script của dự án viết bằng `bash`, và các bài kiểm
  thử tự động chạy trên Linux.
- Python 3.12 trở lên để chạy script tạo dữ liệu demo trong
  [Bắt đầu nhanh](quickstart.md). Script chỉ cần thư viện chuẩn.

Công cụ tùy chọn:

- `make`, chỉ cần cho lệnh `make ai-up` khởi động dịch vụ tri thức. Nếu không
  có `make`, hãy chạy `scripts/ai-up.sh`.
- Go (phiên bản ghi trong `go.mod` của từng module, hiện là 1.27) và Node.js
  22 trở lên, chỉ khi bạn build Operator hoặc UI bên ngoài Compose.
- PyYAML, chỉ cần cho bộ kiểm thử Python.
- `postgresql-client` để kiểm tra cơ sở dữ liệu trực tiếp.

!!! warning "Chỉ đánh giá cục bộ"
    Mặc định, các cổng được publish chỉ bind vào `127.0.0.1`. Không đưa stack
    ra mạng không đáng tin cậy. Thông tin đăng nhập demo và dữ liệu được tạo
    sẵn chỉ dành cho việc đánh giá cục bộ.

## Khởi động stack {#start-the-stack}

1. Lấy mã nguồn và chuyển đến thư mục gốc của repository:

    ```bash
    git clone https://github.com/nguyentin05/opendx-os
    cd opendx-os
    ```

    Chạy mọi lệnh tiếp theo trên trang này và trang Bắt đầu nhanh từ thư mục đó.

2. Tạo `.env` với secret ngẫu nhiên:

    ```bash
    scripts/init-env.sh          # ghi .env với secret ngẫu nhiên
    ```

    Script in ra dòng dạng `[init-env] wrote <path>/.env with <n> random secrets (mode 600)`.
    Script không ghi đè `.env` đã có; truyền `--force` để thay thế.

3. Tùy chọn: chỉnh `.env` trước lần khởi động đầu tiên.

    - Nếu một cổng mặc định đang được sử dụng trên máy, đổi giá trị `*_PORT`
      tương ứng. Trang [Cổng khác](#other-ports) liệt kê các biến.
    - Nếu bạn định dùng bản cài đặt không có dữ liệu demo, đặt
      `BOOTSTRAP_OPERATOR_EMAIL` thành email của quản trị viên đầu tiên.
      [Điều hành viên nền tảng đầu tiên](#first-platform-operator) giải thích
      các bước còn lại.

4. Build và khởi động service:

    ```bash
    docker compose up -d --build
    ```

    Lần chạy đầu tiên tạo cơ sở dữ liệu và nạp các capability có tên trong
    `ENABLED_CAPABILITIES` ở `.env`. Sau đó Operator cài các gói ứng dụng mẫu
    trong `apps/`. Danh sách này có `cap-data`: lần chạy đầu tạo schema cơ sở
    dữ liệu của capability, nhưng stack này chưa chạy service `cap-data` (xem
    [Giới hạn](../concepts/architecture/index.md#limits)).

    <!-- vale Google.We = NO -->
    Trên máy kiểm thử của chúng tôi, lệnh này mất 82 giây; lần đầu tải container
    image có thể mất thêm thời gian.
    <!-- vale Google.We = YES -->

5. Chờ service khởi động và kiểm tra từng entry point:

    ```bash
    scripts/test-compose.sh      # chờ service và kiểm tra từng entry point
    ```

    Script chờ service tối đa 300 giây (đặt `WAIT_SECONDS` để thay đổi giới
    hạn). Script in dòng `PASS` hoặc `FAIL` cho từng bước kiểm tra, gồm
    `PASS  procurement Ready` cho mỗi ứng dụng mẫu đã cài, và kết thúc bằng
    `[test-compose] PASS` khi mọi bước đều đạt.

PostgreSQL chỉ áp dụng mật khẩu cơ sở dữ liệu trong `.env` và tạo cơ sở dữ liệu
Kestra khi khởi tạo data volume mới. Nếu sau đó bạn đổi mật khẩu cơ sở dữ liệu
trong `.env`, hãy tạo lại volume bằng `docker compose down -v` (thao tác này
xóa toàn bộ dữ liệu).

## Cổng khác {#other-ports}

Mỗi cổng được publish có một biến tương ứng trong `.env`. Đổi giá trị sau bước
2 và trước lần khởi động đầu tiên (bước 4):

| Biến | Cổng mặc định | Service |
| --- | --- | --- |
| `WORKSPACE_UI_PORT` | `5173` | Workspace UI |
| `POSTGRES_PORT` | `5432` | PostgreSQL |
| `HASURA_PORT` | `8080` | Hasura GraphQL API |
| `KESTRA_PORT` | `8082` | Kestra |
| `KEYCLOAK_PORT` | `8085` | Keycloak |
| `CAP_PROCESS_PORT` | `8091` | cap-process |
| `APISIX_GATEWAY_PORT` | `9080` | API gateway (APISIX) |

Hai biến trong số đó cũng làm thay đổi các địa chỉ chứa cổng, trừ khi `.env`
tự đặt các địa chỉ đó:

| Biến | Địa chỉ thay đổi theo |
| --- | --- |
| `KEYCLOAK_PORT` | `OIDC_ISSUER_URL` (`http://localhost:<port>/realms/dxos`), `KEYCLOAK_HOSTNAME` và `DXOS_OIDC_ORIGIN` (`http://localhost:<port>`) |
| `WORKSPACE_UI_PORT` | `DXOS_APP_URL` (`http://localhost:<port>`): địa chỉ chuyển hướng đăng nhập mà realm chấp nhận và origin trình duyệt duy nhất mà gateway cho phép |

- Keycloak chỉ đọc `DXOS_APP_URL` khi nhập realm vào volume `keycloak-data`
  mới. Sau khi đổi `WORKSPACE_UI_PORT` trên stack đang chạy, hãy chạy
  `docker compose down -v` (lệnh này xóa dữ liệu) hoặc thêm địa chỉ mới vào
  client `dxos-portal` trong trang quản trị Keycloak (bảng
  [Service đang chạy](#what-is-running) liệt kê biến đăng nhập của nó).
- Mở Workspace UI tại `http://localhost:<WORKSPACE_UI_PORT>`. Dùng `localhost`,
  không dùng `127.0.0.1`: realm chỉ chấp nhận `127.0.0.1` ở cổng mặc định
  `5173` và cổng `15173` của stack kiểm thử tích hợp.
- Biến được export trong shell sẽ ghi đè giá trị trong `.env`.

??? note "File `.env` từ bản phát hành cũ"
    `.env` được tạo từ `.env.example` cũ đặt `OIDC_ISSUER_URL` và
    `KEYCLOAK_HOSTNAME` ở cổng `8085`. Hãy xóa hai dòng này hoặc đổi chúng
    cùng với `KEYCLOAK_PORT`.

Để phục vụ nền tảng trên các hostname khác, xem
[Cài bằng Compose](../tasks/operate/install-compose.md#out-of-tree-archive-installation).

## Service đang chạy {#what-is-running}

| Service | Địa chỉ cục bộ | Đăng nhập |
| --- | --- | --- |
| Workspace UI (App Shell) | <http://localhost:5173> | Tài khoản demo; chưa có tài khoản nào cho đến khi chạy `scripts/seed-demo.py seed` trong [Bắt đầu nhanh](quickstart.md#seed-the-demo-organization) |
| API gateway (APISIX) | <http://localhost:9080> | Token từ Keycloak |
| Hasura GraphQL API (console đã tắt) | <http://localhost:8080> | Token từ Keycloak |
| Keycloak admin | <http://localhost:8085/admin> | `KEYCLOAK_ADMIN` và `KEYCLOAK_ADMIN_PASSWORD` trong `.env` |
| Kestra | <http://localhost:8082> | `KESTRA_USER` và `KESTRA_PASSWORD` trong `.env` |
| cap-process (truy cập trực tiếp; client đi qua gateway) | <http://localhost:8091> | Token từ Keycloak |
| PostgreSQL | `localhost:5432` | `POSTGRES_USER` và `POSTGRES_PASSWORD` trong `.env` |

`scripts/init-env.sh` đã tạo các mật khẩu. Để xem thông tin đăng nhập Keycloak
admin, chạy:

```bash
grep -E '^KEYCLOAK_ADMIN(_PASSWORD)?=' .env
```

Đây là các cổng mặc định. Nếu bạn đặt giá trị `*_PORT` khác trong `.env`, hãy
dùng các giá trị đó (xem [Cổng khác](#other-ports)).

Các dịch vụ tri thức (cap-ai, Personal Library và Trợ lý) không thuộc stack này.
`make ai-up` khởi động chúng trong một dự án Compose riêng là `opendx-os-ai`.
Dự án đó có volume mới riêng và sử dụng cùng các cổng trên máy. Dự án khởi
động với Keycloak rỗng, vì vậy để chuyển sang dùng nó:

1. Dừng stack này bằng `docker compose down`. Các volume của stack được giữ lại.
2. Thêm hai dòng sau vào `.env` để các lệnh `docker compose`, gồm cả lệnh trên
   trang này và trong `scripts/seed-demo.py`, kết nối đến dự án mới:

    ```text
    COMPOSE_PROJECT_NAME=opendx-os-ai
    COMPOSE_FILE=compose.yaml:compose.rag.yaml
    ```

    Nếu không thêm hai dòng này, hãy truyền
    `-p opendx-os-ai -f compose.yaml -f compose.rag.yaml` vào từng lệnh
    `docker compose`.

3. Chạy `make ai-up`. Lệnh kết thúc bằng
   `[ai-up] Personal Library is available.`
4. Tạo lại tổ chức demo bằng `scripts/seed-demo.py seed`.

Chưa có model AI nào được kết nối: tìm kiếm và Trợ lý chỉ hoạt động sau khi
điều hành viên nền tảng kết nối model, như mô tả trong
[Model AI](../tasks/administer/ai-models.md). Phần
[Cài đặt bằng Compose](../tasks/administer/ai-models.md#compose-installation)
của trang đó trình bày credential và service bổ sung.

Service `operator` đối soát `apps/` mỗi 30 giây
(`OPERATOR_RECONCILE_INTERVAL`): so sánh các gói với những gì đã cài và sửa
mọi khác biệt. Service cài gói mới hoặc đã đổi, triển khai workflow lên Kestra
và khôi phục metadata Hasura bị chỉnh sửa thủ công. Để theo dõi log, chạy:

```bash
docker compose logs -f operator
```

Khi Operator dừng, các ứng dụng đã cài vẫn tiếp tục phục vụ; runtime service
không gọi Operator trong từng request.

## Kiểm tra cài đặt {#check-the-installation}

1. Kiểm tra các entry point và liệt kê service:

    ```bash
    scripts/test-compose.sh
    docker compose ps
    ```

    `scripts/test-compose.sh` kết thúc bằng `[test-compose] PASS`. Trong kết
    quả `docker compose ps`, cột `STATUS` của mọi service hiển thị `Up`; các
    service có health check sẽ có thêm `(healthy)`.

2. Kiểm tra Operator đã cài các ứng dụng mẫu:

    ```bash
    docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
      -c "SELECT app_id, status FROM core.apps ORDER BY app_id"'
    ```

    Mỗi gói trong `apps/` có trạng thái `Ready`. Gói cần capability không được
    bật trong `ENABLED_CAPABILITIES` sẽ không được cài và `test-compose.sh`
    báo `not installed`.

3. Nếu service không healthy, hãy kiểm tra log trước khi đổi cấu hình:

    ```bash
    docker compose logs --tail=100 <service>
    ```

[Hướng dẫn khắc phục sự cố](../tasks/operate/troubleshooting.md) liệt kê các
lỗi thường khiến lần cài đặt đầu tiên thất bại.

## Điều hành viên nền tảng đầu tiên {#first-platform-operator}

Dữ liệu demo trong [Bắt đầu nhanh](quickstart.md) cấp vai trò `role_operator`
cho `quan.tri`. Nếu không dùng dữ liệu demo, trước khi tạo điều hành viên nền
tảng đầu tiên sẽ không ai có thể cấp vai trò:

1. Đặt `BOOTSTRAP_OPERATOR_EMAIL` trong `.env` thành email của quản trị viên.
   Nếu stack đang chạy, áp dụng thay đổi bằng `docker compose up -d`.
2. Trong trang quản trị Keycloak, tạo người dùng có email đó trong realm `dxos`,
   bật **Email verified** và đặt mật khẩu. Email chưa xác minh sẽ không được
   chấp nhận.
3. Đăng nhập Workspace UI bằng tài khoản đó một lần.

Tài khoản nhận `role_operator` trong lần đăng nhập đó, nhưng chỉ khi chưa có ai
đang giữ vai trò này. Trang [Người dùng và vai trò](../tasks/administer/users-and-roles.md)
mô tả công việc tiếp theo của điều hành viên nền tảng.

## Dừng hoặc đặt lại {#stop-or-reset}

```bash
docker compose down       # dừng, giữ cơ sở dữ liệu và object store
docker compose down -v    # dừng và xóa volume
```

!!! danger "`down -v` sẽ xóa toàn bộ dữ liệu"
    Chỉ chạy lệnh này khi bạn định bắt đầu lại với cài đặt trống, ví dụ sau khi
    đổi mật khẩu cơ sở dữ liệu.

Tiếp theo: [chạy Bắt đầu nhanh](quickstart.md).
