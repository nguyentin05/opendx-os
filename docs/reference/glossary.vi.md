---
title: Bảng thuật ngữ
description: Các thuật ngữ được sử dụng trong tài liệu nền tảng.
diataxis: reference
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Bảng thuật ngữ

Các từ viết tắt trong bảng này cũng có định nghĩa khi rê chuột trên mọi trang.
Trang này bổ sung giải thích đầy đủ hơn và liên kết đến hợp đồng chuẩn.

| Thuật ngữ | Ý nghĩa |
| --- | --- |
| **Acting role** | Vai trò duy nhất mà request được thực hiện dưới danh nghĩa, được nêu trong `X-Hasura-Role` (hoặc bộ chọn vai trò trong UI). Vai trò chỉ được chấp nhận nếu `core.user_roles` cấp vai trò đó cho người gọi. |
| **ADR** | Architecture Decision Record (hồ sơ quyết định kiến trúc). Hồ sơ có ngày ghi nhận một quyết định và lý do đưa ra quyết định đó; xem [Quyết định thiết kế](../adr/index.md). |
| **App Shell** | Workspace UI viết bằng React/TypeScript, hiển thị ứng dụng từ manifest đã được publish. |
| **Application** | Gói khai báo thuộc Tầng 3: một `manifest.yaml` có thể kèm workflow và tri thức. Gói không có backend service. |
| **Capability** | Service Tầng 2 có thể tái sử dụng, sở hữu schema và các quy tắc tương ứng, chẳng hạn `cap-process` hoặc `cap-ai`. |
| **Child table** | Bảng có các dòng thuộc về một bản ghi cha; bảng được chỉnh sửa bên trong bản ghi cha và có thể bị xóa. |
| **Command** | Chuyển trạng thái được khai báo, kèm version kỳ vọng, các vai trò được phép, payload tùy chọn và bộ lọc bản ghi tùy chọn. |
| **CRD** | Custom Resource Definition. `DXApplication` là tài nguyên ở phạm vi cluster mà Kubernetes controller đối soát. |
| **Data class** | Nhãn Model Gateway gán cho từng phần của payload gửi đến model: `QUERY` (văn bản người dùng nhập), `PERSONAL` (từ tài liệu trong thư viện cá nhân) hoặc `APPLICATION` (từ tri thức ứng dụng). Nội dung được suy ra giữ nguyên data class của nguồn. Xem [Xử lý dữ liệu](../concepts/intelligence/data-processing.md). |
| **`dxos-authz`** | Service Tầng 1 xác minh token cho Hasura, phân giải acting role từ `core.user_roles`, đồng bộ tài khoản vào `core.users` và cung cấp `/api/auth/*`, bao gồm cả việc cấp vai trò. |
| **DDL** | Data Definition Language: các câu lệnh SQL tạo và sửa đổi bảng. Operator tạo DDL từ manifest. |
| **Domain table** | Bảng trong `domain.*` do một ứng dụng sở hữu. Đây là bảng process, plain hoặc child. |
| **Effect** | Bước nghiệp vụ mà workflow yêu cầu cap-process thực hiện cho một event đã commit, chẳng hạn mở hoặc đóng work item. Effect chạy tối đa một lần cho mỗi event và mỗi bước. |
| **Execution class** | Nơi provider của model chạy. `LOCAL`: endpoint chỉ phân giải đến địa chỉ riêng tư hoặc loopback. `HOSTED`: endpoint HTTPS chỉ phân giải đến địa chỉ công khai, chẳng hạn API model bên thứ ba. Giá trị này được cố định khi đăng ký provider. |
| **FTS** | Full-text search (tìm kiếm toàn văn). Cơ chế xếp hạng từ vựng của PostgreSQL vẫn dùng được khi chưa kết nối model embedding. |
| **H-P-D-I** | Human, Process, Data, Intelligence: bốn lĩnh vực capability. `cap-work` có phạm vi liên lĩnh vực, không phải chữ cái thứ năm. |
| **Hosted knowledge switch** | Một trong hai giá trị boolean áp dụng toàn bộ quá trình cài đặt của processing policy: `allow_hosted_personal` (**Tri thức cá nhân**) và `allow_hosted_application` (**Tri thức ứng dụng**), cho phép gửi lớp tri thức tương ứng đến model hosted. Điều hành viên nền tảng đặt các giá trị này trong AI Management. Mặc định cả hai là `false`. |
| **Idempotency key** | Khóa do người gọi cung cấp, có phạm vi theo actor, app, entity và command. Gửi lại cùng khóa và payload sẽ trả về kết quả đã ghi nhận; nếu payload khác, hệ thống trả về `409`. |
| **JWKS** | JSON Web Key Set: các public key mà service dùng để xác minh token. |
| **Knowledge source** | Tài liệu do quản lý tải lên thư viện của ứng dụng hoặc tài liệu riêng trong thư viện cá nhân. |
| **Model Gateway** | Đường đi duy nhất trong mã để gửi request đến provider của model; gateway ghi lại một operation bền vững trước khi dữ liệu rời khỏi hệ thống. |
| **Model slot** | Một trong các slot `LLM`, `EMBEDDING`, `VLM` hoặc `RERANKER`. Mỗi slot có tối đa một revision bất biến đang hoạt động. |
| **Operator** | `dxos-operator` (Compose) hoặc `dxos-controller` (Kubernetes): control plane xác thực gói ứng dụng, tạo DDL và quyền rồi publish chúng. Đây không phải điều hành viên nền tảng (một người). |
| **Operation ledger** | `cap_ai.model_operations`: trạng thái bền vững của mỗi lần gọi model (`MAY_HAVE_SENT`, `SUCCEEDED`, `FAILED_UNSENT`, `UNCERTAIN`), cùng mục đích, revision model và số token. Ledger không lưu văn bản prompt hoặc câu trả lời. |
| **OT** | Operational Technology: dữ liệu thiết bị và cảm biến. Hợp đồng đã có; service cap-data được lên kế hoạch cho v1.1.0, bản phát hành sau v1.0.0. |
| **Outbox** | Bảng `core.outbox_events`, nơi command ghi event trong cùng transaction với thay đổi trạng thái. Background publisher trong cap-process gửi event đến workflow sau đó và thử lại cho đến khi gửi thành công. |
| **Personal library** | Tài liệu riêng của người dùng trong cap-ai. Chỉ chủ sở hữu hiện tại mới tìm kiếm hoặc đọc được; không có vai trò nào cấp quyền truy cập. |
| **PGMQ** | PostgreSQL Message Queue: hàng đợi bên trong PostgreSQL mang các indexing job của cap-ai (Celery broker của dịch vụ). |
| **Plain table** | Bảng không có state machine, chẳng hạn danh sách nhà cung cấp. |
| **Operations engineer** | Người triển khai và vận hành stack bằng Docker Compose hoặc Kubernetes. Đây không phải vai trò trong nền tảng. |
| **Platform operator** | Người có vai trò nền tảng `role_operator`. Họ cấp, thu hồi vai trò và quản lý model AI. Thông báo Workspace UI hướng dẫn người dùng liên hệ **quản trị viên**, còn thông báo cap-ai gọi vai trò này là Platform Admin. Đây không phải Operator (`dxos-operator`) cài ứng dụng hoặc kỹ sư vận hành. |
| **Process table** | Bảng có state machine, command và lịch sử bản ghi. |
| **RAG** | Retrieval-Augmented Generation: truy xuất bằng chứng đã được phân quyền, sau đó có thể tạo câu trả lời kèm trích dẫn. |
| **`Ready`** | Trạng thái của ứng dụng trong `core.apps`, cho biết ứng dụng có version đã publish và được runtime service phục vụ. Trong khi nâng cấp, version trước vẫn ở trạng thái `Ready` cho đến khi version mới được publish. |
| **Receipt** | Biên nhận command trong `cap_process.command_receipts`: response được lưu cho một actor, ứng dụng, bản ghi, command và `Idempotency-Key`, ghi trong transaction của command. Sau khi kiểm tra lại quyền truy cập, lần retry với cùng khóa sẽ nhận lại biên nhận đó. |
| **Reconcile** | Một lượt của Operator để so sánh các gói ứng dụng đã khai báo với những gói được cài, áp dụng khác biệt và sửa drift trong grant và permission. Với Compose, lượt này chạy mỗi 30 giây. |
| **Record filter** | Điều kiện `recordFilter` áp dụng lên các cột của bản ghi. Trong quy tắc truy cập của vai trò, điều kiện thu hẹp phạm vi để các bản ghi khác bị ẩn (`404`). Trên command, điều kiện chỉ giới hạn command đó (`403`). |
| **Record inbox** | **Chờ tôi xử lý**: các bản ghi có trạng thái hiện tại cho phép acting role chạy command. Danh sách này được tạo từ trạng thái, không phải từ work item. |
| **Role** | Quyền có tên do một ứng dụng, capability hoặc nền tảng sở hữu. Người gọi nêu quyền trong `X-Hasura-Role`; nền tảng chỉ chấp nhận nếu `core.user_roles` đang cấp quyền đó. |
| **Scope** | Phạm vi bao phủ của quy tắc truy cập: `own`, `department` hoặc `organization`, có thể được thu hẹp thêm bằng `recordFilter` của quy tắc. |
| **Shared table** | Bảng thuộc danh mục đóng mà ứng dụng có thể đọc qua `spec.sharedAccess`, chẳng hạn `core.users` hoặc `cap_hr.org_units`. |
| **Tier** | Tầng 1 là hạ tầng dùng chung, Tầng 2 là capability và App Shell, còn Tầng 3 là các gói ứng dụng. |
| **Uncertain** | Lần gọi model có kết quả mạng không xác định. Hệ thống không bao giờ gửi lại request; người gọi nhận `MODEL_CALL_UNCERTAIN`. |
| **Work item** | Tác vụ được mở và đóng bởi workflow effect, đọc qua Hasura và hiển thị trong **Việc của tôi**. |

Định nghĩa khi rê chuột lấy từ `docs/_snippets/abbreviations.md`, file được
đính kèm vào mọi trang. Khi thêm một từ viết tắt mà người đọc có thể gặp trước
trang này, hãy cập nhật cả hai file.
