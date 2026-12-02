---
title: CRD Kubernetes dành cho Operator
description:  Định nghĩa DXApplication có phạm vi toàn cụm (cluster-scoped), được dxos-operator đồng bộ và điều chỉnh trạng thái.
diataxis: explanation
status: active
last_reviewed: 2026-11-20
source_reviewed: 2026-11-20
---

# ADR 0004: Operator CRD Kubernetes với định nghĩa ứng dụng có phạm vi toàn cụm

- **Trạng thái:** Đã chấp thuận và triển khai trong phiên bản v0.2.0; các điều khoản liên quan đến workspace đã được thay thế bởi [ADR 0005](0005-department-and-application-data-model.md)
- **Ngày:** 2026-11-11

> **Được thay thế một phần:** ADR 0005 đã loại bỏ workspace, vì vậy `spec.workspaces`, cơ chế công bố theo từng workspace và `core.app_registry` được đề cập bên dưới chỉ còn mang tính lịch sử. Tài nguyên hiện công bố vào `core.apps`, và các điều kiện trạng thái là `Valid`, `SchemaInSync`, `PermissionsInSync`, `Published` và `Ready`. Kể từ #106, controller được đóng gói thành binary và image riêng có tên `dxos-controller`, thay vì là một subcommand của `dxos-operator`. [Mặt phẳng điều khiển](../concepts/architecture/control-plane.md) mô tả hành vi hiện tại.

## Bối cảnh {#context}

`dxos-operator` là một CLI (`validate`, `plan`, `apply`, `reconcile`). Công cụ này ghi DDL miền nghiệp vụ, metadata Hasura và `core.app_registry` theo từng workspace dựa trên tệp manifest và cờ `-workspace`. Hai đặc điểm trong cách triển khai hiện tại cản trở việc xây dựng một mặt phẳng điều khiển liên tục đáng tin cậy:

1. **Phạm vi tài nguyên không đồng nhất.** Các bảng miền nghiệp vụ, trigger, quyền Hasura và workflow đều có phạm vi toàn cục: một `domain.<table>` phục vụ mọi workspace thông qua cột `workspace_id` của bảng đó. Trong khi đó, `core.app_registry` được quản lý theo từng workspace. Planner xác định trạng thái "đã được quản lý trước đó" từ registry của một workspace, sau đó xóa các quyền Hasura có phạm vi toàn cục. Do đó, việc đồng bộ và điều chỉnh trạng thái hoặc nâng cấp ứng dụng trong workspace A có thể thu hồi các quyền mà workspace B vẫn đang sử dụng.
2. **Không có cơ chế hội tụ schema.** DDL sử dụng `CREATE TABLE IF NOT EXISTS`. Khi manifest phiên bản mới thay đổi khả năng cho phép giá trị NULL hoặc bổ sung một cột, thay đổi đó либо bị bỏ qua trong khi registry vẫn báo trạng thái `Ready`, hoặc chỉ phát sinh lỗi muộn ở Hasura.

Dự án cũng cần một mặt phẳng điều khiển GitOps có khả năng tự phục hồi (nguyên tắc 4 trong tuyên bố vấn đề; Argo CD xuất hiện trong stack tham chiếu). Manifest hiện đã sử dụng `apiVersion: dxos.io/v1alpha1` và `kind: DXApplication`.

## Quyết định {#decision}

1. **Một CRD duy nhất có phạm vi toàn cụm.** Bổ sung `DXApplication` (`dxos.io/v1alpha1`, phạm vi cấp cụm), được triển khai bằng kubebuilder/controller-runtime trong `operator/`. Mỗi custom resource là chủ thể sở hữu duy nhất các tài nguyên toàn cục của một ứng dụng. Trường `spec.workspaces` liệt kê các workspace nơi ứng dụng được công bố. Mọi workspace đều chạy cùng một phiên bản ứng dụng. Tài nguyên cài đặt riêng theo từng workspace được hoãn triển khai.
2. **Manifest dạng tệp vẫn là định dạng dùng để khai báo.** Kubernetes `ObjectMeta` không thể chứa `displayName` hoặc `version`, và các tệp workflow không thể được đọc từ bên trong cụm. Vì vậy, CR chuyển `displayName`/`version` vào `spec` và nhúng trực tiếp định nghĩa của từng workflow. Một converter và lệnh CLI `export-crd` tạo CR từ gói ứng dụng. Trong quá trình reconcile, hệ thống chuyển CR trở lại mô hình manifest hiện có và tái sử dụng `manifest.Validate`, planner và applier. CLI vẫn tiếp tục hoạt động với Docker Compose.
3. **Kho lưu trữ định nghĩa toàn cục.** Bổ sung `core.app_definitions` (mỗi ứng dụng một bản ghi: phiên bản, spec đã được xác thực, thời điểm cập nhật). Planner tính toán các thao tác xóa trên phạm vi toàn cục từ bảng này (bao gồm tất cả ứng dụng đang hoạt động), không bao giờ dựa trên registry của một workspace riêng lẻ. `core.app_registry` vẫn được duy trì theo từng workspace để các thành phần sử dụng tại thời điểm thực thi đọc thông tin công bố.
4. **Đưa schema về trạng thái mong muốn hoặc từ chối thay đổi.** Trước khi áp dụng, operator so sánh bảng hiện tại với các cột mong muốn. Việc bổ sung một cột cho phép giá trị NULL sẽ được áp dụng bằng `ALTER TABLE`. Mọi khác biệt khác đều chặn quá trình công bố và trả về lỗi có cấu trúc; phiên bản đang hoạt động trước đó vẫn tiếp tục phục vụ.
5. **Trạng thái và vòng đời.** CR báo cáo `observedGeneration` và các điều kiện `Valid`, `SchemaInSync`, `PermissionsInSync`, `Published`, `Ready`, cùng kết quả công bố theo từng workspace. Finalizer thu hồi các quyền của ứng dụng, các bản ghi registry và định nghĩa ứng dụng khi tài nguyên bị xóa. Dữ liệu miền nghiệp vụ vẫn được giữ lại. Cơ chế requeue định kỳ khắc phục trạng thái sai lệch mà không ghi lại metadata không thay đổi.
6. **Phân lớp xác thực.** Schema OpenAPI của CRD (được tạo từ các kiểu dữ liệu Go) từ chối những đối tượng không hợp lệ về cấu trúc ngay tại bước admission. Việc xác thực ngữ nghĩa (`manifest.Validate`) được thực hiện trong quá trình reconcile và báo cáo `Valid=False` mà không gây ra tác động phụ. Không sử dụng admission webhook, do đó không yêu cầu cert-manager.

## Hệ quả {#consequences}

- Khắc phục tình trạng mất quyền Hasura giữa các workspace đối với cả luồng xử lý CLI và controller.
- Bổ sung các dependency Kubernetes client (Apache-2.0) vào module operator; danh mục thành phần bên thứ ba trong `NOTICE`/`COPYRIGHT.txt` phải được cập nhật.
- Các tệp YAML CRD/RBAC được tạo tự động phải có phần tiêu đề SPDX của dự án để đáp ứng yêu cầu kiểm tra tính nhất quán.
- Controller cần quyền truy cập mạng đến PostgreSQL và Hasura, đồng thời sử dụng thông tin xác thực bootstrap/operator từ Kubernetes Secret, tuyệt đối không sử dụng thông tin xác thực của các dịch vụ runtime.
- Những nội dung chưa được quyết định trong ADR này: CRD cài đặt theo từng workspace, migration có tính phá hủy, xóa dữ liệu khi gỡ cài đặt và quyền sở hữu việc triển khai Kestra (được lên kế hoạch thực hiện trong một tác vụ sau).
