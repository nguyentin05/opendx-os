---
title: Khái niệm
description: Các ý tưởng nền tảng được nhóm theo câu hỏi cần giải đáp, kèm lộ trình đọc gợi ý.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Khái niệm

OpenDX-OS là nền tảng có thể kết hợp thành phần dành cho các ứng dụng nghiệp
vụ. Ứng dụng khai báo dữ liệu, quyền, workflow và cấu hình UI trong một gói;
nền tảng sinh và phục vụ ứng dụng mà không cần backend riêng cho từng ứng dụng.

Các trang này giải thích thiết kế và, khi cần, cho biết phần nào đã triển khai,
phần nào còn được lên kế hoạch. [Lộ trình](https://github.com/nguyentin05/opendx-os/blob/main/ROADMAP.md)
theo dõi các phần dự kiến triển khai. Để xem hợp đồng chính xác, dùng
[Tham chiếu](../reference/index.md); để xem các bước thực hiện, dùng
[Tác vụ](../tasks/index.md).

## Lộ trình đọc {#reading-path}

1. Bắt đầu với [Ba tầng](architecture/tiers.md) để nắm cấu trúc tổng thể.
2. Đọc [Capability](building-blocks/capabilities.md) và
   [Ứng dụng](building-blocks/applications.md) để hiểu ứng dụng gồm những gì.
3. Đọc [Mô hình bảo mật](security/index.md) trước khi thiết kế vai trò hoặc
   đánh giá một bản cài đặt.
4. Tiếp tục với nhóm phù hợp công việc của bạn: dữ liệu, trí tuệ nhân tạo,
   control plane hoặc runtime.
5. Xem [Quyết định thiết kế](../adr/index.md) và
   [Anti-pattern](design/anti-patterns.md) trước khi đề xuất thay đổi.

## Các nhóm {#groups}

| Nhóm | Giải đáp | Trang |
| --- | --- | --- |
| [Kiến trúc](architecture/index.md) | Nền tảng được phân tầng ra sao và thành phần nào chạy ở đâu? | [Ba tầng](architecture/tiers.md), [Control plane](architecture/control-plane.md), [Runtime](architecture/runtime.md) |
| [Thành phần nền tảng](building-blocks/index.md) | Một ứng dụng gồm những gì? | [Ứng dụng](building-blocks/applications.md), [Capability](building-blocks/capabilities.md), [Lệnh và trạng thái](building-blocks/commands-and-states.md), [Workflow và sự kiện](building-blocks/workflows-and-events.md), [File](building-blocks/files.md) |
| [Dữ liệu](data/index.md) | Ai sở hữu dữ liệu và dữ liệu thay đổi theo thời gian như thế nào? | [Quyền sở hữu và phiên bản](data/ownership-and-versions.md), [Khái niệm ngữ nghĩa](data/semantic-concepts.md) |
| [Bảo mật](security/index.md) | Ai là người gọi, họ được phép làm gì và hoạt động nào được ghi lại? | [Danh tính](security/identity.md), [Phân quyền](security/authorization.md), [Audit](security/audit.md) |
| [Trí tuệ nhân tạo](intelligence/index.md) | Tri thức, model và Trợ lý phối hợp với nhau như thế nào? | [Nguồn tri thức](intelligence/knowledge-sources.md), [Model và gateway](intelligence/models-and-gateway.md), [Xử lý dữ liệu](intelligence/data-processing.md), [Bộ nhớ của Trợ lý](intelligence/assistant-memory.md) |
| Thiết kế | Vì sao nền tảng được xây dựng như vậy và nên tránh điều gì? | [Quyết định thiết kế](../adr/index.md), [Anti-pattern](design/anti-patterns.md) |
