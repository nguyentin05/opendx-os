---
title: Sao lưu và khôi phục
description: Sao lưu và khôi phục đồng bộ metadata cơ sở dữ liệu, object storage và trạng thái kiểm toán.
diataxis: how-to
audience: [operator]
status: active
owner: platform
last_reviewed: 2026-11-29
---

# Sao lưu và khôi phục

Một bản cài đặt lưu trữ trạng thái trong bốn kho dữ liệu và cần được sao lưu, khôi phục đồng bộ:

| Kho dữ liệu | Vị trí trong Compose | Tệp sao lưu |
| --- | --- | --- |
| Cơ sở dữ liệu nền tảng (`POSTGRES_DB`) | Volume `pg-data` | `database.sql` |
| Cơ sở dữ liệu Kestra (`dxos_kestra`) | Volume `pg-data` | `kestra.sql` |
| Bucket tệp đính kèm (`S3_BUCKET`) | Volume `seaweedfs-data` | `objects/` |
| Tài khoản Keycloak và thiết lập realm | Volume `keycloak-data` (lưu trữ dạng tệp) | `keycloak/` |

`core.files` lưu trữ các mã SHA-256 và object key bất biến, vì vậy nếu chỉ khôi phục riêng cơ sở dữ liệu hoặc bucket thì việc xác minh tệp sẽ bị lỗi. `core.users` tham chiếu đến ID tài khoản Keycloak, do đó nếu khôi phục mà không có kho dữ liệu Keycloak, người dùng sẽ không thể đăng nhập.

`scripts/backup.sh` và `scripts/restore.sh` hoạt động với các thư mục và URL cơ sở dữ liệu:

- `DATABASE_URL` (bắt buộc): cơ sở dữ liệu nền tảng, sử dụng tài khoản quản trị (`POSTGRES_USER`).
- `OBJECTS_DIR` (bắt buộc): thư mục chứa từng object của bucket tệp đính kèm tại đường dẫn `object_key` tương ứng (`<app_id>/<file id>`). Thư mục dữ liệu riêng của SeaweedFS lưu trữ các volume, không lưu trữ tệp theo key, vì vậy trước khi sao lưu, hãy sử dụng S3 client để sao chép bucket vào một thư mục theo cấu trúc này; sau khi khôi phục, hãy sao chép dữ liệu trở lại bucket. Stack Compose không công bố cổng S3 của SeaweedFS; hãy chạy client bên trong mạng Compose.
- `KESTRA_DATABASE_URL`: cơ sở dữ liệu `dxos_kestra` trên cùng máy chủ, sử dụng tài khoản quản trị. Nếu không có biến này, `backup.sh` sẽ đưa ra cảnh báo và bỏ qua Kestra.
- `KEYCLOAK_DATA_DIR`: bản sao kho lưu trữ dạng tệp của Keycloak (`/opt/keycloak/data/h2` trong container `keycloak`). Nếu không có biến này, `backup.sh` sẽ đưa ra cảnh báo và bỏ qua Keycloak.

`restore.sh` từ chối bản sao lưu có chứa `kestra.sql` hoặc `keycloak/` nếu biến tương ứng chưa được thiết lập; đồng thời, script sẽ xóa sạch `OBJECTS_DIR` và `KEYCLOAK_DATA_DIR` trước khi sao chép dữ liệu từ bản sao lưu vào.

Bản sao lưu chứa dữ liệu cá nhân, địa chỉ email tài khoản và password hash. `backup.sh` tạo thư mục sao lưu với quyền `0700` và các tệp bên trong với quyền `0600`; hãy lưu trữ bản sao lưu ở nơi chỉ operator có quyền đọc. Các thư mục staging (`OBJECTS_DIR`, `KEYCLOAK_DATA_DIR`) cũng chứa cùng loại dữ liệu: hãy tạo chúng bằng `umask 077` để có quyền `0700` (`docker compose cp` giữ nguyên quyền của các tệp trong container).

## Phiên bản client

Các script yêu cầu PostgreSQL 17 client (`psql`, `pg_dump`): máy chủ sử dụng PostgreSQL 17 và `pg_dump` từ chối kết nối đến máy chủ có phiên bản mới hơn. Ubuntu 24.04 đi kèm phiên bản 16; hãy cài đặt `postgresql-client-17` từ [kho apt của PostgreSQL](https://www.postgresql.org/download/linux/ubuntu/).

Nếu máy chủ không có client phiên bản 17, hãy chạy các script bằng client trong container `postgres:17`, đồng thời mount các thư mục mà chúng sử dụng vào đúng các đường dẫn tương ứng:

```bash
docker run --rm --network host --user "$(id -u):$(id -g)" \
  -v "$PWD/scripts:/scripts:ro" -v /var/lib/opendx-os:/var/lib/opendx-os \
  -v /var/backups/opendx-os:/var/backups/opendx-os \
  -e DATABASE_URL -e KESTRA_DATABASE_URL -e OBJECTS_DIR -e KEYCLOAK_DATA_DIR \
  postgres:17 /scripts/backup.sh /var/backups/opendx-os/snapshot-01
```

Để chạy một lệnh đơn lẻ, service `postgres` có cùng client:

`docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"'`.

## Sao lưu khi các dịch vụ đã tạm dừng

1. Dừng các dịch vụ có thao tác ghi để bảo đảm dữ liệu trong các kho nhất quán với nhau. Keycloak phải được dừng để có thể sao chép kho lưu trữ dạng tệp một cách nhất quán:

   ```bash
   docker compose stop cap-process cap-hr cap-ai cap-ai-worker knowledge-dispatcher kestra keycloak
   ```

   (`cap-ai`, `cap-ai-worker` và `knowledge-dispatcher` chỉ chạy khi sử dụng `compose.rag.yaml`.)

2. Sao chép bucket vào `OBJECTS_DIR` và kho dữ liệu Keycloak vào `KEYCLOAK_DATA_DIR`, sau đó chạy script sao lưu:

   ```bash
   umask 077
   mkdir -p /var/lib/opendx-os/keycloak
   docker compose cp keycloak:/opt/keycloak/data/h2/. /var/lib/opendx-os/keycloak
   DATABASE_URL='postgres://<POSTGRES_USER>:<POSTGRES_PASSWORD>@localhost:5432/<POSTGRES_DB>?sslmode=disable' \
   KESTRA_DATABASE_URL='postgres://<POSTGRES_USER>:<POSTGRES_PASSWORD>@localhost:5432/dxos_kestra?sslmode=disable' \
   OBJECTS_DIR=/var/lib/opendx-os/objects \
   KEYCLOAK_DATA_DIR=/var/lib/opendx-os/keycloak \
   ./scripts/backup.sh /var/backups/opendx-os/snapshot-01
   ```

   Các bản dump cơ sở dữ liệu giữ nguyên chủ sở hữu object và quyền truy cập được cấp, vì vậy các runtime role (`dxos_hasura`, `dxos_authz`, `dxos_process`, `dxos_hr`, các role AI và `dxos_kestra`) vẫn giữ được quyền truy cập sau khi khôi phục. Bản thân các role và mật khẩu của chúng được lấy từ bản cài đặt đích.

3. Khởi động lại các dịch vụ:

   ```bash
   docker compose start keycloak kestra cap-hr cap-process cap-ai cap-ai-worker knowledge-dispatcher
   ```

Ghi lại revision của ứng dụng và các capability đang bật ở bên ngoài tập bản sao lưu. Các chuỗi kiểm toán hiện chưa được neo bên ngoài PostgreSQL, vì vậy chỉ riêng một snapshot không thể chứng minh rằng lịch sử kiểm toán của nó chưa bị viết lại. Dữ liệu lưu trữ nội bộ của Kestra (`kestra-data`: các tệp đầu ra của tác vụ) không nằm trong bản sao lưu; các flow và lịch sử thực thi được lưu trong `dxos_kestra`.

## Khôi phục đã xác minh

Khôi phục vào một bản cài đặt được khởi chạy từ cùng bản phát hành và tệp `.env`, sử dụng cùng các tệp Compose: các script khởi tạo PostgreSQL sẽ tạo những runtime role và mật khẩu mà các bản dump tham chiếu đến.

1. Chỉ khởi chạy PostgreSQL. Trên các volume trống, thao tác này sẽ chạy các script khởi tạo:

   ```bash
   docker compose stop        # dừng bản cài đặt đang chạy
   docker compose up -d postgres
   ```

   Khi sử dụng `compose.rag.yaml`, hãy tạo thêm các AI role sở hữu `cap_ai`:

   `docker compose -f compose.yaml -f compose.rag.yaml run --rm ai-migrate`.

   Nếu không có các role này, quá trình phát lại sẽ dừng tại lỗi `role "dxos_ai_owner" does not exist` và giữ nguyên cơ sở dữ liệu.

2. Chạy script khôi phục với các biến giống như khi sao lưu:

   ```bash
   DATABASE_URL='postgres://<POSTGRES_USER>:<POSTGRES_PASSWORD>@localhost:5432/<POSTGRES_DB>?sslmode=disable' \
   KESTRA_DATABASE_URL='postgres://<POSTGRES_USER>:<POSTGRES_PASSWORD>@localhost:5432/dxos_kestra?sslmode=disable' \
   OBJECTS_DIR=/var/lib/opendx-os/objects \
   KEYCLOAK_DATA_DIR=/var/lib/opendx-os/keycloak \
   ./scripts/restore.sh /var/backups/opendx-os/snapshot-01
   ```

   `restore.sh` chỉ trả về mã `0` khi tất cả các điều kiện sau đều đạt:

   - Các mã kiểm tra toàn vẹn của bản dump, `objects/` và `keycloak/` khớp nhau;
   - Mỗi bản dump được phát lại trong một transaction duy nhất (nếu phát lại thất bại, cơ sở dữ liệu sẽ giữ nguyên trạng thái trước đó);
   - Mọi bản ghi `core.files` đều có object bytes và mã SHA-256 tương ứng;
   - Mỗi runtime role có thể đọc dữ liệu mà service của nó cần trước tiên (ví dụ: `SET ROLE dxos_authz; SELECT ... FROM core.users`). Nếu thao tác bị từ chối, quá trình khôi phục sẽ dừng và hiển thị role cùng câu lệnh gây ra lỗi.

3. Sao chép các object trở lại bucket (khởi động `seaweedfs` để S3 client có thể hoạt động) và sao chép kho dữ liệu Keycloak trở lại volume của nó:

   ```bash
   docker compose up -d seaweedfs
   docker compose up --no-start keycloak
   docker compose cp /var/lib/opendx-os/keycloak/. keycloak:/opt/keycloak/data/h2
   docker compose run --rm --no-deps --user root --entrypoint chown keycloak -R keycloak /opt/keycloak/data/h2
   ```

   Keycloak chỉ nhập `realm-export.json` khi realm chưa tồn tại, vì vậy realm và các tài khoản đã khôi phục sẽ được giữ nguyên.

4. Khởi động stack bằng cùng các tệp Compose và theo dõi operator cho đến khi operator báo các ứng dụng đã sẵn sàng:

   ```bash
   docker compose up -d
   docker compose logs -f operator
   ```

   Khi sử dụng `compose.rag.yaml`, `ai-migrate` sẽ chạy lại lúc khởi động; trên schema đã được khôi phục, nó không thay đổi dữ liệu mà chỉ áp dụng lại các quyền AI.

5. Kiểm tra đăng nhập, thao tác đọc GraphQL, một lệnh và thao tác tải tệp xuống; sau đó ghi lại kết quả theo hướng dẫn [Xác minh](../contribute/verification.vi.md), bao gồm revision, môi trường và mọi bước kiểm tra không thể thực hiện.

## Trạng thái thao tác mô hình

Đối với chức năng truy xuất ngữ nghĩa tùy chọn, các thiết lập xử lý mô hình và trạng thái thao tác được lưu trữ bền vững, hãy làm theo hướng dẫn [truy xuất và câu trả lời từ mô hình](../guides/knowledge/models.vi.md). Giữ các tính năng mô hình ở trạng thái tắt cho đến khi các điều kiện xác nhận thành phần tiền nhiệm và mô hình đều đạt. Không có cơ chế giữ chỗ hoặc quyết toán nào cần đối soát và cũng không có tài khoản tiền tệ nào cần giải phóng.

Một bản ghi thao tác ở trạng thái `MAY_HAVE_SENT` hoặc `UNCERTAIN` cho biết lệnh gọi có thể đã đến được provider: tuyệt đối không gửi lại và không xem việc hết thời gian chờ là quyền được retry. Nếu cơ sở dữ liệu đã áp dụng các checksum migration mô hình trước đó, khôi phục không phải là một đường dẫn nâng cấp hợp lệ; hãy xây dựng lại một cơ sở dữ liệu có tên riêng như mô tả trong [hướng dẫn cài đặt](installation.vi.md#xây-dựng-lại-bản-cài-đặt-model-hiện-có).

## Chuyển đổi thiết lập xử lý trên toàn hệ thống

Alembic revision `0009` thay thế `cap_ai.processing_policies` bằng bảng singleton `cap_ai.processing_settings`. Quá trình nâng cấp xóa các bản ghi policy cũ và khởi tạo cả hai tùy chọn xử lý tri thức hosted ở trạng thái tắt; quá trình này không chuyển đổi một quyền cho phép cũ thành quyền cho phép trên toàn hệ thống. Để thực hiện chuyển đổi:

1. Sao lưu cơ sở dữ liệu và `cap_ai.model_audit`; thay đổi này xóa các bản ghi policy cũ và không thể hoàn tác bằng thao tác Alembic downgrade tự động.
2. Kiểm tra các quy tắc DENY cũ. Nếu cần tiếp tục chặn prompt hosted, hãy tắt hoặc bỏ bind tất cả các slot mô hình hosted trước khi chuyển đổi, vì prompt QUERY không cần phê duyệt riêng sau khi một mô hình hosted được bind.
3. Dừng đồng thời API AI, worker và dispatcher cũ; không có cơ chế tương thích khi triển khai cuốn chiếu hoặc lớp trung gian cho policy.
4. Áp dụng migration bằng cơ chế triển khai hiện tại (`ai-migrate` chạy `alembic upgrade head`).
5. Triển khai đồng thời API, worker, dispatcher và Workspace UI tương thích, sau đó xác minh cả hai tùy chọn đều được đọc ở trạng thái tắt.
6. Chỉ bật những lớp dữ liệu tri thức hosted thực sự cần thiết sau khi đã xem xét.

Việc rollback sau khi bảng bị xóa đòi hỏi phải có quy trình sao lưu và khôi phục đã được kiểm thử cùng với bản triển khai mã cũ tương ứng, chứ không thể thực hiện bằng thao tác schema downgrade tự động. Chỉ có tài liệu lập kế hoạch không đồng nghĩa với việc được phép thực hiện migration trên môi trường production.