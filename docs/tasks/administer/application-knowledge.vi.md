---
title: Tri thức ứng dụng
description: Bật thư viện, tải tài liệu lên và chuyển đổi từ tri thức đóng gói.
diataxis: how-to
status: active
last_reviewed: 2026-12-02
source_reviewed: 2026-12-02
---

# Quản lý tri thức ứng dụng

Khai báo `cap-process` và `cap-ai` trong capabilities của ứng dụng, rồi thêm
chính sách ứng dụng vào manifest. Ứng dụng procurement dùng chính sách sau:

```yaml
spec:
  knowledge:
    version: 1
    application:
      allowedRoles:
        - role_procurement_requester
        - role_procurement_manager
        - role_procurement_finance
      manageRoles:
        - role_procurement_knowledge_manager
```

`allowedRoles` được phép đọc thư viện; `manageRoles` được phép tải lên, thay
đổi quyền truy cập và xóa tài liệu. Quyền quản lý không cấp quyền đọc. Mọi vai
trò trong cả hai danh sách phải được khai báo trong `spec.roles`. Dùng Operator
để xác thực và áp dụng manifest. Trong dữ liệu demo, `cuong.le` có vai trò quản
lý.

1. Chọn **Trung tâm tri thức** trong sidebar Workspace, sau đó chọn tab
   **Tri thức ứng dụng** và chọn ứng dụng. Workspace tự chọn vai trò của bạn và
   ưu tiên vai trò quản lý; để thao tác bằng vai trò khác, dùng
   **Đổi phạm vi truy cập**.
2. Trong **Tệp tài liệu**, chọn tệp PDF hoặc Markdown tối đa 20 MiB, chọn
   **Chế độ đọc** và các vai trò được phép đọc tài liệu, rồi gửi. File Service
   quét tệp trước khi cap-ai đăng ký tài liệu.
3. Chọn `RESTRICTED` để cấp quyền riêng cho từng người bằng **Cấp quyền cho
   từng người**, dành cho những người dùng có vai trò đủ điều kiện.

Sau khi đăng ký, thư viện hiển thị tiến độ lập chỉ mục. Để thay tài liệu, hãy
xóa tài liệu cũ rồi tải lên tài liệu mới. Xem chi tiết trong
[hợp đồng tri thức](../../reference/rag/knowledge-contract.md).

## Nâng cấp từ tri thức đóng gói {#upgrade-from-package-knowledge}

Thực hiện chuyển đổi trong khoảng thời gian bảo trì. Tính năng tải lên vẫn bị
tắt cho đến bước cuối cùng. Các lệnh bên dưới dành cho Docker Compose.
`PROJECT` là tên dự án Compose mà AI stack chạy dưới đó (`opendx-os-ai` sau
`make ai-up`, trừ khi có đặt `COMPOSE_PROJECT_NAME`), còn `DC` là bí danh cho
`docker compose -p "$PROJECT" -f compose.yaml -f compose.rag.yaml`.

1. Sao lưu bản cài đặt ([sao lưu và khôi phục](../operate/backup-restore.md)).
   Giữ volume `package-artifacts` cho đến khi stack mới được xác nhận đạt yêu cầu.
2. Dừng Operator cũ, dispatcher và các dịch vụ AI:

    ```sh
    $DC stop operator knowledge-dispatcher cap-ai cap-ai-worker
    ```

3. Lấy bản phát hành mới và xem trước việc dọn dẹp bằng
   `scripts/cleanup-package-knowledge.sql` **của bản phát hành mới**
   (bản cũ không có tệp này), trong khi database vẫn ở revision AI `0014`.
   Trỏ `psql` đến database cài đặt bằng `POSTGRES_USER` (đặt `PGHOST`,
   `PGPORT`, `PGUSER`, `PGPASSWORD` và `PGDATABASE` theo `.env`):

    ```sh
    psql -X -f <new-release>/scripts/cleanup-package-knowledge.sql
    ```

    Phần xem trước liệt kê tài liệu package, version, đường dẫn artifact và
    sự kiện outbox đang chờ, rồi rollback. Hãy xem lại kết quả rồi mới áp dụng:

    ```sh
    psql -X -v apply=true -f <new-release>/scripts/cleanup-package-knowledge.sql
    ```

    Lệnh áp dụng từ chối chạy khi còn job package hoặc publication lease đang
    hoạt động ("hãy để lease hết hạn"); chờ rồi chạy lại. Giữ lại kết quả đầu ra:
    trong đó liệt kê các đường dẫn artifact cần xóa sau.
4. Cài bản phát hành mới vào thư mục cài đặt bằng
   `scripts/install.sh <installation-dir>`. Trình cài đặt giữ lại `.env`.
5. Chuyển mọi manifest khai báo `knowledge.sources` sang
   `knowledge.application` (và tăng version) **trước khi** khởi động Operator
   mới. Operator mới từ chối `sources` và ghi lỗi reconcile ở mỗi chu kỳ.
6. Áp dụng các migration Core đến `0010`. Compose chỉ áp dụng migration Core
   khi tạo database mới, vì vậy bước này là bắt buộc:

    ```sh
    AI_MIGRATION_DATABASE_URL="postgres://$POSTGRES_USER:$POSTGRES_PASSWORD@127.0.0.1:$POSTGRES_PORT/$POSTGRES_DB" \
      scripts/migrate-core.sh --database-url-env AI_MIGRATION_DATABASE_URL --through 0010
    ```

7. Build image mới, chạy migration AI đến `0015`, rồi khởi động stack.
   Alembic từ chối tiếp tục nếu vẫn còn hàng package.

    ```sh
    $DC build
    $DC run --rm --no-deps ai-migrate
    make ai-up
    ```

8. Loại bỏ dispatcher:
    - xóa client `dxos-rag-dispatcher` trong trang quản trị Keycloak (realm
      `dxos`, **Clients**);
    - xóa container dispatcher đã dừng bằng `$DC up -d --remove-orphans`;
    - xóa `AI_DISPATCHER_DATABASE_PASSWORD` và các giá trị `RAG_DISPATCHER_*`
      khỏi `.env`;
    - sau khi stack mới được xác nhận đạt yêu cầu, xóa volume
      `<project>_package-artifacts` cùng các đường dẫn artifact được liệt kê
      trong kết quả dọn dẹp. `docker compose down -v` không còn xóa volume đó
      vì không dịch vụ nào khai báo nó.
9. Hoàn tất [các kiểm tra source trực tiếp](../../contribute/verification.md#stack-test-scripts),
   sau đó đặt `RAG_APP_KNOWLEDGE_UPLOAD_ENABLED=true` trong `.env` và tạo lại
   cap-process cùng cap-ai bằng `$DC up -d cap-process cap-ai`. Để đưa dữ liệu
   vào thư viện mới, hãy tải các tệp gốc cần dùng lên qua Workspace.

Các tệp Personal Library hiện có, ID, lịch sử và các chỉ mục dẫn xuất tương
thích được giữ lại. Bản cài đặt mới áp dụng cùng các migration mà không cần
bước dọn dẹp. Sau khi tiếp nhận tệp APP_KNOWLEDGE, bản cài đặt phải giữ các
reader và attachment guard tương thích: nếu quay lại phiên bản dịch vụ cũ,
hãy khôi phục đồng thời stack và dữ liệu đã sao lưu.

Trên Kubernetes, áp dụng CRD `DXApplication` mới, migrate manifest, áp dụng
các migration Core đến `0010` cho database của cluster, rồi rollout image mới.
Thứ tự này đã được xác minh trên một kind cluster nâng cấp từ controller
v0.4.0. Bản triển khai cơ sở không chạy cap-ai; ứng dụng khai báo
`knowledge.application` cần `cap-ai` được bật trong bản cài đặt, nếu không
Operator sẽ từ chối chính sách.
