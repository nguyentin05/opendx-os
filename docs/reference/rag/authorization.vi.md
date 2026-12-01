---
title: Phân quyền RAG
description: Cơ chế phân quyền truy cập nguồn dữ liệu và mô hình định danh dành cho RAG gốc.
diataxis: reference
status: active
last_reviewed: 2026-11-24
source_reviewed: 2026-11-24
---


# Phân quyền RAG và độ tin cậy của source

## Quyền truy cập tài liệu {#document-access}

Core quản lý trạng thái ACTIVE của người dùng, tư cách thành viên vai trò, các capability được kích hoạt và các ứng dụng ở trạng thái Ready. Việc đọc source của ứng dụng yêu cầu một vai trò do ứng dụng quản lý đáp ứng điều kiện và nằm trong giới hạn được quy định bởi manifest. Chế độ RESTRICTED cũng yêu cầu quyền được cấp cho người dùng được chỉ định, áp dụng cho source incarnation và authorization generation hiện tại. Quyền MANAGE được kiểm tra độc lập và không mặc nhiên cấp quyền READ. Việc truy cập dữ liệu tri thức cá nhân yêu cầu đúng chủ sở hữu hiện tại và thư viện vẫn đáp ứng các điều kiện truy cập. Platform Admin không được bỏ qua bất kỳ cơ chế phân quyền nào trong hai luồng này.

Hoạt động tìm kiếm áp dụng việc kiểm tra quyền hạn đối với source và trạng thái sẵn sàng của embedding trước khi xếp hạng theo từ vựng hoặc vector, đồng thời kiểm tra lại cả hai trước khi trả về nội dung. Điều kiện kiểm tra trạng thái sẵn sàng tương tự cũng được áp dụng cho việc xem trước trích dẫn trực tiếp và tái sử dụng bộ nhớ của Assistant. Việc truy cập tệp gốc kiểm tra độc lập version hiện tại của source và quyền truy cập, không phụ thuộc vào embedding. Khi Core công bố một generation khác hoặc thu hồi một ứng dụng, version đã được lập chỉ mục trước đó sẽ ngay lập tức không còn đáp ứng điều kiện truy cập.

## Lựa chọn source của Assistant và bản ghi hội thoại lịch sử {#assistant-source-selection-and-historical-transcripts}

Với mỗi ứng dụng chứa source, Assistant phân giải các vai trò đáp ứng điều kiện từ tư cách thành viên Core hiện tại của người gọi. Công cụ tìm kiếm của Assistant có thể thu hẹp kết quả vào dữ liệu cá nhân hoặc một ứng dụng cụ thể. Các tin nhắn lịch sử chỉ hiển thị với chủ sở hữu của chúng. Các thao tác đọc hiện tại và việc gửi dữ liệu nguồn gốc ra ngoài cho mô hình đều phải xác thực lại quyền truy cập. Ngữ cảnh được tạo ra từ nguồn đã bị thu hồi quyền hoặc không thể chứng minh nguồn gốc sẽ bị loại bỏ trước khi tái sử dụng. Quyền truy cập một tin nhắn lịch sử không đồng nghĩa với quyền truy cập trích dẫn trực tiếp.

## Quyền hạn của dịch vụ và database {#service-and-database-authority}

Các tài khoản đăng nhập của API, worker, dispatcher và broker được tách biệt. Quyền truy cập Core sử dụng các quyền SQL có phạm vi hẹp hoặc các hàm xác định quyền hạn đối với source. Go File Service phục vụ dữ liệu dạng byte riêng tư bằng danh tính worker đã được xác minh, delegation có cơ chế fencing và các bước kiểm tra trực tiếp quyền truy cập tệp chỉ dành cho chủ sở hữu. Dispatcher sử dụng danh tính dịch vụ riêng và outbox publication hiện có của Core. Các đường dẫn nội bộ nằm ngoài phạm vi định tuyến công khai của APISIX.

## Chính sách xử lý mô hình {#model-processing-policy}

Hai tùy chọn bật chức năng knowledge hosted ở phạm vi toàn bộ bản cài đặt chi phối việc chấp nhận xử lý dữ liệu bằng mô hình; cả bốn mục đích xử lý và mọi ứng dụng đều sử dụng chung các tùy chọn này. Xử lý cục bộ cho phép mọi ngữ cảnh có classification đã biết và không rỗng. Xử lý hosted chỉ cho phép ngữ cảnh chỉ chứa QUERY; dữ liệu PERSONAL khi xử lý hosted yêu cầu `allow_hosted_personal`, còn dữ liệu APPLICATION yêu cầu `allow_hosted_application`. Ngữ cảnh hỗn hợp yêu cầu phải được cho phép đối với tất cả các classification có trong ngữ cảnh, và QUERY không thể ghi đè việc từ chối đối với một source. Cả hai cờ đều mặc định là false và nếu thiếu bản ghi thiết lập, hệ thống sẽ từ chối xử lý knowledge hosted.

Bảng này chỉ quy định việc chấp nhận xử lý dữ liệu bằng mô hình. Quyền hạn hiện tại của tác nhân hoặc job, quyền READ và trạng thái sẵn sàng trực tiếp của source, thông tin nguồn gốc, liên kết model hợp lệ, bảo mật của đích nhận và cơ chế bảo vệ chống phát lại operation vẫn phải được áp dụng. Nếu có điều kiện từ chối áp dụng, điều kiện đó sẽ được ưu tiên. Platform Admin hiện tại đăng ký endpoint của provider; việc đăng ký này xác định thẩm quyền đối với đích nhận, nhưng bản thân nó không cấp quyền gửi dữ liệu của tenant. Trước khi gửi thông tin xác thực hoặc nội dung, hệ thống phải thực thi các giới hạn về mục đích xử lý, URL transport chính xác, kết nối được ghim DNS, quy tắc phân loại địa chỉ và không cho phép chuyển hướng. Một quyết định đã lỗi thời không thể cấp quyền cho lần gửi tiếp theo: gateway kiểm tra lại điều kiện chấp nhận dưới shared lock ngay trước khi thực hiện transport. Xem [ADR 0014](../../adr/0014-global-model-processing-policy.md).

Operation key được lưu trữ bền vững bảo vệ hệ thống khỏi việc phát lại sau khi xảy ra trạng thái không chắc chắn. Không thực hiện lần gửi thứ hai cho cùng key, kể cả khi retry từ task executor, SDK hoặc graph. Provider key được mã hóa trong PostgreSQL và chỉ cho phép ghi qua API, không cho phép đọc lại. [Quản trị mô hình](../../tasks/administer/ai-models.md).