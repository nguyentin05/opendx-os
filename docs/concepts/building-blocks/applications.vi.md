---
title: Ứng dụng
description: Ứng dụng là một gói khai báo được Operator cài đặt, không phải một dịch vụ.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Ứng dụng

Ứng dụng là một **gói khai báo**. Nó mô tả dữ liệu, quyền, lệnh, màn hình và
các workflow tùy chọn; nền tảng tạo và phục vụ chúng. Không có dịch vụ,
container hoặc cơ sở dữ liệu riêng cho từng ứng dụng, và logic nghiệp vụ được
giữ trong các khai báo
([ADR 0006](../../adr/0006-where-application-business-logic-lives.md)).

```text
apps/<app>/
├── manifest.yaml          # required
├── workflows/<flow>.yaml  # optional Kestra flows named in spec.workflows
└── knowledge/*.md|*.pdf   # optional sources named in spec.knowledge
```

## Từ gói đến ứng dụng đang chạy {#from-package-to-running-application}

```mermaid
flowchart LR
    M["manifest.yaml"] --> OP["Operator"]
    W["workflows/*.yaml"] --> OP
    KN["knowledge/*"] --> OP
    OP --> T["domain.* tables<br/>triggers, grants"]
    OP --> H["Hasura permissions<br/>per role, row, column"]
    OP --> F["Kestra flows<br/>dxos.apps.&lt;app_id&gt;"]
    OP --> R["core.apps (Ready)<br/>roles, capabilities"]
    R --> UI["App Shell screens"]
    R --> P["cap-process commands,<br/>files, effects"]
```

Operator tạo mọi thứ ở phía bên phải từ gói. App Shell và cap-process đọc bản
ghi `core.apps` đã công bố và hành động trên đó; cả hai đều không nhận biết
bất kỳ ứng dụng nào theo tên.

## Những gì gói khai báo {#what-the-package-declares}

| Phần | Khai báo |
| --- | --- |
| `metadata` | `name` (`app_id`), `displayName`, `version` |
| `spec.capabilities` | Các capability Tier 2 mà ứng dụng sử dụng; `cap-process` là bắt buộc |
| `spec.roles` | Các vai trò do ứng dụng sở hữu, mỗi vai trò có mô tả hiển thị trong UI |
| `spec.tables` | Bảng miền, cột, khóa ngoại, quy tắc truy cập, state machine, attachment và metadata `ui` |
| `spec.sharedAccess` | Quyền truy cập chỉ đọc đối với một catalog đóng các bảng dùng chung |
| `spec.workflows` | Flow Kestra, sự kiện kích hoạt chúng và các effect mà chúng có thể yêu cầu |
| `spec.knowledge` | Chính sách tri thức tùy chọn: vai trò đọc và quản lý thư viện của ứng dụng, cùng công tắc thư viện cá nhân |

[Tham chiếu manifest](../../reference/manifest/index.md) là hợp đồng chính xác.
[Hướng dẫn ứng dụng đầu tiên](../../tutorials/first-application.md) xây dựng
một ứng dụng từng bước.

## Bảng, lệnh và màn hình {#tables-commands-and-screens}

Ứng dụng có thể không khai báo bảng nào (gói chỉ có tri thức như
`apps/personal-library`) hoặc khai báo nhiều bảng
([ADR 0008](../../adr/0008-an-application-declares-several-tables.md)). Một
bảng được khai báo thuộc một trong ba loại:

- **Process**: một state machine với các lệnh như `submit` hoặc `approve`.
  Các lệnh mang expected version, xác thực payload và ghi một dòng audit cùng
  một outbox event trong cùng một transaction
  ([Lệnh và trạng thái](commands-and-states.md)).
- **Plain**: các bản ghi không có state machine, chẳng hạn danh sách nhà cung cấp.
- **Child**: các dòng thuộc về một bản ghi cha, chẳng hạn các dòng của một
  yêu cầu. Chúng chỉ có thể chỉnh sửa trong khi bản ghi cha còn ở trạng thái
  cho phép chỉnh sửa, và mỗi thay đổi làm tăng version của bản ghi cha.

App Shell đọc manifest đã công bố và render các màn hình: danh sách, form,
trang chi tiết, một nút cho mỗi lệnh, lưới dòng con và lịch sử bản ghi. UI
không chứa code dành riêng cho ứng dụng. Do đó, việc thêm một ứng dụng không
cần build UI hoặc triển khai.

Các quy tắc truy cập quyết định mỗi vai trò có thể đọc hoặc ghi gì và ở phạm vi
nào: `own`, `department` hoặc `organization`, kèm một `recordFilter` tùy chọn.
Backend thực thi các quy tắc này; UI chỉ ẩn những gì người gọi không thể sử dụng.

## Vòng đời {#lifecycle}

1. **Xác thực và lập kế hoạch.** `dxos-operator validate` kiểm tra manifest và
   `dxos-operator plan` in DDL cùng quyền Hasura mà không thay đổi bất kỳ dữ
   liệu nào.
2. **Cài đặt.** Operator tạo bảng, trigger, quyền và vai trò, triển khai
   workflow và ghi một dòng `Ready` trong `core.apps`. Sau khi schema và metadata
   thành công, Operator ghi các bản ghi registry trong một transaction.
3. **Nâng cấp.** Chỉnh sửa gói sẽ nâng cấp ứng dụng. Operator hội tụ các bảng
   đã thêm, cột nullable và state, đồng thời từ chối thay đổi mang tính phá
   hủy hoặc không tương thích. Một lần nâng cấp thất bại sẽ để phiên bản trước
   đó tiếp tục phục vụ.
4. **Gỡ cài đặt.** Gỡ gói làm ứng dụng chuyển sang trạng thái `Removed`, gỡ
   quyền và flow, và thu hồi tri thức của ứng dụng. Bảng miền, dữ liệu và vai
   trò vẫn được giữ lại.

[Control plane](../architecture/control-plane.md) giải thích cách một lần apply
chạy, còn [tham chiếu vòng đời](../../reference/manifest/lifecycle.md) liệt kê
các trạng thái và điều kiện từ chối chính xác.

## Ví dụ cụ thể {#a-worked-example}

`apps/procurement` là mẫu đầy đủ nhất. Manifest của nó khai báo:

- ba vai trò: requester, manager và finance;
- `domain.procurement_requests`, một bảng process với các trạng thái
  `DRAFT → SUBMITTED → BUDGET_REVIEW → APPROVED` và các trạng thái kết thúc
  `REJECTED` và `CANCELLED`. Không ai được phép phê duyệt chính yêu cầu của
  mình, và một lần từ chối phải nêu lý do;
- `domain.procurement_vendors`, một bảng plain do finance duy trì và mọi vai
  trò đều đọc;
- `domain.procurement_items`, một bảng child chứa các dòng hàng;
- `quote_file_id`, một attachment phải được quét xác nhận sạch trước các lệnh
  `submit`, `approve` và `approve_budget`
  ([File](files.md));
- `sharedAccess` chỉ đọc đối với tên người dùng, phòng ban, trạng thái quét file
  và work item xem xét;
- một workflow mở một work item xem xét khi `submit` và đóng nó khi `approve`,
  `reject` hoặc `cancel`
  ([Workflow và sự kiện](workflows-and-events.md)).

Ứng dụng sử dụng `cap-process`, `cap-hr` (cho phạm vi `department` của manager)
và `cap-work` (cho các work item xem xét).
[Quickstart](../../get-started/quickstart.md) chạy toàn bộ luồng này từ đầu đến cuối.

## Những bảo đảm bạn nhận được {#what-guarantees-you-get}

- Một ứng dụng luôn ở trạng thái `Ready` trên một phiên bản đã công bố hoàn
  chỉnh hoặc không được phục vụ; không có trạng thái cài đặt dở dang trên
  đường đi xử lý yêu cầu.
- Vai trò, grant và namespace flow của ứng dụng là riêng biệt: ứng dụng không
  thể đọc bảng miền của ứng dụng khác hoặc thay thế flow của ứng dụng khác.
- Dữ liệu của ứng dụng tồn tại sau gỡ cài đặt và các lần nâng cấp thất bại.

## Giới hạn {#limits}

- Ứng dụng không chạy code. Workflow của nó chỉ được sử dụng các tác vụ `If`,
  HTTP request đến các effect của cap-process và `Log`.
- Ứng dụng không sở hữu bảng dùng chung. Nó đọc một catalog đóng của chúng
  thông qua `sharedAccess`.
- Ứng dụng không tự chọn model hoặc provider. Quyền truy cập tri thức và
  phân phối model là quyết định của nền tảng
  ([tri thức và AI](../intelligence/index.md)).
- Các thay đổi cần data migration, chẳng hạn đổi kiểu của một cột, bị từ chối
  thay vì được tự động chuyển đổi.

## Liên quan {#related}

- [Tham chiếu manifest](../../reference/manifest/index.md) và
  [schema manifest](../../reference/manifest/schema.md)
- [Vòng đời manifest](../../reference/manifest/lifecycle.md)
- [Xây ứng dụng đầu tiên](../../tutorials/first-application.md)
- [Nâng cấp ứng dụng](../../tasks/develop/upgrade-an-application.md)
- [Capability](capabilities.md)
