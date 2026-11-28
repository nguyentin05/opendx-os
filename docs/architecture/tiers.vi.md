---
title: Ba tầng kiến trúc
description: Hạ tầng Tier 1, các capability Tier 2 và các gói ứng dụng Tier 3.
diataxis: explanation
audience: [evaluator, platform-developer]
status: active
owner: platform
last_reviewed: 2026-11-24
---


# Ba tầng kiến trúc

OpenDX-OS phân tách hạ tầng dùng chung, các capability có thể tái sử dụng và các ứng dụng được khai báo. Một thay đổi nên được triển khai ở tầng thấp nhất có đủ khả năng chịu trách nhiệm quản lý thay đổi đó.

```mermaid
flowchart TB
    subgraph T3["Tier 3: Các ứng dụng miền nghiệp vụ khai báo (apps/*)"]
        direction LR
        PROC["apps/procurement"]
        MAINT["apps/maintenance"]
        TIME["apps/timesheet"]
        LIB["apps/personal-library"]
    end

    subgraph T2["Tier 2: Các capability H-P-D-I có thể kết hợp và App Shell"]
        UI["workspace-ui<br/>danh sách, biểu mẫu, hộp thư đến, lịch sử và Assistant dựa trên schema"]
        CHR["cap-hr (H)<br/>phòng ban và nhân sự"]
        CPROC["cap-process (P)<br/>lệnh có phiên bản, tệp và sự kiện"]
        CWORK["cap-work<br/>work item (schema, đọc thông qua Hasura)"]
        CAI["cap-ai (I)<br/>nhập dữ liệu tri thức, tìm kiếm theo phạm vi và Assistant"]
        CDATA["cap-data (D)<br/>OT và BI: dự kiến triển khai trong v1.1.0"]
    end

    subgraph T1["Tier 1: PaaS open-core không giao diện (platform/)"]
        GW["Gateway Apache APISIX"]
        KC["Keycloak OIDC"]
        AUTHZ["dxos-authz<br/>vai trò thực thi từ core.user_roles"]
        HASURA["Hasura GraphQL Engine<br/>quyền trên hàng, cột và mối quan hệ"]
        KESTRA["Kestra workflow engine"]
        PG[("PostgreSQL 17<br/>core.* dùng chung + domain.* riêng cho từng ứng dụng<br/>(pgvector với models overlay)")]
        S3[("SeaweedFS + ClamAV<br/>các tệp đang bị cách ly")]
    end

    subgraph CP["Mặt phẳng điều khiển ngoài luồng (operator/)"]
        OP["CLI dxos-operator<br/>validate | plan | apply | reconcile | export-crd"]
        CTRL["dxos-controller<br/>Kubernetes DXApplication controller"]
        DISP["dxos-knowledge-dispatcher<br/>công bố dữ liệu tri thức từ gói ứng dụng"]
    end

    T3 -. "manifest.yaml" .-> OP & CTRL
    OP & CTRL -. "DDL, trigger, Hasura metadata, flow, registry" .-> T1
    UI ==> GW
    GW ==> HASURA & CPROC & CHR & CAI & AUTHZ & KC
    HASURA -. "auth webhook" .-> AUTHZ
    HASURA ==> PG
    CPROC ==> PG & S3
    CHR ==> PG
    CAI ==> PG & S3
    CPROC -. "các sự kiện outbox" .-> KESTRA
    KESTRA -. "các tác động từ workflow" .-> CPROC
    DISP -.-> CAI
```

## Tier 1: Hạ tầng dùng chung

Tier 1 là nền tảng không giao diện (headless platform). Tầng này cung cấp cơ sở dữ liệu, dịch vụ xác thực (Keycloak) và phân quyền (`dxos-authz`), gateway, workflow engine, object storage và dịch vụ quét. Tier 1 không bao giờ tham chiếu đến các bảng của Tier 2 hoặc Tier 3. Việc lưu trữ các điểm kiểm tra kiểm toán bên ngoài PostgreSQL là một yêu cầu hiện chưa được triển khai ([kiểm toán](../reference/data-contracts/writes-and-versions.vi.md#phiên-bản-lệnh-kiểm-toán-và-thử-lại)).

## Tier 2: Các capability và App Shell

Tier 2 cung cấp các dịch vụ H-P-D-I có thể tái sử dụng:

| Capability | Trách nhiệm | Trạng thái |
| --- | --- | --- |
| `cap-hr` (H) | Phòng ban và nhân sự: ai làm việc ở đâu, được đọc thông qua phạm vi `department` | Đã triển khai service và schema |
| `cap-process` (P) | Lệnh, xác thực nghiệp vụ, tải lên và quét tệp, lịch sử bản ghi và gửi sự kiện đến workflow | Đã triển khai service và schema |
| `cap-work` | Các work item được mở và đóng bởi tác động từ workflow, đọc thông qua Hasura | Chỉ có schema; service cap-work và bảng Kanban đang được lên kế hoạch (#27, #44) |
| `cap-data` (D) | Xác thực và khử trùng lặp OT, đối soát dữ liệu xuất, BI và truy vết nguồn gốc dữ liệu | Chỉ có schema; service sẽ chuyển sang schema `cap_data` trong v1.1.0 (#111) |
| `cap-ai` (I) | Nhập dữ liệu tri thức từ Markdown và PDF dạng văn bản, tìm kiếm theo phạm vi vai trò kèm trích dẫn nguồn, thư viện cá nhân và Assistant | Đã triển khai service, parser và worker trong overlay `compose.rag.yaml`; PDF đã quét cần OCR nhưng hiện chưa có chức năng này |
| `cap-ai-model-adapter` | Tích hợp tại ranh giới hệ thống cho suy luận trên nền tảng lưu trữ: một request `bounded-http-v1` đã được kiểm duyệt sẽ trở thành một lời gọi đến upstream tương thích OpenAI | Overlay `compose.model-adapter.yaml` tùy chọn; không có cơ sở dữ liệu, định danh hay chính sách; chỉ sử dụng TLS riêng tư |
| `workspace-ui` | Điều hướng dựa trên registry, danh sách, biểu mẫu, chi tiết bản ghi kèm lệnh và lịch sử, hộp thư đến, My Work, trang tri thức và Assistant | Đã triển khai; Kanban, Calendar và các chế độ xem OT/BI chưa được triển khai |

Các capability sở hữu schema riêng, tự đăng ký trong `core.capabilities` và được bật riêng cho từng bản cài đặt. Việc vô hiệu hóa một capability không xóa dữ liệu đã lưu trữ của capability đó.

Model adapter là thành phần tích hợp tại ranh giới Tier 2, không phải một capability có schema riêng: thành phần này không giữ kết nối cơ sở dữ liệu, không có định danh ứng dụng và không đưa ra quyết định về chính sách hoặc phê duyệt. Nó chuyển đổi một request có phạm vi giới hạn và đã được phân quyền thành một lời gọi upstream đã được kiểm duyệt, thông qua listener TLS riêng tư, không công bố cổng trên host và không có route APISIX. Thành phần này không bao giờ tự chọn model, thay đổi nhà cung cấp hoặc thử lại một lời gọi có trạng thái gửi không rõ ràng. [Model Gateway](../reference/rag/api.vi.md#model-gateway) vẫn là thành phần duy nhất có thẩm quyền điều phối trong môi trường production, còn registry cơ sở dữ liệu vẫn là nguồn có thẩm quyền duy nhất xác định model đang hoạt động. Overlay tùy chọn của thành phần này được mô tả trong [cấu hình bật model adapter đi kèm](../guides/knowledge/models.vi.md#bộ-điều-hợp-hosted-được-đóng-gói-sẵn-tùy-chọn-bật).

## Tier 3: Các gói ứng dụng

Một gói Tier 3 khai báo:

- `manifest.yaml`: các capability, vai trò, quyền truy cập dùng chung, bảng miền nghiệp vụ, workflow và các nguồn dữ liệu tri thức tùy chọn;
- `workflows/*.yaml`: các Kestra flow chỉ giới hạn trong những loại tác vụ đã khai báo và có thể kiểm duyệt;
- `knowledge/*`: các nguồn dữ liệu tri thức tùy chọn có quản lý phiên bản.

Operator cài đặt các gói ứng dụng ngoài luồng. Các dịch vụ runtime đọc cấu hình đã được công bố và không gọi Operator cho từng request.
