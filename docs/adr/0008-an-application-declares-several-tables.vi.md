---
title: Một ứng dụng khai báo nhiều bảng
description: Các bảng quy trình, bảng thông thường và bảng con thay thế quy tắc chỉ sử dụng một bảng duy nhất.
diataxis: explanation
status: active
last_reviewed: 2026-11-14
source_reviewed: 2026-11-14
---

# ADR 0008: Một ứng dụng khai báo nhiều bảng

- **Trạng thái:** Đã chấp thuận
- **Ngày:** 2026-11-14
- **Thay thế:** Quy tắc "mỗi ứng dụng chỉ có một bảng được cô lập" trong [ADR 0001](0001-three-tier-composable-architecture.md), quyết định 2. Các nội dung còn lại của ADR 0001 vẫn được giữ nguyên.

## Bối cảnh {#context}

ADR 0001 quy định mỗi ứng dụng Tier 3 có một bảng miền nghiệp vụ được cô lập. Manifest cũng tuân theo quy định này: `spec.domainTable` chỉ là một bảng duy nhất, với một `domainAccess`, một `stateMachine` và một `uiSchema`.

Một bảng duy nhất không thể mô tả các chứng từ nghiệp vụ thông thường:

- Một yêu cầu mua hàng có nhiều dòng mặt hàng, một bảng chấm công có nhiều ngày, một hóa đơn có nhiều dòng;
- Một yêu cầu tham chiếu đến nhà cung cấp hoặc tài sản, những đối tượng này cần được chọn từ danh sách do ứng dụng quản lý thay vì nhập dưới dạng văn bản tự do;
- Một ứng dụng thường vận hành hai quy trình có liên quan với nhau, chẳng hạn như phiếu yêu cầu sửa chữa và các yêu cầu phụ tùng được tạo ra từ phiếu đó.

Hiện nay, những trường hợp này được xử lý bằng các cột văn bản tự do, mỗi yêu cầu chỉ có một mặt hàng hoặc bằng cách tách thành nhiều ứng dụng không thể tham chiếu đến dữ liệu của nhau. Trong khi đó, các bảng dùng chung chưa bao giờ giả định mỗi ứng dụng chỉ có một bảng: `core.audit_logs`, `core.outbox_events`, `cap_work.work_items` và các khóa xuất dữ liệu đều xác định một bản ghi bằng `(app_id, entity_type, entity_id)`, đồng thời cap-process đã ghi tên bảng vào `entity_type`.

## Quyết định {#decision}

1. **`spec.tables` thay thế các trường chỉ dành cho một bảng.** `domainTable`, `domainAccess`, `stateMachine`, `attachments` và `uiSchema` được chuyển vào một danh sách các bảng. Mỗi bảng khai báo `name` (`domain.\<identifier>`), `columns`, `foreignKeys`, `access` và có thể khai báo thêm `stateMachine`, `attachments`, `belongsTo` và `ui`. `capabilities`, `roles`, `sharedAccess` và `workflows` vẫn được khai báo ở cấp ứng dụng. Mỗi ứng dụng phải khai báo ít nhất một bảng.

2. **Có ba loại bảng**, được phân biệt dựa trên những thành phần mà chúng khai báo:

   | Loại bảng | Thành phần khai báo | Các cột hệ thống | Hành vi |
   | --- | --- | --- | --- |
   | Bảng quy trình | `stateMachine` | `id`, `created_by`, `org_unit_id` (cap-hr), `status`, `version`, `created_at`, `updated_at` | Chính là loại bảng được quy định trong ADR 0001: nội dung được chỉnh sửa thông qua Hasura trong các trạng thái cho phép chỉnh sửa, còn `status` chỉ được thay đổi thông qua các lệnh của cap-process |
   | Bảng thông thường | Không có `stateMachine` và cũng không có `belongsTo` | Các cột tương tự nhưng không có `status` | Đọc và ghi thông qua Hasura theo các phạm vi truy cập đã khai báo; không có cơ chế kiểm soát trạng thái |
   | Bảng con | `belongsTo: {table, column}` | `id`, `created_by`, `version`, `created_at`, `updated_at` và cột cha được khai báo | Các hàng là một phần của bản ghi cha (quyết định 4) |

3. **Khóa ngoại có thể tham chiếu đến các bảng bên trong cùng ứng dụng.** Một khóa ngoại có thể tham chiếu đến một bảng dùng chung thuộc danh mục đã xác định hoặc một bảng khác trong cùng ứng dụng. Không được tham chiếu đến bảng thuộc ứng dụng khác. Các quan hệ Hasura được tự động tạo cho những khóa này; quyền của chính bảng đích đối với vai trò sẽ quyết định dữ liệu nào có thể được xem thông qua các quan hệ đó.

4. **Một hàng trong bảng con tuân theo bản ghi cha.**
   - Một vai trò có thể đọc một hàng trong bảng con khi một trong các quy tắc `select` trên bảng cha cho phép truy cập bản ghi cha đó. Các quy tắc `select` của bảng con chỉ khai báo vai trò và các cột, không khai báo phạm vi truy cập.
   - Một vai trò có thể thêm, cập nhật hoặc xóa một hàng trong bảng con khi quy tắc `update` trên bảng cha cho phép truy cập bản ghi cha và bản ghi cha đang ở trạng thái cho phép chỉnh sửa (luôn được phép nếu bảng cha là bảng thông thường).
   - Mỗi thay đổi trên bảng con đều làm tăng `version` của bản ghi cha trong cùng một transaction. Vì vậy, một lệnh được gửi với phiên bản đã đọc trước khi thay đổi sẽ bị từ chối (S04).
   - Cột tham chiếu đến bảng cha có ràng buộc NOT NULL và không thể thay đổi: một hàng không thể được chuyển sang bản ghi cha khác.
   - Cả quyền của Hasura và database trigger đều thực thi các quy tắc này.
   - Bảng con không khai báo `stateMachine`, `attachments` hoặc `scope`, và bảng cha của nó không được là một bảng con khác.

5. **Các lệnh vẫn được định danh theo ứng dụng.** Tên lệnh là duy nhất trong phạm vi một ứng dụng. Vì vậy, endpoint `POST /api/cap/process/commands/{app_id}/{command}` không thay đổi và `whenCommands` của workflow vẫn không gây nhập nhằng. `entity_type` trong các bản ghi kiểm toán, sự kiện và work item là tên bảng, giống như cách hệ thống đang thực hiện.

6. **Chỉ các hàng trong bảng con mới có thể bị xóa.** Các bản ghi thuộc bảng quy trình và bảng thông thường không bao giờ bị xóa thông qua nền tảng (sử dụng lệnh `cancel` thay vì xóa). Một hàng trong bảng con có thể bị xóa theo quyết định 4 và thao tác xóa này sẽ được ghi nhận trong hoạt động kiểm toán.

7. **Ứng dụng vẫn khai báo, operator vẫn chịu trách nhiệm tạo các thành phần.** Gói ứng dụng không chứa SQL. Operator tạo tất cả bảng, ràng buộc, trigger, quyền truy cập và quyền của Hasura dựa trên các khai báo, đồng thời đối chiếu từng bảng đang tồn tại với khai báo trước khi áp dụng. Một bảng bị loại khỏi manifest vẫn giữ nguyên dữ liệu nhưng sẽ mất các quyền truy cập.

8. **Không duy trì thêm một cấu trúc manifest thứ hai.** Các trường chỉ dành cho một bảng sẽ bị loại bỏ, không được giữ lại dưới dạng bí danh. Các gói ứng dụng sẽ được chuyển đổi và operator sẽ cài đặt lại chúng. Một hàng `core.apps` được lưu theo cấu trúc cũ sẽ bị các dịch vụ capability từ chối (fail closed) cho đến khi được cài đặt lại.

Không thay đổi: Keycloak và `dxos-authz` ([ADR 0007](0007-keycloak-authenticates-platform-authorizes.md)), các phạm vi `own`, `department` và `organization`, bộ lọc bản ghi, chuỗi kiểm toán, outbox và quy tắc yêu cầu mọi thay đổi trạng thái phải thông qua các lệnh có kiểm tra phiên bản.

### Ví dụ {#example}

```yaml
spec:
  tables:
  - name: domain.procurement_vendors            # bảng thông thường
    columns:
    - {name: name, type: text, nullable: false}
    access:
      select:
      - {role: role_procurement_requester, scope: organization, columns: [id, name]}
      insert:
      - {role: role_procurement_finance, columns: [name]}

  - name: domain.procurement_requests           # bảng quy trình
    columns:
    - {name: vendor_id, type: uuid, nullable: false}
    foreignKeys:
    - {column: vendor_id, references: domain.procurement_vendors}
    access: {select: [...], insert: [...], update: [...]}
    stateMachine: {initial: DRAFT, editableStates: [DRAFT], commands: [...]}

  - name: domain.procurement_items              # bảng con
    belongsTo: {table: domain.procurement_requests, column: request_id}
    columns:
    - {name: item, type: text, nullable: false}
    - {name: quantity, type: "numeric(14,2)", nullable: false, check: quantity > 0}
    access:
      select:
      - {role: role_procurement_requester, columns: [id, request_id, item, quantity]}
      insert:
      - {role: role_procurement_requester, columns: [request_id, item, quantity]}
      delete:
      - {role: role_procurement_requester}
```

## Hệ quả {#consequences}

- Đặc tả hợp đồng manifest, CRD, `contracts/manifest-v1.schema.json`, bộ kiểm tra xác thực và planner của operator, cùng registry, commands, effects và quyền truy cập tệp của cap-process sẽ được thay đổi đồng bộ; các gói ứng dụng và fixtures cũng được chuyển đổi. Đặc tả HTTP của commands và event envelope không thay đổi.
- Hành vi của bảng quy trình được giữ nguyên: một ứng dụng có một bảng quy trình sẽ hoạt động như trước.
- Giao diện người dùng tạo một danh sách và biểu mẫu cho mỗi bảng dựa trên khối `ui` của bảng đó, đồng thời hiển thị các bảng con bên trong bản ghi cha tương ứng.
- Đặc tả hợp đồng dữ liệu ([mục 3](../reference/data-contracts/domain-tables.md) và [mục 7](../reference/manifest/schema.md)) sẽ được viết lại cùng với quá trình triển khai.

Những nội dung chưa được quyết định trong ADR này và chưa được hỗ trợ cho đến khi có quyết định chính thức:

- Bảng con của bảng con;
- Các cột được tính toán, chẳng hạn như tổng giá trị yêu cầu được tính từ các dòng mặt hàng;
- Điều kiện tiên quyết của lệnh trên các hàng con, chẳng hạn như "phải có ít nhất một dòng mặt hàng";
- Tệp đính kèm trên bảng thông thường hoặc bảng con;
- Tham chiếu giữa các ứng dụng ([ADR 0002](0002-semantic-schema-governance-and-cross-app-data-sync.md) vẫn là quy tắc áp dụng cho các khái niệm dùng chung).

## Các phương án được xem xét {#alternatives-considered}

- **Ứng dụng tự cung cấp SQL.** Operator áp dụng DDL bằng một kết nối có quyền đặc biệt. Vì vậy, SQL của ứng dụng sẽ có toàn quyền đối với cơ sở dữ liệu, đồng thời nền tảng không còn có thể suy ra quyền truy cập, hoạt động kiểm toán, kiểm tra phiên bản và giao diện người dùng từ các khai báo. Phương án này bị từ chối.
- **Tách một ứng dụng thành nhiều ứng dụng, mỗi ứng dụng chỉ có một bảng.** Các ứng dụng không thể tham chiếu đến bảng của nhau. Một dòng mặt hàng phải tuân theo quyền truy cập, trạng thái và phiên bản của chứng từ chứa nó, nhưng các ứng dụng tách biệt không thể biểu đạt được điều này. Phương án này bị từ chối.
- **Giữ một bảng và lưu các dòng mặt hàng trong một cột JSON.** Các dòng mặt hàng sẽ không có quyền truy cập ở cấp cột, ràng buộc hoặc khóa ngoại; đồng thời không có dữ liệu để BI tổng hợp. Phương án này bị từ chối.
- **Thêm tên bảng vào đường dẫn của command.** Cách này cho phép sử dụng cùng một tên lệnh trên hai bảng, nhưng làm thay đổi đặc tả HTTP đối với mọi client. Việc sử dụng tên lệnh duy nhất chỉ cần tuân theo một quy ước đặt tên. Hiện tại, phương án này bị từ chối.

## Điều chỉnh được chấp thuận: Các ứng dụng tri thức chỉ sử dụng capability (2026-11-15) {#accepted-refinement-capability-only-knowledge-applications-2026-11-15}

Một gói có thể khai báo `tables: []` khi `knowledge.version: 1` đã được xác thực và khai báo một thư viện cá nhân hoặc các nguồn package đang được bật. Gói đó phải khai báo các vai trò riêng và các dependency cap-process/cap-ai, đồng thời không được khai báo commands hoặc workflows của bảng khi không có bảng nào. Không cần tạo một bảng miền nghiệp vụ giả.

Chỉ được phép có một thư viện cá nhân đang bật trong mỗi bản cài đặt. Quy tắc này được kiểm tra trong quá trình lập kế hoạch managed-set và khi đang giữ khóa publication của registry.

Các ứng dụng hiện có bảng vẫn giữ nguyên các quy tắc truy cập của chúng.

[Đặc tả hợp đồng tri thức](../reference/rag/knowledge-contract.md) định nghĩa cấu trúc tuần tự hóa lồng nhau duy nhất được manifest, CRD, registry và UI sử dụng.
