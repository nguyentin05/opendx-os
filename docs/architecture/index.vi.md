---
title: Tổng quan kiến trúc
description: Các tầng, thành phần, mặt phẳng điều khiển và cách các quyết định làm thay đổi các đặc tả hợp đồng.
diataxis: explanation
audience: [evaluator, platform-developer, security-reviewer]
status: active
owner: platform
last_reviewed: 2026-11-23
---


# Tổng quan kiến trúc

OpenDX-OS là một nền tảng có khả năng kết hợp linh hoạt (composable) dành cho các ứng dụng nghiệp vụ. Một ứng dụng khai báo dữ liệu, quyền truy cập, workflow và cấu hình giao diện người dùng trong một gói; nền tảng sẽ tạo và cung cấp ứng dụng mà không cần backend riêng cho từng ứng dụng.

Phần này mô tả kiến trúc và nêu rõ, tại những nội dung cần thiết, thành phần nào đã được triển khai và thành phần nào vẫn đang trong kế hoạch. [Lộ trình phát triển](https://github.com/nguyentin05/opendx-os/blob/main/ROADMAP.md) theo dõi các thành phần đang được lên kế hoạch.

| Trang | Nội dung |
| --- | --- |
| [Ba tầng](tiers.vi.md) | Ranh giới giữa các tầng và sơ đồ tổng thể từ đầu đến cuối |
| [Mặt phẳng điều khiển](control-plane.vi.md) | Operator, quá trình reconcile, nâng cấp và Kubernetes controller |
| [Runtime](runtime.vi.md) | Các dịch vụ trên đường đi của request, capability, lưu trữ và sự kiện |
| [Mô hình bảo mật](security-model.vi.md) | Định danh, phân quyền, phạm vi truy cập và kiểm toán |
| [Các phản mẫu](anti-patterns.vi.md) | Những sai lầm thiết kế thường gặp |

## Ranh giới kiến trúc

- **Tier 1** cung cấp hạ tầng dùng chung trong `platform/`. PostgreSQL, Hasura, Keycloak, `dxos-authz`, APISIX, Kestra, object storage và dịch vụ quét được dùng chung bởi mọi ứng dụng.
- **Tier 2** cung cấp các capability H-P-D-I có thể tái sử dụng trong `capabilities/` và App Shell dựa trên schema trong `workspace-ui/`.
- **Tier 3** đóng gói các khai báo miền nghiệp vụ trong `apps/<app>/manifest.yaml`, `workflows/*.yaml` và `knowledge/*.md`; không có backend riêng cho từng ứng dụng.
- Go `operator/` là mặt phẳng điều khiển nằm ngoài đường đi của request đồng bộ, bao gồm CLI `dxos-operator` (và vòng lặp reconcile của Compose) cùng Kubernetes controller `dxos-controller`. Các ứng dụng đang chạy vẫn tiếp tục cung cấp dịch vụ khi thành phần này dừng hoạt động.
- Việc thêm ứng dụng bằng các capability được hỗ trợ chỉ làm thay đổi gói ứng dụng và cấu hình đã công bố. Một capability mới có thể yêu cầu mở rộng Tier 2 kèm theo thay đổi đặc tả hợp đồng một cách rõ ràng.
- Mã nguồn runtime, cấu hình và DDL bootstrap dùng chung tiếp nhận các định danh từ manifest thay vì phân nhánh theo tên ứng dụng. Tên miền nghiệp vụ xuất hiện trong ví dụ, fixture và kiểm thử không được trở thành danh sách ứng dụng tại thời điểm thực thi.
- Operator tạo DDL cho các bảng miền nghiệp vụ từ manifest. Bootstrap tạo các cấu trúc dùng chung và vùng lưu trữ của những capability được bật. OT sẽ công bố các sự kiện tiêu chuẩn; workflow được khai báo trong ứng dụng sẽ cung cấp ngưỡng và phản hồi nghiệp vụ (cap-data, v1.1.0).

## Các quyết định và thay đổi đặc tả hợp đồng

Các [ADR](../adr/index.vi.md) ghi lại những quyết định đã được chấp thuận cùng cơ sở lập luận; [đặc tả hợp đồng dữ liệu](../reference/data-contracts/index.vi.md) và [tài liệu tham chiếu manifest](../reference/manifest/index.vi.md) mô tả cách áp dụng các quyết định đó hiện nay. ADR 0002 điều chỉnh quyền sở hữu thuộc tính miền nghiệp vụ; ADR 0003 điều chỉnh vùng lưu trữ tùy chọn của capability nhưng vẫn giữ nguyên kiến trúc ba tầng. ADR 0004 giới thiệu controller cho CRD `DXApplication`. ADR 0005 quy định mỗi bản cài đặt chỉ phục vụ một tổ chức, đồng thời cô lập ứng dụng và phòng ban. ADR 0006 quy định logic ứng dụng phải nằm trong các khai báo. ADR 0007 quy định xác thực được thực hiện trong Keycloak và phân quyền được thực hiện trong nền tảng. ADR 0008 cho phép một ứng dụng khai báo nhiều bảng. ADR 0009 thiết lập ranh giới định danh và nguồn dữ liệu cho RAG gốc.

Đối với một thay đổi được đề xuất, hãy xác định các quyết định đã được chấp thuận có liên quan và những đặc tả hợp đồng, thành phần cung cấp dữ liệu, thành phần sử dụng dữ liệu, ví dụ và migration dữ liệu bị ảnh hưởng. Khi thay đổi một quyết định đã được chấp thuận, hãy ghi lại quyết định thay thế trong ADR và nêu rõ quyết định trước đó bị thay thế. Cập nhật các đặc tả hợp đồng hiện hành cùng những thành phần sử dụng bị ảnh hưởng trong phạm vi thay đổi; ghi nhận các công việc đang chờ xử lý nếu việc triển khai được thực hiện riêng. Chỉ riêng ngày cập nhật mới hơn hoặc mã nguồn có nội dung khác biệt không đủ để ghi đè một yêu cầu đã được chấp thuận. Hãy chỉ rõ các nguồn thông tin mâu thuẫn và đối chiếu chúng với yêu cầu đã thống nhất; chỉ đặt câu hỏi khi lựa chọn về sản phẩm hoặc kiến trúc vẫn chưa được xác định.

## Kiểm chứng kiến trúc

Kiểm chứng khả năng tích hợp một ứng dụng ngoài ba ứng dụng ví dụ mà không cần chỉnh sửa Core, khả năng vận hành runtime khi Operator đã dừng, khả năng vô hiệu hóa capability và quá trình reconcile trên nhiều ứng dụng cùng chia sẻ tài nguyên. Kiểm tra các phụ thuộc vòng và tình trạng logic miền nghiệp vụ bị đưa vào mã nguồn dùng chung. Khi báo cáo một phát hiện, hãy nêu rõ vị trí, tình huống gây lỗi, mức độ ảnh hưởng và hướng khắc phục theo [hướng dẫn kiểm chứng](../contribute/verification.vi.md).
