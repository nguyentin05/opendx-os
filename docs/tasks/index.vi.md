---
title: Tác vụ
description: Tìm trang hướng dẫn cho công việc bạn cần thực hiện.
diataxis: how-to
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Tác vụ

Mỗi trang ở đây hướng dẫn một công việc cụ thể. Các trang giả định nền tảng đã
được cài đặt. Nếu chưa, hãy bắt đầu với
[Cài đặt](../get-started/installation.md). Để học thông qua việc xây dựng, xem
[Hướng dẫn](../tutorials/index.md).

## Tìm trang phù hợp {#find-your-page}

| Vai trò | Để… | Xem |
| --- | --- | --- |
| Nhân viên | Tạo, gửi hoặc theo dõi đề nghị mua sắm | [Đề nghị](use/requests.md) |
| Quản lý hoặc người duyệt của bộ phận tài chính | Phê duyệt, từ chối hoặc theo dõi hồ sơ đang chờ bạn | [Việc của tôi](use/my-work.md) |
| Người dùng tri thức | Tải tài liệu lên, tìm trong thư viện hoặc hỏi Trợ lý | [Thư viện và Trợ lý](use/library-and-assistant.md) |
| Điều hành viên nền tảng | Tạo tài khoản, cấp vai trò, xếp người vào phòng ban và thiết lập chuỗi phê duyệt | [Người dùng và vai trò](administer/users-and-roles.md) |
| Điều hành viên nền tảng | Kết nối model hosted hoặc local, quyết định dữ liệu nào được gửi và điều chỉnh timeout | [Model AI](administer/ai-models.md) |
| Lập trình viên frontend | Kết nối màn hình với runtime API | [Tích hợp UI](develop/integrate-the-ui.md) |
| Người phát triển ứng dụng | Khai báo và gỡ lỗi workflow | [Chạy workflow](develop/run-workflows.md) |
| Người phát triển ứng dụng | Thay đổi ứng dụng đã cài một cách an toàn | [Nâng cấp ứng dụng](develop/upgrade-an-application.md) |
| Kỹ sư vận hành | Cài từ archive hoặc trên một máy chủ | [Cài bằng Compose](operate/install-compose.md) |
| Kỹ sư vận hành | Cập nhật, mở rộng hoặc kiểm tra cluster | [Triển khai trên Kubernetes](operate/deploy-kubernetes.md) |
| Kỹ sư vận hành | Sao lưu hoặc khôi phục dữ liệu và file | [Sao lưu và khôi phục](operate/backup-restore.md) |
| Kỹ sư vận hành | Thu thập trace, metric và log | [Khả năng quan sát](operate/observability.md) |
| Kỹ sư vận hành | Chuẩn bị môi trường triển khai thực tế | [Danh sách kiểm tra production](operate/production-checklist.md) |
| Mọi người | Chẩn đoán sự cố | [Khắc phục sự cố](operate/troubleshooting.md) |

## Cách gọi tên các mục {#how-these-pages-name-things}

Workspace UI hiển thị bằng tiếng Việt. Các trang này in đậm chính xác từng
nhãn trên màn hình và thêm nghĩa tiếng Anh ở lần xuất hiện đầu tiên, ví dụ
**Việc của tôi** (My Work). Identifier, tên trường API và URL được giữ nguyên.

Các trang quản trị giả định người dùng có vai trò nền tảng `role_operator`,
được gọi là *điều hành viên nền tảng*. Các trang vận hành dành cho *kỹ sư vận
hành* triển khai và chạy stack. Quản lý phòng ban trong **Tổ chức** (organization)
cũng cần `role_hr_admin`. Tài khoản nằm trong Keycloak; vai trò và phòng ban
nằm trong nền tảng. Để xem các hợp đồng phía sau trang vận hành, hãy dùng
[Tham chiếu](../reference/index.md).

## Không tìm thấy tác vụ phù hợp? {#not-a-task}

- Nếu bạn mới biết đến dự án, hãy bắt đầu với
  [Giới thiệu](../get-started/index.md).
- Để hiểu thiết kế, hãy đọc [Khái niệm](../concepts/index.md).
- Để tra cứu trường, route hoặc cờ dòng lệnh, hãy dùng
  [Tham chiếu](../reference/index.md).
