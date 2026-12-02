---
title: Tài liệu tham chiếu Manifest
description: Các trường DXApplication, khai báo bảng, quy trình cài đặt và vòng đời nâng cấp.
diataxis: reference
status: active
last_reviewed: 2026-12-02
source_reviewed: 2026-11-30
---

# Tài liệu tham chiếu Manifest

Manifest `DXApplication` khai báo các capability, vai trò, quyền truy cập dùng chung, bảng domain, workflow và chính sách tri thức tùy chọn của ứng dụng. Validator của Operator (`operator/internal/manifest`) là phần triển khai tham chiếu cho quá trình tuần tự hóa này; các tệp `apps/*/manifest.yaml` là những mẫu đã được xác thực.

| Trang | Nội dung |
| --- | --- |
| [Lược đồ](schema.md) | Các trường cấp cao nhất, `spec.tables`, quy tắc truy cập và máy trạng thái |
| [Vòng đời](lifecycle.md) | Quy trình cài đặt, quy tắc nâng cấp, các bản ghi registry và những thành phần sử dụng tại thời điểm thực thi |

Lược đồ có thể đọc bằng máy được lưu tại `contracts/manifest-v1.schema.json` trong repository. Chỉ dựa vào cấu trúc schema không đủ để xác định tính an toàn về mặt ngữ nghĩa của một manifest.
