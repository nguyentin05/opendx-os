---
title: Môi trường thực thi
description: Các dịch vụ trên luồng xử lý yêu cầu, trạng thái khả dụng của capability, lưu trữ và phân phối sự kiện.
diataxis: explanation
audience: [platform-developer, security-reviewer]
status: active
owner: platform
last_reviewed: 2026-11-23
---

# Môi trường thực thi

Các dịch vụ Runtime xử lý yêu cầu dựa trên cấu hình đã được công bố. Chúng không gọi Operator trong từng yêu cầu và các ứng dụng vẫn tiếp tục hoạt động ngay cả khi Operator ngừng chạy.

| Khu vực | Trách nhiệm | Trạng thái |
| --- | --- | --- |
| Keycloak | Đăng nhập OIDC; token chỉ mang thông tin định danh | Đã triển khai |
| APISIX | Định tuyến các đường dẫn `/v1/graphql`, `/api/auth/*`, `/api/cap/{process,hr,ai}/*` và `/realms/*`; đóng route effect nội bộ; giới hạn kích thước yêu cầu và tần suất truy cập đối với `/v1/graphql` | Đã triển khai |
| `dxos-authz` | Xác định vai trò thực thi từ `core.user_roles` cho Hasura (auth webhook) và giao diện người dùng; operator của nền tảng thực hiện phân công vai trò | Đã triển khai |
| PostgreSQL và Hasura | Lưu trữ dữ liệu có tính giao dịch và thực hiện các thao tác CRUD có lọc theo vai trò, hàng và cột; các vai trò phục vụ yêu cầu có giới hạn thời gian truy vấn | Đã triển khai; pgvector được tích hợp thông qua overlay `compose.models.yaml` |
| Kestra | Các workflow của ứng dụng được tiếp nhận từ outbox của cap-process | Đã triển khai |
| SeaweedFS và ClamAV | Lưu trữ đối tượng tệp, cách ly và quét tệp | Đã triển khai |
| `dxos-operator` | Quản lý vòng đời Manifest: DDL, trigger, metadata Hasura, vai trò, flow và công bố registry | Đã triển khai (CLI và vòng lặp reconcile trong Compose) |
| `dxos-controller` | Quản lý cùng vòng đời đó đối với các tài nguyên `DXApplication` trên Kubernetes | Đã triển khai |
| `cap-hr` | Phòng ban và nhân sự phục vụ phạm vi `department` | Đã triển khai |
| `cap-process` | Lệnh, xác thực, tệp, lịch sử bản ghi và phân phối sự kiện | Đã triển khai |
| `cap-ai`, parser, worker, `dxos-knowledge-dispatcher` | Nhập dữ liệu tri thức, tìm kiếm theo phạm vi vai trò kèm trích dẫn nguồn, thư viện cá nhân, Assistant | Đã triển khai trong overlay `compose.rag.yaml`; chưa hỗ trợ OCR |
| `cap-data` | Xác thực và khử trùng lặp dữ liệu OT, đối soát dữ liệu xuất, BI và truy vết nguồn gốc dữ liệu | Dự kiến triển khai trong phiên bản v1.1.0 (#111) |
| `workspace-ui` | Điều hướng dựa trên registry, danh sách, biểu mẫu, chi tiết bản ghi, hộp thư đến, My Work, các trang tri thức, Assistant | Đã triển khai; chưa có giao diện Kanban, Calendar hoặc OT/BI |
| Kho lưu trữ checkpoint kiểm toán | Các checkpoint kiểm toán được ký và lưu trữ bên ngoài PostgreSQL | Chưa triển khai |

Các manifest dependency và cấu hình triển khai ghi nhận phiên bản công nghệ thực tế đang được sử dụng.

Route GraphQL chấp nhận tối đa 256 KiB cho mỗi yêu cầu và 600 yêu cầu mỗi phút trên mỗi bearer token (nếu không có token thì giới hạn theo địa chỉ client), đồng thời từ chối các body có dạng mảng JSON. Các vai trò cơ sở dữ liệu phục vụ yêu cầu có thời gian chờ thực thi câu lệnh là 10 giây; Hasura, cap-process, authz và cap-hr cũng có thời gian chờ giao dịch ở trạng thái idle là 30 giây. Trong khi đó, các thành phần nhập dữ liệu chạy nền, knowledge dispatcher, model gateway, Kestra và các vai trò migration/test không bị giới hạn thời gian vì chúng thực hiện các thao tác kéo dài hơn. Các bản cài đặt hiện có áp dụng migration `0006_runtime_statement_limits.sql` bằng lệnh `scripts/migrate-rag.sh --database-url-env DATABASE_URL --scope core --through 0006` và khởi động lại các dịch vụ để những kết nối mới tiếp nhận các thiết lập này.

## Trạng thái khả dụng của Capability

Mỗi capability cung cấp thông tin về tình trạng hoạt động (health) và metadata registry. Các capability bị vô hiệu hóa hoặc không khả dụng sẽ khiến những tính năng phụ thuộc vào chúng không thể sử dụng được, kèm theo lý do cụ thể; trong khi đó, các tính năng độc lập vẫn tiếp tục hoạt động. Backend cũng kiểm tra trạng thái khả dụng và quyền truy cập; giao diện người dùng không phải là thành phần có thẩm quyền quyết định những vấn đề này.

## Sự kiện và Workflow

Một thay đổi trạng thái sẽ ghi bản ghi, hàng kiểm toán tương ứng, sự kiện outbox được lưu trữ bền vững và biên nhận idempotency trong cùng một transaction. Các workflow của ứng dụng là những Kestra flow do Operator triển khai. cap-process định tuyến sự kiện đến flow được ghi nhận trong `core.app_workflows`; đích nhận sự kiện không bao giờ được lấy từ chính sự kiện hoặc từ thành phần gọi nó.

Việc phân phối có thể được lặp lại. Mọi tác động nghiệp vụ phải có khả năng chịu được các lần thử lại, và mỗi bước workflow chỉ được thực thi tối đa một lần cho mỗi sự kiện. Xem [triển khai workflow và sự kiện](../reference/api/events.vi.md) để biết đặc tả hợp đồng tương ứng.

## Lưu trữ và Xuất dữ liệu

Các tệp mới bắt đầu ở trạng thái `QUARANTINED`; chỉ dịch vụ quét mới được phép chuyển chúng sang trạng thái `CLEAN` hoặc `INFECTED`. Các thao tác tải xuống và thực thi lệnh có sử dụng tệp đều kiểm tra quyền của thành phần gọi và trạng thái `CLEAN` của tệp. Các tác vụ xuất dữ liệu BI (v1.1.0) sẽ chỉ xuất những bản ghi đã ở trạng thái kết thúc và chỉ đọc các batch đã được công bố; thông tin truy vết nguồn gốc dữ liệu sẽ bảo toàn toàn bộ tập nguồn đứng sau mỗi dữ liệu tổng hợp.

Xem [Tệp, OT và BI](../reference/data-contracts/files-ot-bi.vi.md).