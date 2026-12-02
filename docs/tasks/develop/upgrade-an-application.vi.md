---
title: Nâng cấp ứng dụng
description: Thay đổi gói của ứng dụng đã cài đặt và triển khai phiên bản mới an toàn.
diataxis: how-to
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Nâng cấp ứng dụng

Mục tiêu: thay đổi một ứng dụng đã cài đặt và triển khai phiên bản mới mà không
gián đoạn.

Nâng cấp là định nghĩa mới của ứng dụng đã cài đặt: bạn chỉnh sửa gói và tăng
`metadata.version`, còn Operator hội tụ database, Hasura, registry và workflows
đến định nghĩa đó. Phiên bản trước tiếp tục phục vụ cho đến khi phiên bản mới
được áp dụng đầy đủ. Operator từ chối nâng cấp nếu không thể áp dụng mà không có
data migration.

Operator so sánh toàn bộ định nghĩa, không so sánh số phiên bản. Nó áp dụng mọi
thay đổi trong manifest, tệp quy trình hoặc knowledge policy, còn
`metadata.version` là text tự do và không bao giờ được sắp thứ tự. Vẫn nên tăng
giá trị này để registry, deployment history và `status.activeVersion` cho biết
định nghĩa nào đang phục vụ.

## Kiểm tra thay đổi có được phép không {#check-that-the-change-is-allowed}

Operator so sánh manifest mới với các bảng đang chạy trước khi thay đổi bất cứ
thứ gì.

| Thay đổi | Kết quả |
| --- | --- |
| Thêm bảng | Được tạo |
| Thêm cột nghiệp vụ nullable | Được thêm bằng `ALTER TABLE ... ADD COLUMN` |
| Thêm state machine vào bảng thường | Được phép: `status` được thêm với state ban đầu mới làm default |
| Thêm state, command hoặc transition | Được phép; `status` CHECK được viết lại để liệt kê chính xác các state đã khai báo |
| Xóa state mà không có record nào sử dụng | Được phép |
| Thay đổi access rules, record filters, shared access, UI hoặc labels | Được áp dụng; quyền Hasura và table grants được tạo lại, còn quyền và grant không khai báo trong plan bị xóa |
| Thêm role | Được đăng ký |
| Xóa role | Role và các assignment của nó bị xóa |
| Ngừng khai báo bảng | Quyền Hasura của bảng bị xóa; bảng và các dòng dữ liệu được giữ lại |
| Thêm, thay đổi hoặc xóa workflow | Sau khi định nghĩa mới được cài đặt, luồng được triển khai, triển khai lại hoặc xóa trong Kestra |
| Thêm capability | Được phép khi capability đang bật |
| Thay đổi type của cột | **Bị từ chối** |
| Thay đổi nullability của cột | **Bị từ chối** |
| Thêm cột nghiệp vụ `NOT NULL` vào bảng hiện có | **Bị từ chối** |
| Xóa cột khỏi manifest (cột vẫn tồn tại trong bảng) | **Bị từ chối** |
| Xóa state mà record vẫn đang sử dụng | **Bị từ chối** |
| Thêm `cap-hr` vào ứng dụng đã có bảng, hoặc biến bảng hiện có thành child table | **Bị từ chối**: system column mới (`org_unit_id` hoặc cột cha) không có default cho các dòng hiện có |
| Khai báo role hoặc bảng thuộc ứng dụng hoặc nền tảng khác sở hữu | **Bị từ chối** |
| Khai báo capability chưa được bật | **Bị từ chối** |

Thay đổi schema bị từ chối báo cáo mọi vấn đề, ví dụ:
`schema of domain.equipment_loans cannot be converged without data migration:
column "return_date" nullable=false, manifest declares nullable=true`.

Thay đổi biểu thức `check` trên cột hiện có không bị từ chối cũng không được áp
dụng: cột giữ constraint lúc được tạo. Các quy tắc đến từ Operator planner; xem
thêm [manifest lifecycle](../../reference/manifest/lifecycle.md).

## Chuẩn bị phiên bản mới {#prepare-the-new-version}

1. Chỉnh sửa gói: manifest và các tệp quy trình nếu chúng thay đổi.
2. Tăng `metadata.version`, ví dụ từ `0.1.0` lên `0.2.0`.
3. Xác thực và xem xét plan:

    ```bash
    go -C operator run ./cmd/dxos-operator validate ../apps/<app>/manifest.yaml
    go -C operator run ./cmd/dxos-operator plan ../apps/<app>/manifest.yaml
    go -C operator run ./cmd/dxos-operator plan -format hasura ../apps/<app>/manifest.yaml
    ```

    Kết quả mong đợi: `Valid manifest: <app_id> (v0.2.0)`. `plan` in toàn bộ
    định nghĩa (các câu lệnh `CREATE TABLE IF NOT EXISTS`, constraints,
    triggers và grants), không phải phần chênh lệch so với phiên bản đã cài.
    So sánh schema ở trên chỉ chạy khi Operator áp dụng gói, nên kiểm tra thay
    đổi với bảng trước khi áp dụng.

## Áp dụng trên Compose {#apply-on-compose}

Service `operator` cài chính xác các gói trong `OPERATOR_APPS_DIR` (mặc định
`./apps`, được mount read-only) và kiểm tra chúng mỗi
`OPERATOR_RECONCILE_INTERVAL` (mặc định `30s`).

1. Thay tệp của gói tại chỗ, ví dụ
   `cp new/manifest.yaml apps/<app>/manifest.yaml`. Đừng xóa thư mục gói trước:
   nếu một lần reconcile không tìm thấy gói, ứng dụng sẽ bị gỡ cài đặt (data và
   roles được giữ lại nhưng ứng dụng ngừng phục vụ cho đến khi gói trở lại).
2. Theo dõi Operator:

    ```bash
    docker compose logs -f operator
    ```

    Kết quả mong đợi trong một interval: dòng `reconciled` với
    `installed=[<app_id>]`, và `workflows=[...]` khi có luồng thay đổi.

3. Kiểm tra registry và deployment history:

    ```bash
    docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c \
      "SELECT version, status, last_error FROM core.apps WHERE app_id = '\''<app_id>'\''" -c \
      "SELECT version, status, last_error, started_at, completed_at FROM core.app_deployments WHERE app_id = '\''<app_id>'\'' ORDER BY started_at DESC LIMIT 5"'
    ```

    Kết quả mong đợi: `core.apps` hiển thị phiên bản mới `Ready` và không có
    `last_error`; dòng `core.app_deployments` mới nhất của phiên bản đó là
    `Ready` và có `completed_at`.

Nếu Operator từ chối nâng cấp, log có dòng `reconcile problems`, dòng
deployment `Failed` kèm lý do trong `last_error`, và cùng lý do trong
`core.apps.last_error` trong khi dòng vẫn `Ready` ở phiên bản trước. Sửa gói.
Operator thử lại gói đã thay đổi trong lần reconcile tiếp theo, còn gói không
thay đổi nhưng bị từ chối sau 10 phút. Lỗi không thuộc về định nghĩa, chẳng hạn
Hasura không thể truy cập, được thử lại trong lần reconcile tiếp theo.

Không có service `operator`, lệnh
`dxos-operator apply apps/<app>/manifest.yaml` áp dụng một gói với cùng quy tắc
và in `Applied application <app_id> (v<version>)`
([command-line environment](../../reference/cli/dxos-operator.md#environment)).

## Áp dụng trên Kubernetes {#apply-on-kubernetes}

Trên Kubernetes, ứng dụng là tài nguyên `DXApplication` có phạm vi cluster và
tên là `app_id` sau khi thay `_` bằng `-`.

1. Xuất gói mới:

    ```bash
    go -C operator run ./cmd/dxos-operator export-crd ../apps/<app> | kubectl apply -f -
    ```

2. Chờ generation mới và đọc kết quả:

    ```bash
    kubectl wait dxapplication/<name> --for=condition=Ready
    kubectl get dxapplication <name> -o wide
    kubectl get dxapplication <name> -o jsonpath='{.status.activeVersion}{"\n"}'
    kubectl events --for dxapplication/<name>
    ```

    Kết quả mong đợi: `Ready=True` với lý do `InSync`,
    `observedGeneration` bằng `generation` của tài nguyên,
    `status.activeVersion` bằng phiên bản mới và sự kiện `Applied`
    `applied version <version>`.

Các điều kiện cho biết nâng cấp dừng ở đâu:

| Điều kiện | `False` nghĩa là | Lý do |
| --- | --- | --- |
| `Valid` | Spec không qua xác thực, xung đột ứng dụng khác hoặc bị registry từ chối | `InvalidSpec`, `PlanConflict`, `RegistryConflict` |
| `SchemaInSync` | Thay đổi schema cần data migration | `SchemaBlocked` |
| `PermissionsInSync` | DDL hoặc metadata Hasura không thể áp dụng | `ApplyFailed` |
| `Published` | `core.apps` không được cập nhật; thông báo nói `previous version kept` | `ApplyFailed` |
| `Ready` | Bất kỳ điều kiện trên hoặc workflows không triển khai được | `NotReady`, `WorkflowsNotDeployed` |

Mỗi lỗi cũng được phát thành Warning event (`SpecInvalid`, `PlanConflict`,
`RegistryConflict`, `SchemaBlocked`, `ApplyFailed` hoặc
`WorkflowsNotDeployed`), còn `status.activeVersion` giữ phiên bản trước.
Controller thử reconciliation thất bại vài lần trong vòng vài giây, sau đó gần
như một phút một lần. Để thử lại ngay sau khi sửa nguyên nhân, đặt hoặc thay
annotation `dxos.io/reconcileAt`
([controller flags](../../reference/cli/dxos-operator.md#dxos-controller-flags)).

## Điều gì xảy ra với dữ liệu và công việc đang chạy {#what-happens-to-data-and-running-work}

- Các dòng hiện có không bao giờ được ghi lại. Cột nullable mới trống trong các
  dòng cũ, còn cột `status` mới nhận state ban đầu.
- Record ở state không còn cung cấp command trong phiên bản mới sẽ giữ state đó.
  Hãy lập kế hoạch transitions để các record đó vẫn có thể hoàn tất.
- cap-process đọc định nghĩa từ `core.apps` ở mỗi lệnh, nên lệnh đầu tiên sau
  khi registry commit dùng quy tắc mới. Lệnh đến trong lúc nâng cấp chạy theo
  định nghĩa trước đó.
- Tệp workflow mới chỉ được triển khai sau khi định nghĩa mới được cài đặt.
  Trước thời điểm đó, các luồng trước vẫn tiếp nhận sự kiện.
- Thay đổi role đến authz và GraphQL ở request tiếp theo, và đến cap-process,
  cap-hr trong `ROLE_CACHE_TTL` (mặc định `5s`; Compose không truyền giá trị này
  cho cap-process, service này luôn dùng `5s`).

## Khôi phục phiên bản trước {#roll-back}

Không có lệnh rollback theo từng cặp phiên bản. Chọn hành động phù hợp với
tình huống:

| Tình huống | Cần làm |
| --- | --- |
| Nâng cấp bị từ chối | Không có gì thay đổi. Sửa gói, hoặc khôi phục tệp gói trước: định nghĩa giống hệt định nghĩa đã cài đặt sẽ không tạo công việc |
| Nâng cấp đã áp dụng và bạn muốn hành vi cũ | Tiến tới trước: xuất bản phiên bản mới hơn khôi phục quy tắc, UI, lệnh và workflow cũ. Giữ mọi cột hoặc bảng mà nâng cấp đã thêm và mọi state mà record đang dùng, vì xóa chúng sẽ bị từ chối |
| Nâng cấp thất bại sau khi DDL đã chạy (lỗi Hasura hoặc database, không phải từ chối) | Metadata Hasura được khôi phục từ snapshot trước khi apply và registry giữ phiên bản trước, nhưng cột đã thêm vẫn còn trong bảng. Sửa nguyên nhân và áp dụng lại phiên bản mới; quay lại manifest cũ bị từ chối cho đến khi manifest khai báo các cột đó |
| Dữ liệu phải quay về thời điểm trước | Khôi phục toàn bộ cài đặt từ bản backup ([Backup and restore](../operate/backup-restore.md)); hành động này ảnh hưởng mọi ứng dụng |

Để ngừng phục vụ ứng dụng thay vào đó, xóa gói (Compose) hoặc xóa
`DXApplication` (Kubernetes). Dòng registry thành `Removed`, quyền và luồng bị
xóa, còn bảng, dữ liệu, roles và role assignments được giữ để cài lại sau.

## Liên quan {#related}

- [Manifest schema](../../reference/manifest/schema.md) và
  [lifecycle](../../reference/manifest/lifecycle.md)
- [Ownership and versions](../../concepts/data/ownership-and-versions.md)
- [Chạy quy trình làm việc](run-workflows.md)
- [Control plane](../../concepts/architecture/control-plane.md)
