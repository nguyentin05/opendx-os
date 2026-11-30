---
title: Quản lý provider động
description: Các endpoint được đăng ký ở cấp workspace là cơ sở xác định đích đến, không cần danh sách cho phép ở cấp deployment.
diataxis: explanation
audience: [platform-developer, security-reviewer]
status: active
owner: platform
last_reviewed: 2026-11-28
---

# ADR 0012: Quản lý provider động

**Trạng thái:** Đã chấp thuận

**Ngày:** 2026-11-28

Workspace AI Management là giao diện duy nhất dùng để cấu hình provider. Platform Admin hiện tại có thể đăng ký URL cơ sở của dịch vụ hosted hoặc local, đăng ký và kiểm tra một mô hình, liên kết mô hình với slot tương ứng và phê duyệt chính sách xử lý mà không cần chỉnh sửa các thiết lập môi trường hoặc triển khai lại hệ thống. Registry provider là cơ sở có thẩm quyền xác định đích đến: endpoint và môi trường thực thi của một provider là bất biến. Vì vậy, khi thay thế một đích đến, cần tạo provider mới, phiên bản mô hình mới và quyết định chính sách áp dụng tương ứng.

Quá trình đăng ký xác thực URL HTTP(S) tuyệt đối và mọi địa chỉ literal chuẩn tắc nếu có. Endpoint hosted bắt buộc sử dụng HTTPS và địa chỉ literal có thể định tuyến toàn cục; endpoint local cho phép HTTP hoặc HTTPS và địa chỉ literal thuộc dải riêng tư hoặc loopback. Các dạng biểu diễn số không chuẩn tắc của hostname sẽ được phát hiện thông qua bước kiểm tra địa chỉ sau khi phân giải tại thời điểm điều phối. Các hostname và địa chỉ IP của dịch vụ metadata, thông tin userinfo, query, fragment, các trường hợp mã hóa hoặc đường dẫn có cách diễn giải không rõ ràng, cổng không hợp lệ, khoảng trắng và dấu gạch chéo ở cuối URL đều bị từ chối. Một hostname hợp lệ về mặt cú pháp vẫn có thể được đăng ký ngay cả khi DNS hoặc dịch vụ tương ứng không khả dụng; việc phân giải thực tế sẽ được xác thực trước mỗi lần điều phối.

Quá trình điều phối tiếp tục duy trì các biện pháp bảo vệ ở tầng truyền tải hiện có. Mọi địa chỉ sau khi phân giải phải phù hợp với loại môi trường thực thi: hosted yêu cầu địa chỉ unicast có thể định tuyến toàn cục; local yêu cầu địa chỉ thuộc các dải riêng tư và loopback. Các địa chỉ IPv4-mapped IPv6 được chuẩn hóa trước khi phân loại. Các kết quả phân giải hỗn hợp, kết quả rỗng, địa chỉ metadata, link-local, unspecified, multicast, reserved và broadcast đều bị từ chối trước khi truyền dữ liệu ra ngoài. Gateway cố định địa chỉ đã được xác thực, giữ nguyên danh tính host ban đầu để xác thực TLS, chỉ cho phép phương thức POST đến origin và path đã cấu hình, đồng thời từ chối redirect và các proxy được thiết lập ngầm định từ môi trường.

`AI_HOSTED_MODEL_ENDPOINTS` và `AI_LOCAL_MODEL_ENDPOINTS` bị loại bỏ mà không có alias hoặc danh sách cho phép thay thế. Các giá trị còn tồn tại trong bản cài đặt cũ sẽ không có tác dụng. Master key của mô hình, cơ chế mã hóa thông tin xác thực và chính sách xử lý theo data class vẫn được tách biệt khỏi việc lựa chọn đích đến: đăng ký cho phép lựa chọn một đích đến, chứ không cấp quyền gửi dữ liệu QUERY, PERSONAL hoặc APPLICATION đến đó. [ADR 0014](0014-global-model-processing-policy.vi.md) thay thế cơ chế phê duyệt xử lý theo từng phiên bản và từng mục đích bằng hai tùy chọn bật/tắt xử lý tri thức hosted trên toàn bộ bản cài đặt; việc liên kết một mô hình hosted vẫn là quyết định lựa chọn đích đến, trong khi một lớp dữ liệu tri thức bị vô hiệu hóa vẫn sẽ chặn nguồn dữ liệu tương ứng. Probe tổng hợp vẫn chỉ dành cho admin và không chứa dữ liệu của tenant.

Một Platform Admin đáng tin cậy có thể điều hướng lưu lượng truy cập đến một endpoint nội bộ không phải là dịch vụ mô hình. Vì vậy, xác thực cú pháp và địa chỉ ở cấp ứng dụng không thể phân biệt được hai loại endpoint này, đồng nghĩa với việc đây chưa phải cơ chế cô lập SSRF hoàn chỉnh. Thay đổi về phê duyệt endpoint này thay thế một phần danh sách cho phép endpoint ở cấp cài đặt trong [ADR 0011](0011-python-intelligence-runtime.vi.md). Các quyết định trong ADR 0011 về topology runtime, mã hóa thông tin xác thực, phê duyệt phiên bản chính xác và sổ ghi nhận thao tác vẫn tiếp tục được áp dụng; các điều khoản về tài liệu, secrets và truyền tải không thay đổi. Các deployment production nên phân đoạn mạng và giới hạn lưu lượng đi ra bằng các biện pháp kiểm soát ở cấp hạ tầng. Quyết định này không bổ sung tính năng cấu hình nào cho mục đích đó.