---
title: Giới thiệu
description: OpenDX-OS là gì, mang lại gì và bắt đầu từ đâu.
diataxis: tutorial
audience: [evaluator, operator, app-author]
status: active
owner: platform
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Giới thiệu

OpenDX-OS là nền tảng ghép thành phần cho các ứng dụng nghiệp vụ nội bộ. Một
ứng dụng là một gói khai báo — dữ liệu, quyền, workflow và cấu hình giao diện —
và nền tảng sinh ra rồi phục vụ ứng dụng đó mà không cần backend riêng. Các ứng
dụng dùng chung hạ tầng và năng lực thay vì tự xây lại.

Nền tảng có ba tầng:

- **Tầng 1** là hạ tầng dùng chung: PostgreSQL, Hasura, Keycloak, `dxos-authz`,
  APISIX, Kestra, object storage và quét mã độc.
- **Tầng 2** là các capability service dùng lại được (Human, Process, Data,
  Intelligence) và App Shell điều khiển bằng schema.
- **Tầng 3** là gói ứng dụng: manifest, workflow tùy chọn và tri thức tùy chọn.
  Gói này không chứa mã service.

Operator viết bằng Go nằm ngoài đường đi của request. Nó kiểm tra và lập kế
hoạch cho một gói, sinh DDL và quyền Hasura, rồi cài, nâng cấp hoặc gỡ gói. Khi
Operator dừng, các ứng dụng đã cài vẫn tiếp tục phục vụ.

## Bạn có thể làm gì

- Cài stack trên một máy và duyệt một đề nghị mua sắm trong tổ chức demo.
- Thêm một ứng dụng bằng cách khai báo bảng, vai trò, lệnh và màn hình.
- Gắn tri thức cho ứng dụng, hoặc cấp cho một người thư viện riêng và Trợ lý.
- Vận hành cùng nền tảng đó bằng Docker Compose hoặc trên Kubernetes.

Dự án đang được phát triển. Một số contract đã triển khai, một số còn trong kế
hoạch; mỗi trang nói rõ phần nào là phần nào. [Lộ trình](https://github.com/nguyentin05/opendx-os/blob/main/ROADMAP.md)
theo dõi các phần còn trong kế hoạch.

## Bắt đầu từ đây

1. [Cài đặt OpenDX-OS](installation.md) trên một máy với Docker Compose.
2. [Hoàn thành đề nghị đầu tiên](quickstart.md): tạo dữ liệu demo, đăng nhập, gửi
   và duyệt một đề nghị mua sắm.

Cả hai trang đều cần Docker và Docker Compose. Không cần biết trước về dự án.

## Đi tiếp ở đâu

| Bạn muốn | Đọc |
| --- | --- |
| Hiểu thiết kế trước khi dùng | [Khái niệm](../concepts/index.md) |
| Tự xây một ứng dụng từng bước | [Hướng dẫn từng bước](../tutorials/index.md) |
| Làm một việc cụ thể | [Tác vụ](../tasks/index.md) |
| Tra một contract, trường hoặc lệnh | [Tham chiếu](../reference/index.md) |
| Đọc một quyết định và lý do | [Quyết định thiết kế](../adr/index.md) |
| Thay đổi chính nền tảng | [Đóng góp](../contribute/index.md) |
