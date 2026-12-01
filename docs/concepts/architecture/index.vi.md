---
title: Kiến trúc
description: "Cách nền tảng được phân tầng: ranh giới tier, control plane và đường đi yêu cầu runtime."
diataxis: explanation
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Kiến trúc

OpenDX-OS tách biệt hạ tầng dùng chung, các khả năng tái sử dụng và ứng dụng
được khai báo thành ba tier. Control plane cài đặt ứng dụng nằm ngoài đường đi
yêu cầu.

| Trang | Bao quát |
| --- | --- |
| [Ba tier](tiers.md) | Ranh giới tier và sơ đồ thành phần đầy đủ |
| [Control plane](control-plane.md) | Operator, reconcile, nâng cấp, sửa drift và Kubernetes controller |
| [Runtime](runtime.md) | Dịch vụ đường đi yêu cầu, lưu trữ và phân phối sự kiện |

## Tổng quan hệ thống {#system-at-a-glance}

Ba đường đi chạy qua nền tảng. **Control plane** chuyển một gói ứng dụng thành
các bảng, quyền, luồng và một hàng registry đã công bố (mục nhập ứng dụng trong
`core.apps`, mà các dịch vụ runtime đọc). **Đường đi yêu cầu** phục vụ người dùng
từ cấu hình đã công bố đó. **Đường đi sự kiện** chuyển các thay đổi đã commit đến
workflow sau khi yêu cầu đã trả về. Các mũi tên chấm là lời gọi model; chúng chỉ
rời nền tảng qua Model Gateway trong `cap-ai`.

```mermaid
flowchart LR
    subgraph CP["Control plane (out of band)"]
        PKG["apps/&lt;app&gt;/<br/>manifest.yaml, workflows/, knowledge/"]
        OP["dxos-operator / dxos-controller"]
    end

    subgraph RP["Request path"]
        UI["workspace-ui"]
        GW["APISIX"]
        HASURA["Hasura"]
        AUTHZ["dxos-authz"]
        PROC["cap-process"]
        HR["cap-hr"]
        AI["cap-ai"]
    end

    subgraph BG["Background work"]
        KESTRA["Kestra"]
        WORKER["cap-ai-worker"]
        SCAN["ClamAV"]
    end

    subgraph DATA["State"]
        PG[("PostgreSQL<br/>core.*, domain.*, cap_*,<br/>outbox, PGMQ, pgvector")]
        S3[("SeaweedFS")]
    end

    KC["Keycloak"]
    MP["Model providers<br/>(optional)"]

    PKG --> OP
    OP -- "DDL, grants, registry" --> PG
    OP -- "metadata" --> HASURA
    OP -- "flows" --> KESTRA

    UI -- "sign-in" --> KC
    UI --> GW
    GW -- "/v1/graphql" --> HASURA
    GW -- "/api/auth/*" --> AUTHZ
    GW -- "/api/cap/process/*" --> PROC
    GW -- "/api/cap/hr/*" --> HR
    GW -- "/api/cap/ai/*" --> AI
    HASURA -- "auth webhook" --> AUTHZ
    AUTHZ & PROC & HR & AI -- "signing keys" --> KC
    AUTHZ -- "core.user_roles" --> PG
    HASURA & PROC & HR & AI --> PG
    PROC --> S3
    PROC -- "scan" --> SCAN
    PROC -- "outbox delivery" --> KESTRA
    KESTRA -- "effect callback,<br/>workflow credential" --> PROC
    AI -- "tasks (PGMQ)" --> WORKER
    WORKER --> PG
    AI & WORKER -.-> MP
```

| Thành phần | Tier | Vai trò |
| --- | --- | --- |
| Keycloak | 1 | Identity provider: đăng nhập và access token OpenID Connect chỉ mang danh tính |
| APISIX | 1 | API gateway: định tuyến, giới hạn kích thước và tần suất yêu cầu, và loại bỏ header danh tính mà khách không được đặt; không xác thực token |
| Hasura | 1 | GraphQL API trên PostgreSQL thực thi quyền bảng, hàng và cột theo vai trò |
| `dxos-authz` | 1 | Phân giải vai trò thực thi của người gọi (vai trò duy nhất của một yêu cầu) từ `core.user_roles` cho Hasura và App Shell, đồng thời cấp và thu hồi vai trò |
| PostgreSQL | 1 | Mọi trạng thái: registry ứng dụng, bản ghi, kiểm toán, outbox và schema khả năng; với Intelligence còn có hàng đợi PGMQ và pgvector index |
| Kestra | 1 | Workflow engine chạy các luồng ứng dụng mà Operator triển khai |
| SeaweedFS | 1 | Object storage tương thích S3 cho tệp được tải lên |
| ClamAV | 1 | Trình quét virus mà mọi tệp tải lên đều phải qua trước khi sử dụng |
| `cap-process` | 2 | Lệnh, tệp, lịch sử bản ghi, phân phối sự kiện và hiệu ứng workflow |
| `cap-hr` | 2 | Bộ phận và nhân viên, mà phạm vi `department` đọc |
| `cap-work` | 2 | Mục công việc: bảng do `cap-process` ghi và Hasura phục vụ; không có dịch vụ riêng |
| `cap-ai`, `cap-ai-worker` | 2 | Lập chỉ mục tri thức, tìm kiếm và Assistant tùy chọn; mọi lần gọi model đều đi qua Model Gateway |
| `workspace-ui` | 2 | App Shell, hiển thị từng ứng dụng từ manifest đã công bố |
| `dxos-operator`, `dxos-controller` | Control plane, ngoài các tier | Cài đặt, nâng cấp và sửa ứng dụng từ gói của chúng |

Operator ghi; các dịch vụ runtime đọc những gì Operator đã công bố. Không dịch
vụ nào trên đường đi yêu cầu gọi Operator, nên khi Operator dừng, việc cài đặt
và nâng cấp mới cũng dừng nhưng các ứng dụng đã ở trạng thái `Ready` không bị
ảnh hưởng. `Ready` là trạng thái registry của ứng dụng có phiên bản đã công bố
và được các dịch vụ runtime phục vụ.

## Luồng của một yêu cầu {#how-one-request-flows}

Một quản lý mua sắm phê duyệt một yêu cầu đã gửi. App Shell đã giữ access token
Keycloak và `version` hiện tại của bản ghi.

```mermaid
sequenceDiagram
    autonumber
    participant UI as workspace-ui
    participant GW as APISIX
    participant P as cap-process
    participant DB as PostgreSQL
    participant K as Kestra

    UI->>GW: POST /api/cap/process/commands/procurement/approve<br/>Bearer token, X-Hasura-Role, Idempotency-Key
    GW->>P: forward (rate limited, X-Hasura-User-Id stripped)
    P->>P: verify token (Keycloak keys), check role in core.user_roles
    P->>DB: BEGIN, lock record, check scope, filter, receipt, version, state, files
    P->>DB: UPDATE status (triggers: version + 1, audit row)
    P->>DB: INSERT outbox event and command receipt, COMMIT
    P-->>UI: 200 {entity_id, status, version, executed_at}
    Note over P,K: later, outside the request
    P->>K: deliver command.committed to the recorded flow webhook
    K->>P: POST effects/work-item {event_id, step_name: close_review}<br/>workflow service credential
    P->>DB: close the review work item in cap_work.work_items, once per event and step
```

1. **Cổng.** APISIX định tuyến `/api/cap/process/*` tới `cap-process`, áp dụng
   giới hạn tần suất theo địa chỉ và loại bỏ `X-Hasura-User-Id` cùng
   `X-Hasura-Admin-Secret` để khách hàng không thể tự nhận danh tính qua header.
   Cổng không xác thực token; từng dịch vụ phía sau cổng thực hiện việc đó.
2. **Danh tính và vai trò.** `cap-process` xác minh chữ ký token bằng khóa công
   khai của Keycloak. Token chỉ mang danh tính. Vai trò thực thi đến từ header
   `X-Hasura-Role`, header này giữ tên của Hasura vì các yêu cầu GraphQL dùng
   cùng header, và chỉ được chấp nhận khi `core.user_roles` hiện cấp vai trò đó.
3. **Lệnh.** `cap-process` tải định nghĩa `Ready` của ứng dụng từ `core.apps`.
   Sau đó, nó chạy các kiểm tra bản ghi và ghi trong một giao dịch: phạm vi của
   bản ghi (vai trò được phép truy cập những bản ghi nào), bộ lọc lệnh, receipt
   đã lưu, phiên bản, trạng thái và tệp đính kèm.
   [Lệnh và trạng thái](../building-blocks/commands-and-states.md) giải thích thứ
   tự các kiểm tra.
4. **Receipt.** Giao dịch lưu một command receipt: phản hồi, khóa theo người gọi,
   bản ghi, lệnh và `Idempotency-Key`. Khi thử lại với cùng key và nội dung, hệ
   thống nhận phản hồi đã lưu sau khi kiểm tra lại quyền truy cập, nên một thử
   lại mạng không bao giờ chạy lệnh hai lần; cùng key nhưng nội dung khác trả về
   `409`.
5. **Sự kiện.** Cùng giao dịch ghi một sự kiện vào outbox
   (`core.outbox_events`), nên sự kiện tồn tại ngay khi thay đổi tồn tại. Một
   publisher nền tảng giao nó tới luồng mà Operator đã triển khai, và luồng gọi
   lại để thực hiện hiệu ứng. Callback xác thực bằng workflow service credential,
   một shared secret chỉ được cấu hình cho `cap-process` và Kestra; sau đó
   `cap-process` thực thi dưới vai trò tài khoản dịch vụ workflow
   (`role_workflow`) và chỉ chạy các hiệu ứng mà ứng dụng khai báo. Mỗi bước
   chạy tối đa một lần cho mỗi sự kiện. Cổng trả về `404` ở route hiệu ứng, nên
   chỉ các dịch vụ bên trong mạng mới truy cập được route đó. Xem
   [Workflow và sự kiện](../building-blocks/workflows-and-events.md).

### Đọc và chỉnh sửa qua GraphQL {#reads-and-edits-through-graphql}

Một lần đọc đi theo một đường khác. App Shell truy vấn `/v1/graphql`; Hasura hỏi
`dxos-authz`, auth webhook của nó, về vai trò thực thi của người gọi, rồi áp dụng
quyền hàng và cột của vai trò đó trong PostgreSQL.

GraphQL cũng cho phép chỉnh sửa, nhưng không cho phép thay đổi trạng thái. Qua
Hasura, một vai trò có thể tạo bản ghi, chỉnh sửa các cột nghiệp vụ khi bản ghi
ở trạng thái có thể chỉnh sửa như `DRAFT`, và thêm hoặc xóa các hàng con, mỗi
thao tác chỉ trong giới hạn quy tắc manifest cho phép. Không vai trò nào có thể
ghi `status`, `version`, `created_by`, `org_unit_id` hoặc các timestamp, nên mọi
thay đổi trạng thái luôn đi qua lệnh `cap-process`. Một chỉnh sửa GraphQL đi qua
cùng trigger cơ sở dữ liệu như lệnh: trigger ghi chủ sở hữu và bộ phận, tăng
phiên bản và ghi hàng kiểm toán. Nó không so sánh phiên bản mong đợi, không ghi
outbox event và không lưu receipt, nên một chỉnh sửa không khởi động workflow và
chỉnh sửa được thử lại lại được áp dụng. UI không bao giờ là cơ quan có thẩm quyền
trên hai đường đi này. Xem
[Lệnh và trạng thái](../building-blocks/commands-and-states.md#two-ways-to-write-a-record).

## Ranh giới kiến trúc {#architecture-boundaries}

- **Tier 1** cung cấp hạ tầng dùng chung trong `platform/`. Mọi ứng dụng dùng
  chung PostgreSQL, Hasura, Keycloak, `dxos-authz`, APISIX, Kestra, object
  storage và scanning.
- **Tier 2** cung cấp các khả năng tái sử dụng trong `capabilities/`, được nhóm
  thành H-P-D-I (Human, Process, Data, Intelligence), và App Shell dựa trên
  schema trong `workspace-ui/`.
- **Tier 3** đóng gói các khai báo miền trong
  `apps/<app>/manifest.yaml`, `workflows/*.yaml` (Kestra flows) và
  `knowledge/*.md`; không có backend riêng cho từng ứng dụng.
- Go `operator/` là control plane. Nó không thuộc tier nào và nằm ngoài đường
  đi yêu cầu đồng bộ: công cụ dòng lệnh `dxos-operator`, cùng một reconcile loop
  trong Docker Compose stack áp dụng các gói trong `apps/` và sửa drift (sự khác
  biệt giữa gói và nội dung đã cài đặt), cùng Kubernetes controller
  `dxos-controller`. Các ứng dụng đang chạy tiếp tục phục vụ khi operator dừng.
- Thêm một ứng dụng dùng các khả năng được hỗ trợ sẽ thay đổi gói và cấu hình đã
  công bố của ứng dụng. Một khả năng mới có thể cần mở rộng Tier 2 kèm thay đổi
  hợp đồng rõ ràng.
- Mã runtime dùng chung, cấu hình và DDL khởi tạo dùng các manifest identifier
  thay vì rẽ nhánh theo tên ứng dụng. Tên miền trong ví dụ, fixture và bài kiểm
  tra không được trở thành danh sách ứng dụng runtime;
  `make check-architecture` kiểm tra mã Tier 1 và Tier 2 cho điều này.
- Operator tạo DDL bảng miền từ manifest. Bootstrap tạo các cấu trúc dùng chung
  và lưu trữ khả năng được bật.

## Những gì bảo đảm {#what-guarantees-you-get}

- Thay đổi trạng thái đã commit, hàng kiểm toán, outbox event và command receipt
  tồn tại cùng nhau hoặc không tồn tại.
- Dịch vụ runtime chỉ đọc cấu hình đã công bố, nên một lượt cài đặt hoặc nâng cấp
  thất bại không thay đổi nội dung người dùng được phục vụ.
- Backend phân quyền mọi lần đọc và ghi theo vai trò mà `core.user_roles` cấp:
  Hasura qua `dxos-authz` cho GraphQL, và `cap-process`, `cap-hr` cùng `cap-ai`
  cho các route của riêng chúng. Mỗi dịch vụ xác minh token tự mình.
  `dxos-authz`, `cap-process` và `cap-hr` tái sử dụng quyền của người dùng tối đa
  `ROLE_CACHE_TTL` (mặc định 5 giây, tối đa 1 phút); `dxos-authz` xóa cache này
  khi vai trò thay đổi qua nó. `cap-ai` kiểm tra `core.user_roles` ở mọi yêu cầu.

## Hành vi khi lỗi {#failure-behavior}

Công việc phải tồn tại sau yêu cầu, chẳng hạn sự kiện, quét tệp và tác vụ lập
chỉ mục, chờ trong PostgreSQL, và mọi ghi nhận được commit toàn bộ hoặc không
gì. Vì vậy, một dịch vụ dừng chỉ làm trễ hoặc từ chối công việc; nó không làm
mất công việc hay ghi một phần công việc.

| Không khả dụng | Điều xảy ra |
| --- | --- |
| Operator | Không có lượt cài đặt, nâng cấp hoặc sửa drift mới. Các ứng dụng đã `Ready` tiếp tục phục vụ. |
| Keycloak | Không ai có thể đăng nhập hoặc làm mới token. Các dịch vụ tiếp tục xác minh token đã phát hành bằng khóa ký lần cuối đã tải, tối đa một giờ, rồi từ chối mọi token sau thời điểm đó. |
| `dxos-authz` | Hasura từ chối yêu cầu GraphQL vì auth webhook của nó đóng khi lỗi. App Shell không thể tải phiên, và vai trò không thể được cấp hoặc thu hồi. `cap-process`, `cap-hr` và `cap-ai` tự đọc `core.user_roles`, nên route của chúng không phụ thuộc vào thành phần này. |
| Hasura | Đọc và chỉnh sửa GraphQL thất bại, nên App Shell không thể liệt kê hoặc mở bản ghi. Lệnh đi qua `cap-process` và không dùng Hasura. |
| PostgreSQL | Mọi yêu cầu thất bại; kiểm tra vai trò đóng khi lỗi. Giao dịch chỉ commit toàn bộ hoặc không gì cả, và vòng lặp nền tiếp tục từ trạng thái đã lưu. Compose stack chạy một instance PostgreSQL. |
| Kestra | Lệnh vẫn thành công. Sự kiện của chúng chờ trong outbox và được phân phối với backoff khi Kestra trở lại; hiệu ứng workflow trễ chứ không bị mất. |
| ClamAV | Tệp mới giữ trạng thái `QUARANTINED`. Lệnh yêu cầu tệp đính kèm `CLEAN` trả về `422` cho đến khi quét hoàn tất, nên không thể gửi yêu cầu mua sắm kèm báo giá mới cho đến lúc đó. |
| `cap-process` | Lệnh, tải lên và tải xuống tệp, lịch sử bản ghi và phân phối sự kiện dừng. Đọc GraphQL và chỉnh sửa nháp tiếp tục, và sự kiện đã commit chờ trong outbox. |
| `cap-hr` | Không thể thay đổi bộ phận và nhân viên. Đọc theo phạm vi bộ phận tiếp tục vì Hasura và `cap-process` đọc bảng nhân viên trong cơ sở dữ liệu. |
| `cap-ai` hoặc `cap-ai-worker` | Thư viện, tìm kiếm và Assistant không khả dụng, và tác vụ lập chỉ mục chờ trong hàng đợi. Ứng dụng, lệnh, tệp và workflow không bị ảnh hưởng. |
| Một model provider | Lời gọi kết thúc với kết quả đã ghi và không được gửi lại nếu nó có thể đã đến provider. Tìm kiếm giữ thứ hạng từ vựng, câu trả lời ứng dụng trả về kết quả tìm kiếm được phân quyền nhưng không có văn bản tạo sinh, và một lượt Assistant kết thúc ở trạng thái không khả dụng. Không thử model khác. |

[Runtime](runtime.md#example-procurement-while-kestra-is-down) theo dõi một sự
cố qua, và
[Model và gateway](../intelligence/models-and-gateway.md#uncertain-operations-are-never-replayed)
giải thích kết quả của lời gọi model.

## Giới hạn {#limits}

- Hiệu ứng workflow chạy sau khi lệnh trả về. Người dùng có thể thấy trạng thái
  mới trước khi work item của workflow tồn tại hoặc đóng.
- Cổng định tuyến và giới hạn tần suất; nó không xác thực. Kiểm tra token nằm
  trong từng dịch vụ, nên một route mới cần một dịch vụ xác minh token.
- Mọi thành phần chạy như một instance duy nhất, không có failover. Phục hồi có
  nghĩa là khôi phục từ bản sao lưu.
  [Tính sẵn sàng và mở rộng quy mô](../../tasks/operate/production-checklist.md#availability-and-scaling)
  nêu chi tiết.

### Chưa được triển khai {#not-yet-implemented}

Các phần này được lên kế hoạch hoặc được yêu cầu nhưng chưa tồn tại trong mã
ngày hôm nay. Các trang khác liên kết đến đây thay vì lặp lại danh sách.

- Dịch vụ `cap-data`, dành cho OT (equipment telemetry), export và business
  intelligence. `ENABLED_CAPABILITIES` liệt kê `cap-data` và cơ sở dữ liệu tạo
  schema của nó, nhưng dịch vụ không chạy.
  [roadmap](https://github.com/nguyentin05/opendx-os/blob/main/ROADMAP.md)
  lên kế hoạch cho v1.1.0, bản phát hành sau v1.0.0.
- Audit checkpoint có chữ ký bên ngoài PostgreSQL. Audit chain chỉ neo trong cơ
  sở dữ liệu
  ([audit](../../reference/data-contracts/writes-and-versions.md#version-command-audit-and-retry)).
- High availability: replica, failover hoặc sao chép cơ sở dữ liệu.
- Separation of duties qua hai bước. Một record filter không thể yêu cầu hai
  người khác nhau cho hai bước của quy trình
  ([security limits](../security/index.md#limits)).
- Một đường nâng cấp được ghi chép cho chính nền tảng trên Docker Compose.
  Operator nâng cấp gói ứng dụng, không nâng cấp các dịch vụ nền tảng.

## Thay đổi quyết định và hợp đồng {#decisions-and-contract-changes}

[ADRs](../../adr/index.md) ghi lại các quyết định đã được chấp nhận và lý do;
trang index tóm tắt từng quyết định.
[data contracts](../../reference/data-contracts/index.md) và
[manifest reference](../../reference/manifest/index.md) mô tả cách các quyết định
áp dụng hiện nay.

Với một thay đổi đề xuất, hãy xác định các quyết định đã chấp nhận liên quan,
cùng hợp đồng, producer, consumer, ví dụ và data migration bị ảnh hưởng. Khi
thay đổi một quyết định đã chấp nhận, ghi lại thay thế trong một ADR có nêu rõ
rằng nó supersedes quyết định cũ. Cập nhật các hợp đồng hiện tại và consumer bị
ảnh hưởng trong phạm vi, đồng thời ghi công việc đang chờ nếu việc triển khai
được tách riêng. Một ngày mới hơn hoặc mã khác biệt một mình không làm thay đổi
tiêu chuẩn đã chấp nhận. Nêu rõ các nguồn xung đột và giải quyết chúng theo yêu
cầu đã thống nhất; chỉ hỏi khi lựa chọn sản phẩm hoặc kiến trúc vẫn chưa được
giao.

## Liên quan {#related}

- [Ba tier](tiers.md), [Control plane](control-plane.md) và [Runtime](runtime.md)
- [Khối xây dựng](../building-blocks/index.md)
- [Capability routes](../../reference/api/capability-routes.md) và
  [runtime rules](../../reference/runtime-rules.md)
- [Cài đặt bằng Compose](../../tasks/operate/install-compose.md)
- [Rà soát kiến trúc](../../contribute/verification.md#architecture-review)
