---
title: Sao lưu và khôi phục
description: Sao lưu và khôi phục metadata cơ sở dữ liệu, object storage và trạng thái audit cùng nhau.
diataxis: how-to
status: active
last_reviewed: 2026-12-01
source_reviewed: 2026-12-01
---

# Sao lưu và khôi phục

Mục tiêu: tạo một bản sao lưu nhất quán của một bản cài đặt và khôi phục nó
với kết quả đã được xác minh.

Một bản cài đặt lưu trạng thái trong bốn store. Hãy sao lưu và khôi phục chúng
cùng nhau:

| Store | Vị trí Compose | File sao lưu |
| --- | --- | --- |
| Platform database (`POSTGRES_DB`) | volume `pg-data` | `database.sql` |
| Kestra database (`dxos_kestra`) | volume `pg-data` | `kestra.sql` |
| Attachment bucket (`S3_BUCKET`) | volume `seaweedfs-data` | `objects/` |
| Tài khoản và realm setting của Keycloak | volume `keycloak-data` (file store) | `keycloak/` |

`core.files` lưu immutable SHA-256 digest và object key, nên việc khôi phục
chỉ cơ sở dữ liệu hoặc chỉ bucket sẽ làm lỗi kiểm tra tính toàn vẹn của file.
`core.users` tham chiếu đến Keycloak account ID, nên nếu khôi phục mà không có
Keycloak store thì người dùng không thể đăng nhập.

`scripts/backup.sh` và `scripts/restore.sh` làm việc trên các thư mục và
database URL mà bạn truyền trong các biến sau:

- `DATABASE_URL` (bắt buộc): platform database, với tư cách administrator
  (`POSTGRES_USER`).
- `OBJECTS_DIR` (bắt buộc): thư mục chứa từng object của attachment bucket tại
  đường dẫn `object_key` (`<app_id>/<file id>`). Thư mục data riêng của
  SeaweedFS lưu volume chứ không lưu file theo key, nên hãy sao chép bucket
  vào thư mục này bằng S3 client trước khi sao lưu, và sao lưu ngược lại vào
  bucket sau khi khôi phục. Xem
  [Sao chép attachment bucket](#copy-the-attachment-bucket).
- `KESTRA_DATABASE_URL`: database `dxos_kestra` trên cùng server, với tư cách
  administrator. Nếu không có, `backup.sh` cảnh báo và bỏ qua Kestra.
- `KEYCLOAK_DATA_DIR`: bản sao của file store của Keycloak. Nếu không có,
  `backup.sh` cảnh báo và bỏ qua Keycloak. Xem
  [Sao chép Keycloak store](#copy-the-keycloak-store).

`restore.sh` từ chối bản sao lưu chứa `kestra.sql` hoặc `keycloak/` khi biến
tương ứng không được đặt, và làm rỗng `OBJECTS_DIR` cùng `KEYCLOAK_DATA_DIR`
trước khi sao chép bản sao lưu vào.

Bản sao lưu chứa dữ liệu cá nhân, địa chỉ email tài khoản và password hash.
`backup.sh` tạo thư mục sao lưu với mode `0700` và các file của nó với mode
`0600`. Hãy lưu nó trên storage mà chỉ operator mới đọc được. Các thư mục
staging (`OBJECTS_DIR`, `KEYCLOAK_DATA_DIR`) chứa cùng loại dữ liệu. Chỉ root
mới ghi được `/var/lib` và `/var/backups`, nên hãy tạo một lần các thư mục mà
các ví dụ trên trang này sử dụng, với mode `0700`, dành cho người dùng của bạn:

```bash
sudo install -d -m 0700 -o "$USER" /var/lib/opendx-os/objects /var/lib/opendx-os/keycloak /var/backups/opendx-os
```

## Dự án và các file Compose {#compose-project-and-files}

Chạy mọi lệnh trên trang này bằng Compose project và các file mà stack đã được
khởi động bằng. Các lệnh được viết cho `docker compose` thường:

- Không có AI, stack có project `opendx-os` từ `compose.yaml`, và
  `docker compose` thường có thể truy cập nó.
- Với AI, `make ai-up` khởi động project `opendx-os-ai` từ `compose.yaml` và
  `compose.rag.yaml`. Thêm các dòng sau vào `.env` để `docker compose` thường
  truy cập được project đó, hoặc thêm
  `-p opendx-os-ai -f compose.yaml -f compose.rag.yaml` vào mỗi lệnh:

    ```bash
    COMPOSE_PROJECT_NAME=opendx-os-ai
    COMPOSE_FILE=compose.yaml:compose.rag.yaml
    ```

## Phiên bản máy khách {#client-version}

Các script cần PostgreSQL 17 client (`psql`, `pg_dump`): server là PostgreSQL
17, và `pg_dump` từ chối server mới hơn. Ubuntu 24.04 đi kèm phiên bản 16;
hãy cài `postgresql-client-17` từ
[PostgreSQL apt repository](https://www.postgresql.org/download/linux/ubuntu/).
Cả hai script kiểm tra phiên bản client và dừng lại kèm thông báo khi phiên bản
quá cũ.

Nếu host không có PostgreSQL 17 client, hãy chạy script bằng client trong container
`postgres:17` và mount các thư mục mà script sử dụng tại cùng đường dẫn:

```bash
docker run --rm --network host --user "$(id -u):$(id -g)" \
  -v "$PWD/scripts:/scripts:ro" -v /var/lib/opendx-os:/var/lib/opendx-os \
  -v /var/backups/opendx-os:/var/backups/opendx-os \
  -e DATABASE_URL -e KESTRA_DATABASE_URL -e OBJECTS_DIR -e KEYCLOAK_DATA_DIR \
  postgres:17 /scripts/backup.sh /var/backups/opendx-os/snapshot-01
```

Với một lệnh duy nhất, service `postgres` có cùng client:
`docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"'`.

## Sao chép bucket và Keycloak store {#copy-the-bucket-and-the-keycloak-store}

Dự án không cung cấp lệnh cho hai thao tác sao chép này, và chưa có thao tác
nào được kiểm thử. Các dữ kiện cần thiết cho một lệnh được nêu dưới đây.

### Sao chép attachment bucket {#copy-the-attachment-bucket}

Sao chép mọi object trong bucket vào `OBJECTS_DIR`, tại key của object dưới
dạng đường dẫn tương đối, và sao chép chúng trở lại sau khi khôi phục. Dùng
S3 client chạy trên Compose network, vì stack không public cổng S3 của
SeaweedFS:

| Setting | Giá trị |
| --- | --- |
| Network | Default network của project, `<project>_default`: `opendx-os_default`, hoặc `opendx-os-ai_default` với AI |
| Endpoint | `http://seaweedfs:8333` (`S3_ENDPOINT`) |
| Bucket | `S3_BUCKET` trong `.env`, mặc định `dxos-attachments` |
| Region | `S3_REGION`, mặc định `us-east-1` |
| Credentials | `S3_ACCESS_KEY_ID` và `S3_SECRET_ACCESS_KEY` trong `.env` |

`seaweedfs` phải đang chạy trong lúc sao chép, và bucket không được ghi trong
suốt thao tác này; bản [sao lưu khi không hoạt động](#quiesced-backup) bảo đảm
điều đó.

### Sao chép Keycloak store {#copy-the-keycloak-store}

Compose Keycloak lưu tài khoản trong embedded H2 database trong volume
`keycloak-data`, mount tại `/opt/keycloak/data` trong container `keycloak`.
Mặc định của Keycloak đặt các file database trong `h2/` tại đó; repository này
không đặt đường dẫn đó, nên hãy kiểm tra trên bản cài của bạn. Chỉ sao chép các
file khi Keycloak đã dừng:

- Với bản sao lưu, sao chép chúng vào `KEYCLOAK_DATA_DIR`.
- Với khôi phục, trước tiên xóa các file database khỏi volume để không còn file
  nào của store đã thay thế. Rồi sao chép nội dung `KEYCLOAK_DATA_DIR` vào và
  cấp cho container owner `keycloak`.

## Sao lưu khi không hoạt động {#quiesced-backup}

1. Dừng các service ghi dữ liệu để các store thống nhất với nhau. Keycloak phải
   dừng để sao chép nhất quán file store của nó.

    Không có AI:

    ```bash
    docker compose stop cap-process cap-hr kestra keycloak
    ```

    Với AI:

    ```bash
    docker compose stop cap-process cap-hr cap-ai cap-ai-worker kestra keycloak
    ```

2. Sao chép bucket vào `OBJECTS_DIR`
   ([Sao chép attachment bucket](#copy-the-attachment-bucket)) và Keycloak
   store vào `KEYCLOAK_DATA_DIR`
   ([Sao chép Keycloak store](#copy-the-keycloak-store)). Rồi chạy script sao
   lưu:

    ```bash
    DATABASE_URL='postgres://<POSTGRES_USER>:<POSTGRES_PASSWORD>@localhost:5432/<POSTGRES_DB>?sslmode=disable' \
    KESTRA_DATABASE_URL='postgres://<POSTGRES_USER>:<POSTGRES_PASSWORD>@localhost:5432/dxos_kestra?sslmode=disable' \
    OBJECTS_DIR=/var/lib/opendx-os/objects \
    KEYCLOAK_DATA_DIR=/var/lib/opendx-os/keycloak \
    ./scripts/backup.sh /var/backups/opendx-os/snapshot-01
    ```

    Kết quả mong đợi: dòng cuối là
    `[backup] Coordinated database and object
    store backup saved to /var/backups/opendx-os/snapshot-01`, và trước đó
    không có dòng `WARNING`.

    Các database dump giữ object owner và grant, nên runtime role
    (`dxos_hasura`, `dxos_authz`, `dxos_process`, `dxos_hr`, các AI role và
    `dxos_kestra`) giữ được quyền truy cập sau khôi phục. Chính các role và
    password của chúng đến từ bản cài đích.

3. Khởi động lại các service.

    Không có AI:

    ```bash
    docker compose start keycloak kestra cap-hr cap-process
    ```

    Với AI:

    ```bash
    docker compose start keycloak kestra cap-hr cap-process cap-ai cap-ai-worker
    ```

Các service ghi dữ liệu vẫn dừng từ bước 1 đến bước 3, nên hãy lên lịch sao
lưu trong cửa sổ bảo trì.

Ghi application revision và các capability đã bật ra bên ngoài bộ sao lưu.
Chuỗi audit chưa được neo bên ngoài PostgreSQL, nên một snapshot không chứng
minh được lịch sử audit của snapshot đó chưa bị ghi lại. Internal storage của
Kestra (`kestra-data`: file output của task) không nằm trong bản sao lưu; flow
và lịch sử thực thi nằm trong `dxos_kestra`.

## Lịch sao lưu và mất dữ liệu {#schedule-and-data-loss}

Bản sao lưu là snapshot của một thời điểm. Khôi phục bản sao lưu làm mất mọi
thay đổi được thực hiện sau khi nó được tạo: record, upload, workflow run và
thay đổi tài khoản. Không có WAL archiving hoặc point-in-time recovery. Hãy
chọn khoảng sao lưu dựa trên mức mất dữ liệu mà bản cài đặt có thể chấp nhận,
ví dụ sao lưu hằng ngày trong cửa sổ bảo trì. Giữ nhiều thế hệ trên storage
bên ngoài host, và thường xuyên diễn tập
[khôi phục đã xác minh](#verified-restore), ví dụ hàng tháng, vào một bản cài
riêng.

## Khôi phục đã xác minh {#verified-restore}

Khôi phục vào một bản cài được khởi động từ cùng release và `.env`, với cùng
Compose project và file: các PostgreSQL init script tạo runtime role và
password mà dump tham chiếu đến. Với release mới hơn, xem
[Nâng cấp platform](install-compose.md#upgrade-the-platform).

Các dump bỏ và tạo lại mỗi object mà chúng chứa, nhưng giữ lại các object được
tạo sau bản sao lưu. Để có kết quả sạch, hãy khôi phục vào các volume rỗng.
Trên cùng host, `docker compose down -v` làm rỗng chúng bằng cách xóa mọi
volume của project, nên chỉ chạy lệnh này khi đã có bản sao lưu đã xác minh.

1. Chỉ khởi động PostgreSQL. Trên volume rỗng, lệnh này chạy init script:

    ```bash
    docker compose stop        # một bản cài đang chạy
    docker compose up -d postgres
    ```

    Với AI, cũng tạo các AI role sở hữu `cap_ai`:
    `docker compose run --rm ai-migrate`.
    Nếu thiếu chúng, replay dừng ở
    `role "dxos_ai_owner" does not exist` và để cơ sở dữ liệu không đổi.

2. Chạy script khôi phục với cùng biến như bản sao lưu:

    ```bash
    DATABASE_URL='postgres://<POSTGRES_USER>:<POSTGRES_PASSWORD>@localhost:5432/<POSTGRES_DB>?sslmode=disable' \
    KESTRA_DATABASE_URL='postgres://<POSTGRES_USER>:<POSTGRES_PASSWORD>@localhost:5432/dxos_kestra?sslmode=disable' \
    OBJECTS_DIR=/var/lib/opendx-os/objects \
    KEYCLOAK_DATA_DIR=/var/lib/opendx-os/keycloak \
    ./scripts/restore.sh /var/backups/opendx-os/snapshot-01
    ```

    Kết quả mong đợi:
    `[restore] Coordinated database and object store restore
    verified.` `restore.sh` chỉ trả về `0` khi tất cả điều sau đều đạt:

    - digest của dump, `objects/` và `keycloak/` khớp;
    - mỗi dump replay trong một transaction (replay thất bại sẽ để cơ sở dữ
      liệu nguyên trạng);
    - mọi record `core.files` có object byte và SHA-256 digest khớp;
    - mỗi runtime role có thể đọc thứ service của nó cần trước (ví dụ
      `SET ROLE dxos_authz; SELECT ... FROM core.users`). Nếu bị từ chối,
      restore dừng với tên role và câu lệnh.

3. Khởi động `seaweedfs` bằng `docker compose up -d seaweedfs`, rồi sao chép
   object từ `OBJECTS_DIR` trở lại bucket
   ([Sao chép attachment bucket](#copy-the-attachment-bucket)). Rồi, khi
   Keycloak dừng, thay thế store của nó bằng `KEYCLOAK_DATA_DIR`
   ([Sao chép Keycloak store](#copy-the-keycloak-store)).

   Keycloak chỉ nhập `realm-export.json` khi realm còn thiếu, nên realm và tài
   khoản đã khôi phục được giữ nguyên.

4. Khởi động stack và theo dõi Operator cho đến khi mọi ứng dụng đều `Ready`:

    ```bash
    docker compose up -d
    docker compose logs -f operator
    ```

    Truy vấn `core.apps` trong
    [Cài bằng Compose](install-compose.md#out-of-tree-archive-installation)
    (bước 8) hiển thị trạng thái của từng ứng dụng.

    Với AI, `ai-migrate` chạy lại khi khởi động. Trên schema đã khôi phục,
    nó không thay đổi gì và áp dụng lại AI grant.

5. Chạy `scripts/test-compose.sh` (dòng cuối mong đợi: `[test-compose] PASS`).
   Rồi kiểm tra đăng nhập, GraphQL read, một command và tải xuống file, đồng
   thời ghi lại kết quả bằng [Xác minh](../../contribute/verification.md),
   gồm revision, environment và mọi kiểm tra không thể chạy.

## Trạng thái vận hành model {#model-operation-state}

[Truy xuất model và câu trả lời](../administer/ai-models.md) trình bày optional
semantic retrieval, model processing setting và durable operation state.
Không có reservation hoặc settlement cần đối soát và không có monetary account
cần giải phóng.
Một operation row trong `MAY_HAVE_SENT` hoặc `UNCERTAIN` ghi nhận rằng một call
có thể đã đến provider. Không bao giờ gửi lại và đừng coi một thời gian hết hạn
là quyền để thử lại. Nếu cơ sở dữ liệu đã áp dụng checksum của migration model
trước đó, khôi phục không phải là đường nâng cấp hợp lệ; hãy build lại một
database được đặt tên như mô tả trong
[cài đặt](install-compose.md#rebuilding-an-existing-model-installation).

## Chuyển đổi cài đặt xử lý toàn cục {#global-processing-settings-cutover}

Alembic revision `0009` thay `cap_ai.processing_policies` bằng singleton
`cap_ai.processing_settings`. Bản nâng cấp xóa legacy policy row và khởi động
cả hai hosted knowledge switch ở trạng thái disabled; nó không chuyển một
legacy allow thành global allow. Để chuyển đổi, làm theo các bước sau:

1. Sao lưu cơ sở dữ liệu và `cap_ai.model_audit`. Thay đổi này có tính hủy
   hoại đối với policy row cũ và không thể đảo ngược bằng Alembic downgrade
   tự động.
2. Rà soát legacy deny. Nếu hosted prompt phải vẫn bị chặn, hãy disable hoặc
   bỏ bind mọi hosted model slot trước khi chuyển đổi, vì QUERY prompt không
   cần approval riêng khi một hosted model đã được bind.
3. Dừng legacy AI API và worker cùng lúc. Không có rolling compatibility hoặc
   policy shim.
4. Áp dụng migration bằng cơ chế triển khai hiện tại (`ai-migrate` chạy
   `alembic upgrade head`).
5. Triển khai API, worker và Workspace UI tương thích cùng nhau, rồi xác minh
   cả hai switch đều đọc là disabled.
6. Chỉ bật có chủ ý các hosted knowledge class cần thiết sau khi rà soát.

Rollback sau khi table bị xóa yêu cầu quy trình sao lưu và khôi phục đã kiểm
thử cùng một deployment code cũ tương ứng, không phải Alembic schema downgrade
tự động. Chỉ tài liệu lập kế hoạch không cấp quyền thực hiện migration production.
