---
title: Tài liệu OpenDX-OS
description: Tìm hiểu OpenDX-OS là gì, cài đặt nền tảng, xây dựng ứng dụng và lựa chọn trang đầu tiên theo vai trò của bạn.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Tài liệu OpenDX-OS

OpenDX-OS là nền tảng mã nguồn mở theo ba tầng dành cho các ứng dụng
nghiệp vụ nội bộ. Bạn mô tả ứng dụng dưới dạng một gói khai báo: dữ liệu,
vai trò, lệnh, workflow, màn hình và tri thức. Operator, một chương trình Go
(`dxos-operator`), cài gói đó lên hạ tầng dùng chung và các năng lực có thể
tái sử dụng, nên mỗi ứng dụng không cần một backend riêng.

Để xem nền tảng hoạt động, hãy bắt đầu tại [Bắt đầu](get-started/index.md):
trên một máy, bạn cài stack và chạy một đề nghị mua sắm qua chuỗi phê duyệt.
Trong trường hợp khác, hãy tìm vai trò của bạn tại
[Bắt đầu theo vai trò](#start-by-role).

## Các phần tài liệu {#documentation-sections}

| Phần | Nội dung tìm thấy |
| --- | --- |
| [Bắt đầu](get-started/index.md) | OpenDX-OS là gì, cài đặt trên một máy và phê duyệt một đề nghị mua sắm trong tổ chức demo |
| [Khái niệm](concepts/index.md) | Kiến trúc, thành phần nền tảng, dữ liệu, bảo mật, trí tuệ nhân tạo và lý do đằng sau cách thiết kế |
| [Hướng dẫn từng bước](tutorials/index.md) | Các hướng dẫn xây ứng dụng từ một gói rỗng đến ứng dụng hoạt động |
| [Tác vụ](tasks/index.md) | Các bước cho từng công việc: sử dụng, quản trị, phát triển và vận hành |
| [Tham chiếu](reference/index.md) | Các hợp đồng chính xác: manifest, mô hình dữ liệu, API, bảo mật, lệnh `dxos-operator`, cấu hình và thuật ngữ |

## Bắt đầu theo vai trò {#start-by-role}

| Vai trò | Bắt đầu tại | Tiếp theo |
| --- | --- | --- |
| Người dùng cuối | [Đề nghị](tasks/use/requests.md) | [Thư viện và Trợ lý](tasks/use/library-and-assistant.md), [Việc của tôi](tasks/use/my-work.md) |
| Điều hành viên nền tảng (quản trị viên) | [Người dùng và vai trò](tasks/administer/users-and-roles.md) | [Model AI](tasks/administer/ai-models.md) |
| Nhà phát triển | [Ứng dụng đầu tiên của bạn](tutorials/first-application.md) | [Tích hợp UI](tasks/develop/integrate-the-ui.md), [Chạy workflow](tasks/develop/run-workflows.md), [Tham chiếu manifest](reference/manifest/index.md) |
| Kỹ sư vận hành | [Cài bằng Compose](tasks/operate/install-compose.md) | [Triển khai trên Kubernetes](tasks/operate/deploy-kubernetes.md), [Danh sách kiểm tra production](tasks/operate/production-checklist.md), [Khắc phục sự cố](tasks/operate/troubleshooting.md) |
| Người đánh giá | [Cài đặt](get-started/installation.md) | [Bắt đầu nhanh](get-started/quickstart.md), [Ba tầng](concepts/architecture/tiers.md), [Mô hình bảo mật](concepts/security/index.md) |

## Các trang được dùng nhiều nhất {#most-used-pages}

- [Cài đặt](get-started/installation.md)
- [Bắt đầu nhanh](get-started/quickstart.md)
- [Ứng dụng đầu tiên của bạn](tutorials/first-application.md)
- [Lược đồ manifest](reference/manifest/schema.md)
- [Route capability](reference/api/capability-routes.md)
- [Hợp đồng dữ liệu](reference/data-contracts/index.md)
- [Khắc phục sự cố](tasks/operate/troubleshooting.md)

## Bản phát hành và cộng đồng {#releases-and-community}

- Tải [bản phát hành mới nhất](https://github.com/nguyentin05/opendx-os/releases/latest)
  và đọc [changelog](https://github.com/nguyentin05/opendx-os/blob/main/CHANGELOG.md).
- Hỏi hoặc theo dõi dự án trên [Discord](https://discord.gg/Mt7zskvcpU).
- Báo cáo sự cố tại [GitHub issues](https://github.com/nguyentin05/opendx-os/issues),
  hoặc đọc trang [Đóng góp](contribute/index.md) để thay đổi chính nền tảng.
