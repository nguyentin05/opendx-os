---
title: Vận hành trên Kubernetes
description: Hướng dẫn vận hành hằng ngày bản triển khai Kubernetes, từ cập nhật, quản lý secrets đến dữ liệu demo, kiểm tra và sao lưu.
diataxis: how-to
audience: [operator]
status: active
owner: platform
last_reviewed: 2026-11-29
---

# Vận hành trên Kubernetes

Bản triển khai Kubernetes nằm trong thư mục
[`deploy/k8s`](https://github.com/nguyentin05/opendx-os/tree/main/deploy/k8s).
Tệp [README](https://github.com/nguyentin05/opendx-os/blob/main/deploy/README.md)
mô tả các yêu cầu đối với cluster, cách viết overlay, tệp secrets và quá trình triển khai lần đầu. Trang này trình bày các công việc tiếp theo: cập nhật, quản lý secrets, dữ liệu demo, kiểm tra và sao lưu. Các lệnh giả định namespace là `dxos` và tệp secrets là `~/dxos-k8s.env`, được truyền cho `deploy/k8s/apply.sh`.

## Các thành phần đang chạy

Tier 1 (PostgreSQL, Keycloak, dxos-authz, Hasura, APISIX, Kestra, SeaweedFS) luôn chạy. Khi sử dụng thành phần tùy chọn `components/keda`, cap-hr, cap-process và ClamAV chỉ chạy khi có công việc cần xử lý và sẽ khởi động khi công việc xuất hiện. Do đó, request đầu tiên sau một khoảng thời gian không có hoạt động sẽ mất thêm vài giây, còn lần quét virus đầu tiên có thể mất một hoặc hai phút. Nếu không sử dụng thành phần này, tất cả các service luôn chạy.

## Cập nhật

1. Cố định các image mới bằng digest trong overlay (`images:` cùng với `digest:`). Cấu hình cơ sở sử dụng các tag `:main`, vốn có thể thay đổi; một node cũng giữ lại image `:main` đã lưu trong bộ nhớ đệm qua các lần khởi động lại pod.

2. Chạy `deploy/k8s/apply.sh <overlay> ~/dxos-k8s.env`. Script sẽ tạo lại ba Secret (và `dxos-keda` khi `KEDA_DATABASE_PASSWORD` được thiết lập), chạy lại các Job thiết lập (`keycloak-directory`, `keda-setup`), sau đó áp dụng overlay ở phía máy chủ.

3. Nếu bản phát hành bổ sung một Core migration, hãy áp dụng migration đó vào cơ sở dữ liệu đang chạy:

   ```bash
   kubectl -n dxos port-forward svc/postgres 15432:5432 &
   export MIGRATE_URL="postgres://dxos_admin:<POSTGRES_PASSWORD>@localhost:15432/dxos_db?sslmode=disable"
   scripts/migrate-core.sh --database-url-env MIGRATE_URL --through <version>
   ```

   Một bản cài đặt mới sẽ chạy tất cả migration khi PostgreSQL khởi tạo lần đầu.

4. Cài đặt hoặc nâng cấp một ứng dụng:

   ```bash
   (cd operator && go run ./cmd/dxos-operator export-crd ../apps/<app>) | kubectl apply -f -
   kubectl get dxapplications -w
   ```

Mỗi lần apply sẽ để lại thế hệ trước đó của ConfigMap được tạo tự động `dxos-public-<hash>`. Hãy xóa những ConfigMap không còn được pod nào sử dụng.

## Chuyển đổi sang Python AI

Overlay cơ sở không triển khai Python AI. Nếu bản cài đặt bổ sung AI, hãy chuẩn bị một overlay cho API và Celery worker sử dụng cùng một image đã được cố định phiên bản, cùng với một Job Alembic chạy một lần. Tuân theo các ranh giới về thẩm quyền và triển khai trong [ADR 0011](../adr/0011-python-intelligence-runtime.vi.md).

1. Lên lịch thời gian ngừng hoạt động cho API AI và các worker cũ, dừng tiếp nhận công việc AI mới, đồng thời sao lưu PostgreSQL và object storage riêng tư. Xác minh khả năng khôi phục trước khi bắt đầu chuyển đổi.

2. Xác nhận máy chủ PostgreSQL 17 đích cung cấp pgvector và PGMQ. Image PostgreSQL tiêu chuẩn trong overlay cơ sở cần được thay thế bằng image có hỗ trợ extension hoặc sử dụng một cơ sở dữ liệu được quản lý có chức năng tương đương. Bật `vector` và `pgmq` trong cơ sở dữ liệu ứng dụng. Cấp các AI database role và queue `dxos_ai_ingest` cùng các quyền broker bị giới hạn trước khi khởi chạy runtime mới.

3. Áp dụng riêng các Core migration đang chờ xử lý. Alembic từ chối schema `cap_ai` cũ nếu không có `cap_ai.alembic_version` hoặc có các mục `cap-ai` cũ trong `core.schema_migrations`. Hãy sử dụng một AI baseline mới hoặc yêu cầu chủ sở hữu cơ sở dữ liệu phê duyệt việc xây dựng lại riêng AI, có xử lý các dấu mốc cũ này. Giữ nguyên dữ liệu Core và lịch sử Core migration, dữ liệu ứng dụng, metadata tệp và các object riêng tư gốc. Xem dữ liệu AI cũ là nằm ngoài phạm vi của quy trình migration tại chỗ, bao gồm các job đang chờ, chỉ mục, thiết lập mô hình và lịch sử hội thoại. Đăng ký lại các gói ứng dụng và các tệp gốc riêng tư theo cơ chế phân quyền hiện hành, đồng thời ingestion lại khi cần thiết.

4. Chạy `alembic upgrade head` một lần với `AI_MIGRATION_DATABASE_URL` được đặt thành tài khoản đăng nhập migration. Job chỉ quản lý `cap_ai` và phải chạy thành công trước khi API và worker khởi động. Xác minh trạng thái sẵn sàng và quá trình ingestion trên baseline mới trước khi mở lại lưu lượng AI.

## Secrets

Mọi secret đều được lấy từ `~/dxos-k8s.env`, tệp này được lưu bên ngoài Git. Đây là bản duy nhất, vì vậy hãy sao lưu nó. Pod đọc secret khi khởi động. Sau khi thay đổi một secret, hãy chạy `apply.sh` và khởi động lại các thành phần sử dụng secret đó:

```bash
kubectl -n dxos rollout restart deployment
```

`KEYCLOAK_DIRECTORY_SECRET` cũng được thiết lập trong Keycloak, trên client `dxos-directory`, bởi Job `keycloak-directory` mà `apply.sh` chạy lại.

`KEDA_DATABASE_PASSWORD` được thiết lập cho tài khoản đăng nhập `dxos_keda` theo cách tương tự bởi `keda-setup`; còn `KEYCLOAK_DATABASE_PASSWORD` được thiết lập cho tài khoản đăng nhập `dxos_keycloak` bởi init container của Pod Keycloak trong lần khởi động tiếp theo.

## Tài khoản

Người dùng được tạo trong Keycloak hoặc trong directory mà Keycloak liên kết để xác thực. Bảng điều khiển quản trị không được công khai; hãy truy cập bằng lệnh `kubectl -n dxos port-forward svc/keycloak 8085:8085` và địa chỉ `http://localhost:8085/admin`.

dxos-authz đọc realm mỗi năm phút và mỗi khi operator liệt kê các tài khoản. Vì vậy, một người dùng mới có thể được cấp vai trò và phòng ban trước lần đăng nhập đầu tiên. Tài khoản bị vô hiệu hóa hoặc xóa trong Keycloak sẽ bị từ chối trong khoảng thời gian đó. Vai trò được cấp trong Workspace UI (*Người dùng & quyền*), còn phòng ban được quản lý trong mục *Tổ chức*.

## Dữ liệu demo

```bash
scripts/k8s/seed-demo.sh ~/dxos-k8s.env seed   # tài khoản, phòng ban, vai trò
scripts/k8s/seed-demo.sh ~/dxos-k8s.env flow   # một yêu cầu đi qua quy trình phê duyệt
```

Script truy cập Keycloak và gateway thông qua port-forward, truy cập PostgreSQL thông qua `kubectl exec`; script cũng thực hiện các lệnh còn lại của `scripts/seed-demo.py`. Chỉ sử dụng script này trên một bản triển khai không chứa dữ liệu thực tế.

## Kiểm tra

- **Trạng thái triển khai:**  
  `kubectl -n dxos get pods` và `kubectl get dxapplications` hiển thị trạng thái sẵn sàng của tất cả workload và ứng dụng (khi sử dụng `components/keda`, cap-hr, cap-process và ClamAV có thể hiển thị số lượng replica bằng 0).

- **Đăng nhập và gateway, thực hiện từ bên ngoài cluster:**

  ```bash
  OIDC_ISSUER_URL=https://<auth host>/realms/dxos APISIX_URL=https://<app host> scripts/test-identity.sh
  ```

- **Các endpoint công khai:**  
  `http://` chuyển hướng đến `https://`; auth host trả về 404 tại `/admin`, `/realms/master` và `/`; app host gửi header `Strict-Transport-Security`; chỉ các cổng 80 và 443 phản hồi.

## Sao lưu

Thực hiện sao lưu trước mỗi buổi demo, bản phát hành hoặc lần nâng cấp; lưu các bản sao lưu bên ngoài cluster và chỉ cho phép operator đọc (các bản sao lưu chứa dữ liệu cá nhân và password hash, do đó cần thiết lập `umask`):

```bash
umask 077
kubectl -n dxos exec postgres-0 -c postgres -- sh -c 'pg_dump -U "$POSTGRES_USER" -d dxos_db -Fc' > dxos_db.dump
kubectl -n dxos exec postgres-0 -c postgres -- sh -c 'pg_dump -U "$POSTGRES_USER" -d dxos_kestra -Fc' > dxos_kestra.dump
kubectl -n dxos exec postgres-0 -c postgres -- sh -c 'pg_dump -U "$POSTGRES_USER" -d dxos_keycloak -Fc' > dxos_keycloak.dump
kubectl -n dxos exec postgres-0 -c postgres -- sh -c 'pg_dumpall -U "$POSTGRES_USER" --roles-only --no-role-passwords' > roles.sql
```

Kiểm tra bản dump bằng cách khôi phục nó vào một PostgreSQL 17 tạm thời (`pg_restore`). Các bản dump giữ nguyên chủ sở hữu object và quyền truy cập được cấp: hãy tạo các role từ `roles.sql` trước, đồng thời khôi phục mà không sử dụng `--no-owner` hoặc `--no-privileges`; nếu không, các service sẽ mất quyền truy cập vào những object đã được khôi phục. Mật khẩu của các role không nằm trong bản dump mà được lấy từ tệp secrets.

`dxos_keycloak` chứa tài khoản, session và thiết lập realm của Keycloak, bao gồm password hash và client secret: hãy bảo vệ bản dump này như một secret.

[ Sao lưu và khôi phục](backup-restore.vi.md) mô tả quy trình đầy đủ, bao gồm cả object storage, dành cho Compose.

## Gỡ bỏ

Các volume trong overlay ví dụ sử dụng StorageClass có chính sách `Retain`. Việc xóa namespace hoặc cluster không xóa các ổ đĩa; chúng vẫn tiếp tục bị tính phí cho đến khi được xóa thông qua nhà cung cấp. Hãy xóa cả các bản ghi DNS và certificate của load balancer, đồng thời xoay vòng tất cả secret trong tệp.