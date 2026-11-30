# Chính sách bảo mật

**Tiếng Việt** | [English](SECURITY.en.md)

## Các phiên bản được hỗ trợ

Bản sửa lỗi bảo mật được thực hiện trên `main` và phát hành trong phiên bản kế
tiếp. Chỉ bản phát hành mới nhất nhận bản sửa; hãy nâng cấp lên bản đó trước khi
báo cáo một vấn đề tìm thấy ở phiên bản cũ hơn.

| Phiên bản | Được hỗ trợ |
| :--- | :--- |
| Bản phát hành mới nhất | Có |
| Các bản phát hành cũ hơn | Không |
| `main` | Có |

Các bản phát hành của OpenDX-OS trước 1.0.0 là bản phát triển. Đọc
[hướng dẫn cài đặt](https://nguyentin05.github.io/opendx-os/operations/installation/)
trước khi mở một bản cài đặt cho người khác truy cập.

## Báo cáo lỗ hổng

Không báo cáo lỗ hổng bảo mật qua issue, pull request công khai trên GitHub hay
qua Discord.

Hãy báo cáo qua
[tính năng báo cáo lỗ hổng riêng tư của GitHub](https://github.com/nguyentin05/opendx-os/security/advisories/new).
Cung cấp càng nhiều thông tin sau càng tốt:

- Thành phần bị ảnh hưởng và phiên bản hoặc commit
- Các bước tái hiện, hoặc mã minh hoạ (proof of concept)
- Mức độ ảnh hưởng, ví dụ đến phân quyền, cách ly dữ liệu giữa phòng ban hay
  người dùng, cách ly tệp chờ quét, hoặc tính toàn vẹn của nhật ký kiểm toán
- Đề xuất cách sửa hoặc giảm thiểu, nếu có

## Quy trình xử lý

- Chúng tôi xác nhận đã nhận báo cáo trong vòng 48 giờ.
- Chúng tôi xác định vấn đề có phải lỗ hổng hay không và thông báo cho bạn
  trong suốt quá trình sửa.
- Chúng tôi thống nhất ngày công bố với bạn, phát hành security advisory khi
  bản sửa được phát hành, và ghi nhận đóng góp của bạn trừ khi bạn muốn ẩn
  danh.

Vui lòng cho chúng tôi thời gian hợp lý để phát hành bản sửa trước khi công bố
vấn đề.

## Mô hình bảo mật

Các yêu cầu bảo mật và kịch bản nghiệm thu được định nghĩa trong
[tiêu chí bảo mật và nghiệm thu](https://nguyentin05.github.io/opendx-os/reference/security/).
Mỗi bản phát hành nêu rõ những kịch bản đã được kiểm chứng; một yêu cầu được mô
tả trong tài liệu không có nghĩa là nó đã được kiểm chứng trên mọi bản triển
khai.
