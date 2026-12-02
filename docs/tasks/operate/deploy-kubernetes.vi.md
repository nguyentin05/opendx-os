---
title: Triển khai trên Kubernetes
description: Vận hành hằng ngày triển khai Kubernetes, từ cập nhật và secret đến dữ liệu demo, kiểm tra và sao lưu.
diataxis: how-to
status: active
last_reviewed: 2026-12-01
source_reviewed: 2026-12-01
---

# Triển khai trên Kubernetes

Mục tiêu: giữ triển khai Kubernetes luôn được cập nhật, kiểm tra và sao lưu.

Triển khai Kubernetes nằm trong
[`deploy/k8s`](https://github.com/nguyentin05/opendx-os/tree/main/deploy/k8s).
[README](https://github.com/nguyentin05/opendx-os/blob/main/deploy/README.md)
của thư mục đó mô tả các yêu cầu của cụm, cách viết overlay, file secret và
toàn bộ quy trình triển khai lần đầu. Trang này tóm tắt triển khai lần đầu,
rồi trình bày các công việc tiếp theo: cập nhật, secret, dữ liệu demo, kiểm tra
và sao lưu. Các lệnh giả định namespace `dxos` và file secret
`~/dxos-k8s.env` được truyền cho `deploy/k8s/apply.sh`.

## Triển khai lần đầu {#first-deployment}

Cụm cần đáp ứng các yêu cầu sau:

- Các node `amd64`: image controller chỉ được build cho `linux/amd64`.
- Khoảng 5 GiB bộ nhớ được yêu cầu và tối đa khoảng 12 GiB sử dụng, chẳng hạn
  hai node 2 vCPU và 8 GiB.
- Một StorageClass mặc định với volume `ReadWriteOnce`, ưu tiên có
  `reclaimPolicy: Retain`.
- Một Ingress controller hoặc triển khai Gateway API, chứng chỉ TLS và hai tên
  host: một tên cho Workspace UI và gateway, một tên cho Keycloak.
- `kubectl` 1.27 trở lên.

Chỉ overlay `eks` đã chạy trên cụm; `gke`, `aks` và `onprem` là các ví dụ tham
chiếu. Để triển khai, làm theo các bước sau:

1. Sao chép overlay mẫu trong `deploy/k8s/overlays` gần cụm của bạn nhất, rồi
   đặt sáu giá trị `dxos-public` của overlay và `APISIX_TRUSTED_PROXY`
   ([địa chỉ client của gateway](#gateway-client-address)). README liệt kê các
   đường dẫn entry point phải định tuyến và các đường dẫn phải từ chối.
2. Ghi file secret bên ngoài repository:
   `scripts/init-env.sh ~/dxos-k8s.env`. Hãy giữ lại file này: PostgreSQL chỉ
   nhận mật khẩu của nó khi lần đầu khởi tạo volume.
3. Áp dụng overlay và chờ các pod:

    ```bash
    deploy/k8s/apply.sh deploy/k8s/overlays/<your-overlay> ~/dxos-k8s.env
    kubectl -n dxos get pods -w
    ```

4. Trỏ cả hai tên host đến địa chỉ entry point bằng nhà cung cấp DNS:
   `kubectl -n dxos get ingress dxos` với overlay Ingress, hoặc
   `kubectl -n dxos get gateway dxos` với overlay Gateway API.
5. Ghim các image bằng digest (bước 1 của [Cập nhật](#update)), rồi cài các ứng
   dụng (bước 4 của cùng mục).
6. Chạy các [kiểm tra](#check).

## Những gì đang chạy {#what-runs}

Tier 1 (PostgreSQL, Keycloak, dxos-authz, Hasura, APISIX, Kestra, SeaweedFS)
luôn chạy. Với component tùy chọn `components/keda`, cap-hr, cap-process và
ClamAV chỉ chạy khi có công việc và khởi động khi công việc đến. Yêu cầu đầu
tiên sau một khoảng im lặng mất vài giây, còn lần quét virus đầu tiên mất một
đến hai phút. Khi không có component, mọi service luôn chạy.

Mọi workload chạy một replica, không có failover. Xem
[tính sẵn sàng và khả năng mở rộng](production-checklist.md#availability-and-scaling).

## Địa chỉ máy khách của gateway {#gateway-client-address}

Các giới hạn tốc độ của gateway ([Giới hạn và timeout của
gateway](install-compose.md#gateway-limits-and-timeouts)) đếm theo địa chỉ
client. APISIX chỉ đọc `X-Forwarded-For` từ một kết nối có địa chỉ nằm trong
`APISIX_TRUSTED_PROXY` trong `dxos-public`, rồi đếm địa chỉ cuối cùng, tức địa
chỉ mà load balancer đã thêm vào. Mặc định cơ bản `127.0.0.1/32` không tin
cậy proxy nào trên mạng, nên mọi yêu cầu đi qua load balancer đều được tính
cho chính địa chỉ của load balancer. Hãy đặt dải địa chỉ mà load balancer hoặc
Ingress controller của bạn kết nối đến:

- Overlay `eks` đặt `192.168.0.0/16`, dải VPC mặc định của eksctl, nơi ALB
  kết nối đến. Dùng dải VPC của bạn nếu dải đó khác.
- Các overlay `gke`, `aks` và `onprem` giữ mặc định: hãy đặt subnet của load
  balancer hoặc subnet của các pod thuộc Ingress controller.

Chỉ tin cậy các địa chỉ mà client không thể kết nối trực tiếp đến và một proxy
thêm địa chỉ kết nối của client vào `X-Forwarded-For`.

## Cập nhật {#update}

1. Ghim các image mới bằng digest trong overlay (`images:` với `digest:`).
   Bản base dùng các tag `:main`, tag này có thể di chuyển, và một node giữ
   image `:main` đã cache qua lần khởi động lại pod. Các image của bên thứ ba
   (PostgreSQL, Hasura, Keycloak, APISIX, Kestra, SeaweedFS, ClamAV) đã được
   ghim trong base dưới dạng `name:tag@sha256:<digest>`, với các pin giống
   `compose.yaml`. Muốn di chuyển một image, hãy thay đổi cả hai file cùng lúc.
   `scripts/k8s/check-compose-parity.py` báo lỗi khi một image không có digest
   hoặc hai file ghim image đó khác nhau.
2. Chạy `deploy/k8s/apply.sh <overlay> ~/dxos-k8s.env`. Lệnh này tạo lại ba
   Secret (và `dxos-keda` khi `KEDA_DATABASE_PASSWORD` được đặt), chạy lại
   setup Job (`keycloak-directory`, `keda-setup`) rồi áp dụng overlay bằng
   server-side apply.
3. Nếu bản phát hành thêm một migration lõi, hãy áp dụng migration đó vào cơ sở
   dữ liệu đang chạy:

    ```bash
    kubectl -n dxos port-forward svc/postgres 15432:5432 &
    export MIGRATE_URL="postgres://dxos_admin:<POSTGRES_PASSWORD>@localhost:15432/dxos_db?sslmode=disable"
    scripts/migrate-core.sh --database-url-env MIGRATE_URL --through <version>
    ```

    Một bản cài mới chạy mọi migration khi PostgreSQL lần đầu khởi tạo.

4. Cài hoặc nâng cấp một ứng dụng:

    ```bash
    (cd operator && go run ./cmd/dxos-operator export-crd ../apps/<app>) | kubectl apply -f -
    kubectl get dxapplications -w
    ```

Mỗi lần apply để lại thế hệ ConfigMap được sinh ra trước đó
`dxos-public-<hash>`. Hãy xóa các ConfigMap không còn pod nào dùng.

## Chuyển đổi sang Python AI {#python-ai-cutover}

Base overlay không triển khai Python AI. Nếu bản cài của bạn thêm AI, hãy
chuẩn bị một overlay cho API và Celery worker dùng cùng một locked image, cùng
với một Alembic migration Job one-shot. Hãy tuân theo ranh giới authority và
triển khai trong [ADR 0011](../../adr/0011-python-intelligence-runtime.md).

1. Lên lịch downtime cho legacy AI API và worker, dừng công việc AI mới, rồi sao
   lưu PostgreSQL và private object storage. Hãy xác minh khôi phục trước khi
   bắt đầu chuyển đổi.
2. Xác nhận PostgreSQL 17 đích cung cấp pgvector và PGMQ. Stock PostgreSQL
   image trong base overlay cần một replacement có khả năng extension hoặc một
   managed database tương đương. Bật `vector` và `pgmq` trong application
   database. Cung cấp các database role của AI và queue `dxos_ai_ingest` cùng
   broker grants giới hạn trước khi khởi động runtime mới.
3. Áp dụng riêng các Core migration đang chờ. Alembic từ chối legacy schema
   `cap_ai` nếu thiếu `cap_ai.alembic_version` hoặc thiếu legacy entry
   `cap-ai` trong `core.schema_migrations`. Dùng một AI baseline mới hoặc nhờ
   database owner phê duyệt một AI-only rebuild để xử lý các legacy marker đó.
   Giữ nguyên Core data, Core migration history, application data, file
   metadata và private object gốc. Coi legacy AI data nằm ngoài migration
   in-place, gồm queued job, index, model setting và conversation history.
   Đăng ký lại application package và private original theo authority hiện tại,
   rồi re-ingest khi cần.
4. Chạy `alembic upgrade head` một lần với `AI_MIGRATION_DATABASE_URL` trỏ đến
   migration login. Job chỉ quản lý `cap_ai` và phải thành công trước khi API
   và worker khởi động. Hãy xác minh readiness và ingestion theo baseline mới
   trước khi mở lại lưu lượng AI.

## Bí mật {#secrets}

Mọi secret đều đến từ `~/dxos-k8s.env`, file này được giữ ngoài Git. File đó
là bản sao duy nhất, vì vậy hãy sao lưu. Với các secret và setting mà mỗi secret
được đưa vào, xem [cấu hình](../../reference/configuration.md#kubernetes). Một
Pod đọc secret khi khởi động. Sau khi thay đổi secret, chạy `apply.sh` và
khởi động lại các thành phần đọc secret đó:

```bash
kubectl -n dxos rollout restart deployment
```

`KEYCLOAK_DIRECTORY_SECRET` cũng được đặt trong Keycloak, trên client
`dxos-directory`, bởi Job `keycloak-directory` mà `apply.sh` chạy lại.
`KEDA_DATABASE_PASSWORD` được đặt trên login `dxos_keda` bởi `keda-setup` theo
cùng cách; `KEYCLOAK_DATABASE_PASSWORD` được đặt trên login `dxos_keycloak`
bởi init container của Pod Keycloak khi pod khởi động lần tiếp theo.

## Tài khoản {#accounts}

Tạo người dùng trong Keycloak hoặc trong directory mà Keycloak liên kết. Admin
console không công khai; truy cập bằng
`kubectl -n dxos port-forward svc/keycloak 8085:8085` và
`http://localhost:8085/admin`. dxos-authz đọc realm mỗi năm phút và khi một
operator liệt kê tài khoản. Vì vậy người mới có thể nhận vai trò và phòng ban
trước lần đăng nhập đầu tiên. Tài khoản bị vô hiệu hóa hoặc xóa trong Keycloak
sẽ bị từ chối trong khoảng thời gian đó. Cấp vai trò trong Workspace UI
(**Người dùng & quyền**), và quản lý phòng ban trong **Tổ chức**.

## Dữ liệu demo {#demo-data}

```bash
scripts/k8s/seed-demo.sh ~/dxos-k8s.env seed   # tài khoản, phòng ban, vai trò
scripts/k8s/seed-demo.sh ~/dxos-k8s.env flow   # một yêu cầu qua chuỗi phê duyệt
```

Script truy cập Keycloak và gateway qua port-forward, và truy cập PostgreSQL
qua `kubectl exec`. Script này cũng tiếp nhận các lệnh khác của
`scripts/seed-demo.py`. Chỉ dùng nó trên triển khai không chứa dữ liệu thật.

## Kiểm tra {#check}

Chạy các kiểm tra sau mỗi lần triển khai:

- Rollout:
  `kubectl -n dxos get pods` và `kubectl get dxapplications` hiển thị mọi
  workload và application đã sẵn sàng (với `components/keda`, cap-hr,
  cap-process và ClamAV có thể hiển thị số replica bằng zero).
- Đăng nhập và gateway, từ bên ngoài cụm:

    ```bash
    OIDC_ISSUER_URL=https://<auth host>/realms/dxos APISIX_URL=https://<app host> scripts/test-identity.sh
    ```

- Mặt public: `http://` chuyển hướng sang `https://`; auth host trả về 404
  trên `/admin`, `/realms/master` và `/`; app host gửi
  `Strict-Transport-Security`; chỉ cổng 80 và 443 phản hồi.

## Sao lưu {#back-up}

Thực hiện các bản sao lưu này trước khi demo, phát hành hoặc nâng cấp. Giữ chúng
bên ngoài cụm và chỉ các operator mới đọc được (chúng chứa dữ liệu cá nhân và
password hash, do đó cần dùng `umask`):

```bash
umask 077
kubectl -n dxos exec postgres-0 -c postgres -- sh -c 'pg_dump -U "$POSTGRES_USER" -d dxos_db -Fc' > dxos_db.dump
kubectl -n dxos exec postgres-0 -c postgres -- sh -c 'pg_dump -U "$POSTGRES_USER" -d dxos_kestra -Fc' > dxos_kestra.dump
kubectl -n dxos exec postgres-0 -c postgres -- sh -c 'pg_dump -U "$POSTGRES_USER" -d dxos_keycloak -Fc' > dxos_keycloak.dump
kubectl -n dxos exec postgres-0 -c postgres -- sh -c 'pg_dumpall -U "$POSTGRES_USER" --roles-only --no-role-passwords' > roles.sql
```

Kiểm tra một dump bằng cách khôi phục nó vào PostgreSQL 17 tạm thời
(`pg_restore`). Các dump giữ object owner và grant: hãy tạo các role từ
`roles.sql` trước, rồi khôi phục không dùng `--no-owner` hoặc
`--no-privileges`, nếu không các service sẽ mất quyền truy cập đối với object
đã khôi phục. Password của role không nằm trong dump; chúng đến từ file secret.

`dxos_keycloak` lưu tài khoản, session và realm setting của Keycloak, gồm
password hash và client secret, nên hãy bảo vệ dump đó như một secret.

Các dump không gồm attachment. Hãy sao chép attachment bucket đồng thời, khi
không thành phần nào ghi vào bucket, hoặc snapshot SeaweedFS PersistentVolume
với nhà cung cấp của bạn. Bucket là `dxos-attachments` trên Service
`seaweedfs`, cổng `8333`; lệnh
`kubectl -n dxos port-forward svc/seaweedfs 8333:8333` giúp một S3 client truy
cập được bucket. Các key là `S3_ACCESS_KEY_ID` và `S3_SECRET_ACCESS_KEY` trong
file secret. Dự án không cung cấp lệnh cho việc sao chép này.
[Sao lưu và khôi phục](backup-restore.md) mô tả quy trình đầy đủ, gồm object
storage, cho Compose.

## Khôi phục {#restore}

Kubernetes chưa có restore được script hóa hoặc kiểm thử. Việc khôi phục tuân
theo cùng thứ tự như trên Compose:

1. Dừng các workload ghi dữ liệu (scale chúng về zero).
2. Tạo các role từ `roles.sql`, rồi khôi phục `dxos_db`, `dxos_kestra` và
   `dxos_keycloak` bằng `pg_restore`, không dùng `--no-owner` hoặc
   `--no-privileges`.
3. Sao chép object trở lại bucket, hoặc khôi phục volume snapshot.
4. Scale workload trở lại, rồi chạy các [kiểm tra](#check).

Hãy diễn tập trên cụm tạm thời trước khi dựa vào quy trình này.

## Gỡ bỏ {#remove}

Các volume dùng StorageClass `Retain` trong overlay ví dụ. Khi xóa namespace
hoặc cụm, disk vẫn được giữ và tiếp tục tính phí cho đến khi bạn xóa chúng với
nhà cung cấp. Hãy xóa cả DNS record và chứng chỉ của load balancer, đồng thời
rotate mọi secret trong file.
