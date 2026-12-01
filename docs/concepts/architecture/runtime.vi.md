---
title: Thời gian chạy
description: Các dịch vụ của request path, khả dụng của năng lực, lưu trữ và phân phối sự kiện.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Thời gian chạy

Các runtime service phục vụ request từ cấu hình đã công bố. Chúng đọc các định
nghĩa `Ready` trong `core.apps`, không bao giờ gọi Operator cho từng request và
tiếp tục phục vụ khi Operator dừng. Các công việc phải tồn tại lâu hơn một
request, chẳng hạn như phân phối sự kiện và quét tệp, chạy trong vòng lặp nền
giữ trạng thái của chúng trong PostgreSQL.

| Khu vực | Trách nhiệm | Trạng thái |
| --- | --- | --- |
| Keycloak | Đăng nhập OIDC; token chỉ mang identity | Đã triển khai |
| APISIX | Định tuyến `/v1/graphql`, `/api/auth/*`, `/api/cap/{process,hr,ai}/*` và realm `dxos`; đóng internal effect route; giới hạn tỷ lệ theo địa chỉ client, thời gian connect ngắn; `/v1/graphql` giới hạn kích thước request và selections | Đã triển khai |
| `dxos-authz` | Giải quyết acting role từ `core.user_roles` cho Hasura (auth webhook) và UI; platform operator gán vai trò | Đã triển khai |
| PostgreSQL và Hasura | Dữ liệu giao dịch và CRUD được lọc theo role, row và column; các role phục vụ request có giới hạn thời gian truy vấn | Đã triển khai; pgvector và PGMQ với Compose overlay dành cho AI |
| Kestra | Workflow ứng dụng được cấp dữ liệu từ cap-process outbox | Đã triển khai |
| SeaweedFS và ClamAV | File object, quarantine và scanning | Đã triển khai |
| `dxos-operator` | Manifest lifecycle (DDL, trigger, Hasura metadata, role, flow và registry publication) | Đã triển khai (công cụ dòng lệnh và Compose reconcile loop) |
| `dxos-controller` | Cùng lifecycle cho tài nguyên `DXApplication` trên Kubernetes | Đã triển khai |
| `cap-hr` | Phòng ban và nhân viên cho phạm vi `department` | Đã triển khai |
| `cap-process` | Command, validation, file, lịch sử bản ghi và phân phối sự kiện | Đã triển khai |
| `cap-ai`, `cap-ai-worker` | Ingest knowledge qua Docling với English và Vietnamese OCR, tìm kiếm theo role kèm trích dẫn, personal library và Assistant | Đã triển khai trong Compose overlay `compose.rag.yaml` |
| `cap-data` | Kiểm tra và khử trùng OT, reconciled export, BI và lineage | Được lên kế hoạch cho v1.1.0, bản phát hành sau v1.0.0 (#111) |
| `workspace-ui` | Điều hướng dựa trên registry, danh sách, form, chi tiết bản ghi, hộp thư đến, Công việc của tôi, trang kiến thức và Assistant | Đã triển khai; không có chế độ xem Kanban, Calendar hoặc OT/BI |
| Audit checkpoint store | Signed audit checkpoint bên ngoài PostgreSQL | Chưa triển khai |

Các manifest dependency và cấu hình deployment ghi lại các phiên bản công nghệ
thực tế.

## Request path và các vòng lặp nền {#request-path-and-background-loops}

```mermaid
flowchart LR
    UI["workspace-ui"] --> GW["APISIX"]
    GW -- "/v1/graphql" --> H["Hasura"]
    H -. "auth webhook" .-> AZ["dxos-authz"]
    GW -- "/api/cap/process/*" --> P["cap-process<br/>HTTP handlers"]
    H --> PG[("PostgreSQL")]
    P --> PG

    subgraph LOOPS["cap-process background loops"]
        PUB["outbox publisher<br/>every 1 s, 50 events"]
        RED["missing-effect check<br/>every 30 s, 50 events"]
        SCAN["file scanner<br/>every 1 s, 50 files"]
    end

    PG --> PUB --> K["Kestra"]
    PG --> RED --> PG
    PG --> SCAN --> CL["ClamAV"]
    SCAN --> S3[("SeaweedFS")]
    K -- "effects (inside the network)" --> P
```

Các vòng lặp claim work bằng `FOR UPDATE SKIP LOCKED` và giữ lease, attempt
count và next-attempt time trong cơ sở dữ liệu. Nhiều replica của cap-process
có thể chạy chúng cùng lúc, và một lần khởi động lại tiếp tục từ nơi replica
trước đã dừng.

## Giới hạn gateway và cơ sở dữ liệu {#gateway-and-database-limits}

GraphQL route chấp nhận tối đa 256 KiB và 100 selection set cho mỗi request,
1.200 request mỗi phút cho mỗi địa chỉ client, và từ chối request body là
JSON-array; [gateway limits](../../tasks/operate/install-compose.md#gateway-limits-and-timeouts)
liệt kê mọi route. Các database role phục vụ request có statement timeout
10 giây. Hasura, cap-process, authz và cap-hr cũng có idle-in-transaction timeout
30 giây. Ingestion nền, Model Gateway, Kestra, cùng các role migration và test
không áp dụng giới hạn vì chúng chạy các thao tác lâu hơn. Trên một cài đặt hiện
có, hãy áp dụng
`0006_runtime_statement_limits.sql` bằng
`scripts/migrate-core.sh --database-url-env DATABASE_URL --through 0006`
và khởi động lại các dịch vụ để các connection mới nhận các thiết lập.

## Khả dụng của năng lực {#capability-availability}

Mỗi năng lực cung cấp health và registry metadata. Runtime service chỉ tải định
nghĩa của một ứng dụng khi ứng dụng đó ở trạng thái `Ready` và mọi năng lực ứng
dụng khai báo đều được bật; nếu không, ứng dụng không khả dụng (command trả về
404), chứ không được phục vụ một phần. Cơ sở dữ liệu từ chối tắt một năng lực
mà ứng dụng đã cài đặt vẫn đang sử dụng. Khi một capability service dừng, các
tính năng phụ thuộc vào nó thất bại kèm lý do, trong khi các tính năng độc lập
vẫn hoạt động. Backend kiểm tra khả dụng và quyền; UI không bao giờ là cơ quan
có thẩm quyền.

## Sự kiện và workflow {#events-and-workflows}

Một state change ghi record, audit row, durable outbox event và idempotency
receipt trong cùng một transaction. Workflow ứng dụng là các Kestra flow do
Operator triển khai. cap-process định tuyến một event đến flow được ghi trong
`core.app_workflows`; destination không bao giờ được lấy từ event hoặc caller.

Việc phân phối có thể lặp lại. Mọi business effect phải chịu được retry, và một
workflow step chạy tối đa một lần cho mỗi event. Gateway trả
`404` trên effect route (`/api/cap/process/effects/*`), nên chỉ Kestra, ở bên
trong network và nắm workflow service credential, mới có thể gọi route đó.
[Workflow và sự kiện](../building-blocks/workflows-and-events.md) giải thích
chu kỳ phân phối; [triển khai workflow và sự kiện](../../reference/api/events.md)
là hợp đồng.

## Lưu trữ và export {#storage-and-export}

Tệp mới bắt đầu ở trạng thái `QUARANTINED`; chỉ scanning service mới chuyển
chúng sang `CLEAN` hoặc `INFECTED`. Downloads và command dùng tệp kiểm tra quyền
của caller và trạng thái `CLEAN`. [Tệp](../building-blocks/files.md) giải thích
vòng đời. BI export (v1.1.0) được lên kế hoạch chỉ export terminal record và
chỉ đọc published batch, với lineage bảo toàn toàn bộ tập nguồn đứng sau mỗi
aggregate.

Xem [tệp, OT và BI](../../reference/data-contracts/files-ot-bi.md).

## Ví dụ: procurement khi Kestra dừng {#example-procurement-while-kestra-is-down}

Kestra dừng khi một requester gửi một procurement request. Command vẫn thành
công. Request ở trạng thái `SUBMITTED` với audit row và outbox event đã được
commit, và manager nhìn thấy request trong hộp thư đến qua Hasura. Publisher
không thể kết nối đến webhook và giữ event ở trạng thái `pending`, retry với
backoff nhân đôi từ 2 giây đến khoảng 17 phút. Khi Kestra trở lại, lượt thử tiếp
theo phân phối event và flow mở review work item. Không request nào bị mất và
không work item nào được tạo hai lần.

## Những đảm bảo bạn nhận được {#what-guarantees-you-get}

- Ứng dụng đang chạy tiếp tục phục vụ read và command khi Operator dừng.
- Một command đã commit không bao giờ bị mất vì một downstream service dừng;
  event của nó chờ trong outbox.
- Backend ủy quyền mọi request theo role hiện được cấp, với thời gian truy vấn
  có giới hạn trên các database role phục vụ request.

## Giới hạn {#limits}

- Workflow effect nhất quán cuối cùng với command; độ trễ tăng theo outage gây
  ra nó.
- cap-process và cap-hr lưu cache role grant ngắn hạn (`ROLE_CACHE_TTL`, mặc
  định 5 giây, tối đa 1 phút), nên vai trò bị thu hồi vẫn có thể hành động trong
  khoảng thời gian đó.
- `cap-data` cùng các route OT, export và BI không hoạt động.
- Audit checkpoint không được neo bên ngoài PostgreSQL.

## Liên quan {#related}

- [Kiến trúc](index.md) và [Ba cấp](tiers.md)
- [Capability routes](../../reference/api/capability-routes.md) và
  [runtime rules](../../reference/runtime-rules.md)
- [Cấu hình](../../reference/configuration.md)
- [Cài đặt bằng Compose](../../tasks/operate/install-compose.md),
  [Observability](../../tasks/operate/observability.md) và
  [Xử lý sự cố](../../tasks/operate/troubleshooting.md)
