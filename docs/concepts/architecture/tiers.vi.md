---
title: Ba cấp
description: Hạ tầng Cấp 1, năng lực Cấp 2 và gói ứng dụng Cấp 3.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Ba cấp

OpenDX-OS tách biệt hạ tầng dùng chung, các năng lực tái sử dụng và các ứng
dụng được khai báo. Mỗi cấp chỉ phụ thuộc vào các cấp ở bên dưới, và mọi thay
đổi đều nên được thực hiện ở cấp thấp nhất có thể sở hữu nó. Sự phân tách này
là quyết định đã được chấp nhận trong
[ADR 0001](../../adr/0001-three-tier-composable-architecture.md).

```mermaid
flowchart TB
    subgraph T3["Tier 3: Declarative domain applications (apps/*)"]
        direction LR
        PROC["apps/procurement"]
        MAINT["apps/maintenance"]
        TIME["apps/timesheet"]
        LIB["apps/personal-library"]
    end

    subgraph T2["Tier 2: Composable H-P-D-I capabilities and App Shell"]
        UI["workspace-ui<br/>schema-driven lists, forms, inbox, history, Assistant"]
        CHR["cap-hr (H)<br/>departments and staff"]
        CPROC["cap-process (P)<br/>versioned commands, files, events"]
        CWORK["cap-work<br/>work items (schema, read through Hasura)"]
        CAI["cap-ai (I)<br/>knowledge ingestion, scoped search, Assistant"]
        CDATA["cap-data (D)<br/>OT and BI: planned for v1.1.0"]
    end

    subgraph T1["Tier 1: Headless open-core PaaS (platform/)"]
        GW["Apache APISIX gateway"]
        KC["Keycloak OIDC"]
        AUTHZ["dxos-authz<br/>acting role from core.user_roles"]
        HASURA["Hasura GraphQL Engine<br/>row, column, relationship permissions"]
        KESTRA["Kestra workflow engine"]
        PG[("PostgreSQL 17<br/>core.* shared + domain.* per app<br/>(pgvector and PGMQ for cap-ai)")]
        S3[("SeaweedFS + ClamAV<br/>quarantined files")]
    end

    subgraph CP["Out-of-band control plane (operator/)"]
        OP["dxos-operator CLI<br/>validate | plan | apply | reconcile | export-crd"]
        CTRL["dxos-controller<br/>Kubernetes DXApplication controller"]
    end

    T3 -. "manifest.yaml" .-> OP & CTRL
    OP & CTRL -. "DDL, triggers, Hasura metadata, flows, registry" .-> T1
    UI ==> GW
    GW ==> HASURA & CPROC & CHR & CAI & AUTHZ & KC
    HASURA -. "auth webhook" .-> AUTHZ
    HASURA ==> PG
    CPROC ==> PG & S3
    CPROC -. "work items" .-> CWORK
    CHR ==> PG
    CAI ==> PG
    CAI -. "verified original reads" .-> CPROC
    CPROC -. "outbox events" .-> KESTRA
    KESTRA -. "workflow effects" .-> CPROC
```

## Tier 1: hạ tầng dùng chung {#tier-1-shared-infrastructure}

Tier 1 là nền tảng headless. Nó cung cấp cơ sở dữ liệu, xác thực
(Keycloak) và phân quyền (`dxos-authz`), gateway, workflow engine,
object storage và scanning. Mọi ứng dụng dùng chung cùng các instance; không
ứng dụng nào có cơ sở dữ liệu hoặc engine riêng. Tier 1 không bao giờ tham chiếu
đến các bảng của Tier 2 hoặc Tier 3.

Keycloak chỉ chứng minh danh tính của người gọi. Nền tảng quyết định vai trò mà
họ hành động và vai trò đó được phép làm gì, dựa trên `core.user_roles` và các
manifest đã cài đặt ([ADR 0007](../../adr/0007-keycloak-authenticates-platform-authorizes.md)).
Việc neo các audit checkpoint bên ngoài PostgreSQL là một yêu cầu chưa được
triển khai ([kiểm tra audit](../../reference/data-contracts/writes-and-versions.md#version-command-audit-and-retry)).

## Tier 2: các năng lực và App Shell {#tier-2-capabilities-and-app-shell}

Tier 2 cung cấp các dịch vụ H-P-D-I tái sử dụng:

| Năng lực | Trách nhiệm | Trạng thái |
| --- | --- | --- |
| `cap-hr` (H) | Phòng ban và nhân viên: ai làm việc ở đâu, phạm vi `department` đọc dữ liệu nào | Dịch vụ và schema |
| `cap-process` (P) | Các command, kiểm tra nghiệp vụ, tải và quét tệp, lịch sử bản ghi và phân phối sự kiện đến workflow | Dịch vụ và schema |
| `cap-work` | Các work item được mở và đóng bởi các workflow effect, đọc qua Hasura | Chỉ có schema; cap-process ghi các item. Dịch vụ cap-work và bảng Kanban đã được lên kế hoạch (#27, #44) |
| `cap-data` (D) | Kiểm tra và khử trùng OT, export đã reconciled, BI và lineage | Chỉ có schema; dịch vụ chuyển sang schema `cap_data` trong v1.1.0 (#111) |
| `cap-ai` (I) | Truy xuất tài liệu kèm trích dẫn, kiến thức cá nhân và ứng dụng, quản trị model và Assistant chung | FastAPI và một Celery worker dùng chung một image Python. Worker xử lý Markdown, PDF và English OCR. |
| `workspace-ui` | Điều hướng dựa trên registry, danh sách, form, chi tiết bản ghi với command và lịch sử, hộp thư đến, Công việc của tôi, trang kiến thức và Assistant | Đã triển khai; các chế độ xem Kanban, Calendar và OT/BI chưa có |

Các năng lực sở hữu schema của mình, đăng ký chúng trong
`core.capabilities` và được bật theo từng cài đặt. Một năng lực đang được ứng
dụng đã cài đặt sử dụng không thể bị tắt, và tắt một năng lực chưa dùng không
xóa dữ liệu đã lưu của nó.
[Các năng lực](../building-blocks/capabilities.md) giải thích nội dung từng năng
lực sở hữu.

AI dùng tìm kiếm toàn văn PostgreSQL, pgvector và PGMQ; các extension được cung
cấp trong image cơ sở dữ liệu và cap-ai tạo chúng khi khởi động. Alembic sở hữu
`cap_ai`, còn Core là cơ quan có thẩm quyền đối với người dùng, vai trò, ứng
dụng và bản gốc. [Model Gateway](../../reference/rag/api.md#model-gateway) là
đường dẫn dispatch provider duy nhất. Model không thuộc bất kỳ cấp nào: tổ chức
tự chạy hoặc mua chúng rồi đăng ký provider được lưu trữ hoặc cục bộ, và Core
không phụ thuộc vào chúng.
[Câu trả lời của model](../../tasks/administer/ai-models.md#example-run-models-locally) có
ví dụ về cách chạy model cục bộ.
[ADR 0011](../../adr/0011-python-intelligence-runtime.md) mô tả runtime
và ranh giới tin cậy của parser.

## Tier 3: các gói ứng dụng {#tier-3-application-packages}

Một gói Tier 3 khai báo:

- `manifest.yaml`: các năng lực, vai trò, quyền truy cập dùng chung, bảng miền,
  workflow và chính sách kiến thức tùy chọn;
- `workflows/*.yaml`: các Kestra flow giới hạn ở các loại task đã khai báo và có
  thể review.

Operator cài đặt gói ở ngoài luồng. Các runtime service đọc cấu hình đã công
bố và không bao giờ gọi Operator cho mỗi request.
[Các ứng dụng](../building-blocks/applications.md) giải thích về gói.

## Ví dụ: vị trí của procurement {#example-where-procurement-lives}

Ứng dụng procurement chạm tới mọi cấp, nhưng chỉ gói của nó mới dành riêng cho
nó.

| Phần của tính năng | Cấp | Nơi định nghĩa |
| --- | --- | --- |
| Requests, vendors và line items; các trạng thái `DRAFT → SUBMITTED → BUDGET_REVIEW → APPROVED`; ai được phép phê duyệt | 3 | `apps/procurement/manifest.yaml` |
| Mở một review work item khi một request được submit | 3 | `apps/procurement/workflows/procurement_flow.yaml` |
| Chạy `approve` kèm kiểm tra version, audit row và event | 2 | `cap-process`, cùng mã nguồn cho mọi ứng dụng |
| Biết request của requester thuộc phòng ban nào | 2 | `cap-hr` (`cap_hr.staff`) |
| Danh sách request, form và nút approve | 2 | `workspace-ui`, render từ manifest |
| Lưu trữ vendor quote và quét nó | 1 | SeaweedFS và ClamAV, điều khiển bởi `cap-process` |
| Đăng nhập, định tuyến, GraphQL API, workflow engine | 1 | Keycloak, APISIX, Hasura, Kestra |

Một ứng dụng kiểu mua hàng thứ hai sẽ tái sử dụng mọi dòng Tier 1 và Tier 2,
chỉ viết gói riêng của ứng dụng đó.

## Những đảm bảo bạn nhận được {#what-guarantees-you-get}

- Việc thêm một ứng dụng sử dụng các năng lực hiện có không cần thay đổi mã,
  build image hoặc khởi động lại dịch vụ ở Tier 1 hoặc Tier 2.
- Một ứng dụng không thể đọc bảng miền của ứng dụng khác hoặc thay thế
  workflow của ứng dụng đó: grant và namespace flow được suy ra từ application id.
- Một ứng dụng không thể được cài đặt với một năng lực chưa bật, và cơ sở dữ
  liệu từ chối tắt năng lực mà ứng dụng đã cài đặt vẫn đang sử dụng, do đó không
  ứng dụng nào chạy ở trạng thái chỉ được nối một nửa.

## Giới hạn {#limits}

- Một hành vi không có năng lực nào cung cấp không thể được thêm từ một gói. Hành
  vi đó cần thay đổi Tier 2 kèm hợp đồng và decision record.
- `cap-work` chưa có dịch vụ riêng. Các workflow effect trong cap-process là
  nơi ghi duy nhất: chúng tạo và đóng work item trong `cap_work.work_items`.
  Người dùng đọc chúng qua Hasura, ví dụ trong danh sách
  [Công việc của tôi](../../tasks/use/my-work.md) của App Shell, dưới các vai trò
  mà `sharedAccess` của ứng dụng đặt tên cho bảng đó;
  một vai trò chỉ xem được item khi vai trò đó có thể đọc bản ghi nguồn của item.
- `cap-data` chỉ là schema cho đến v1.1.0.

## Liên quan {#related}

- [Kiến trúc](index.md) và [Runtime](runtime.md)
- [Các năng lực](../building-blocks/capabilities.md) và
  [Các ứng dụng](../building-blocks/applications.md)
- [Các bảng dùng chung](../../reference/data-contracts/shared-tables.md)
- [Schema manifest](../../reference/manifest/schema.md)
