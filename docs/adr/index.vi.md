---
title: Các bản ghi quyết định kiến trúc
description: Các quyết định đã được chấp thuận, tóm tắt và trạng thái hiện tại.
diataxis: explanation
status: active
last_reviewed: 2026-12-02
source_reviewed: 2026-12-07
---

# Các bản ghi quyết định kiến trúc

Một bản ghi quyết định kiến trúc (ADR) giải thích lý do dự án đưa ra một quyết
định. Khi quyết định thay đổi, hãy thêm ADR mới nêu rõ ADR cũ bị thay thế thay
vì viết lại ADR cũ. Điều hướng trang hiển thị bảy quyết định nền tảng; trang
này liệt kê và liên kết đến mọi bản ghi.

| ADR | Tiêu đề | Tóm tắt | Trạng thái | Ngày |
| --- | --- | --- | --- | --- |
| [0001](0001-three-tier-composable-architecture.md) | Kiến trúc kết hợp ba tầng | Hạ tầng dùng chung, capability có thể tái sử dụng và ứng dụng khai báo, với command trạng thái có version. | Đã chấp thuận; quy tắc một bảng bị 0008 thay thế một phần | 2026-11-05 |
| [0002](0002-semantic-schema-governance-and-cross-app-data-sync.md) | Quản trị schema ngữ nghĩa | Một khái niệm dùng chung có một chủ thể ghi dữ liệu và các bản sao; xung đột được xử lý theo nguyên tắc thất bại nhanh. | Đã chấp thuận; ví dụ workspace bị 0005 thay thế; chưa triển khai | 2026-11-05 |
| [0003](0003-modular-capability-schema-separation-for-iot-data.md) | Tách schema capability | Vùng lưu trữ của capability tách biệt khỏi kernel Core và được bật theo từng bản cài đặt. | Đã chấp thuận; ví dụ workspace bị 0005 thay thế | 2026-11-05 |
| [0004](0004-kubernetes-crd-operator.md) | Operator CRD Kubernetes | Tài nguyên `DXApplication` phạm vi cluster được controller reconcile bằng cùng planner và applier. | Đã chấp thuận; các điều khoản workspace bị 0005 thay thế | 2026-11-11 |
| [0005](0005-department-and-application-data-model.md) | Mô hình dữ liệu phòng ban và ứng dụng | Mỗi bản cài đặt có một tổ chức; ứng dụng và phòng ban là các nhãn độc lập. | Đã chấp thuận | 2026-11-13 |
| [0006](0006-where-application-business-logic-lives.md) | Vị trí của logic nghiệp vụ ứng dụng | Logic nằm trong command được khai báo và workflow đã xét duyệt, không nằm trong dịch vụ ứng dụng. | Đã chấp thuận | 2026-11-15 |
| [0007](0007-keycloak-authenticates-platform-authorizes.md) | Keycloak xác thực, nền tảng phân quyền | Token mang định danh; `core.user_roles` và `dxos-authz` quyết định vai trò đang dùng. | Đã chấp thuận | 2026-11-13 |
| [0008](0008-an-application-declares-several-tables.md) | Một ứng dụng khai báo nhiều bảng | Ứng dụng có thể khai báo bảng process, plain và child, hoặc không khai báo bảng nào nếu chỉ có tri thức. | Đã chấp thuận | 2026-11-14 |
| [0009](0009-native-rag-identity-and-source-boundaries.md) | Danh tính RAG gốc và ranh giới nguồn | Tri thức giữ danh tính nguồn Core, transcript chỉ chủ sở hữu và phân quyền theo quyền đọc hiện tại. | Đã chấp thuận; triển khai một phần; điều khoản operation và processing bị 0010 và 0014 thay thế | 2026-11-13 |
| [0010](0010-model-operations-without-monetary-admission.md) | Operation model không cần chấp nhận nghĩa vụ thanh toán | Trạng thái bền vững theo từng operation thay thế ngân sách, reservation và usage ledger. | Đã chấp thuận; cách xử lý retry được 0016 tinh chỉnh | 2026-11-23 |
| [0011](0011-python-intelligence-runtime.md) | Runtime Python Intelligence | FastAPI, Celery và Docling chạy trong một Python image; gateway là nơi duy nhất gọi model. | Đã chấp thuận; phê duyệt endpoint bị 0012 thay thế, readiness bị 0013 thay thế và chính sách xử lý bị 0014 thay thế | 2026-11-26 |
| [0012](0012-dynamic-provider-management.md) | Quản lý provider động | Platform operator (`role_operator`) đăng ký provider trong Workspace; registry, không phải allowlist của deployment, xác định đích nhận. | Đã chấp thuận; chính sách xử lý bị 0014 thay thế | 2026-11-28 |
| [0013](0013-mandatory-embedding.md) | Embedding bắt buộc và lập chỉ mục có thể tiếp tục | Version chỉ có thể tìm kiếm khi có chỉ mục hoàn chỉnh cho revision embedding đang hoạt động. | Đã chấp thuận | 2026-11-28 |
| [0014](0014-global-model-processing-policy.md) | Chính sách xử lý model toàn cục | Hai switch tri thức hosted áp dụng toàn cài đặt thay cho phê duyệt xử lý theo từng mục đích. | Đã chấp thuận | 2026-11-29 |
| [0015](0015-runtime-application-knowledge-policy.md) | Chính sách tri thức ứng dụng runtime | Tài liệu ứng dụng được tải lên runtime theo chính sách manifest (`allowedRoles`, `manageRoles`); nguồn tri thức package bị loại bỏ. | Đã chấp thuận; các quyết định về nguồn package của 0009 bị thay thế | 2026-11-30 |
| [0016](0016-bounded-retry-of-rejected-model-responses.md) | Thử lại có giới hạn cho phản hồi mô hình bị từ chối | Gateway thử lại một từ chối rõ ràng từ nhà cung cấp (429 không kèm quota, 503, 500/502) tối đa hai lần, và không bao giờ thử lại một lần gửi không chắc chắn. | Đã chấp thuận | 2026-12-05 |
| [0017](0017-provider-agnostic-model-gateway.md) | Model Gateway không phụ thuộc nhà cung cấp | Registry protocol và probe mới điều khiển binding; fallback cùng lớp thực thi chỉ chuyển tiếp khi chứng minh chưa gửi, với hàng rào egress nhiều lớp. | Đã chấp thuận | 2026-12-07 |

## Đọc các quyết định cũ {#read-the-older-decisions}

ADR 0001–0004 được ban hành khi nền tảng vẫn dùng tenancy theo workspace. Lập
luận cốt lõi vẫn còn giá trị, nhưng tên bảng và ví dụ có thể dùng mô hình cũ.
ADR 0005 và [hợp đồng dữ liệu](../reference/data-contracts/index.md) xác định
mô hình hiện tại.

ADR 0009, 0011, 0012, 0014 và 0015 thay thế lẫn nhau ở một số phần. Hãy xem
cột trạng thái trước khi dựa vào một điều khoản: quyết định mới hơn được ưu
tiên, còn nội dung cũ được giữ lại như lịch sử.
