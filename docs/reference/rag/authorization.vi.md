---
title: Phân quyền RAG
description: Cơ chế phân quyền nguồn tri thức và mô hình định danh cho RAG gốc.
diataxis: reference
status: active
last_reviewed: 2026-12-03
source_reviewed: 2026-12-03
---

# Phân quyền RAG và độ tin cậy của nguồn

## Quyền truy cập tài liệu {#document-access}

Core sở hữu trạng thái ACTIVE của người dùng, tư cách thành viên vai trò, các
capability được bật và các ứng dụng ở trạng thái Ready. Việc đọc nguồn ứng dụng
yêu cầu một vai trò do ứng dụng sở hữu, đáp ứng điều kiện và nằm trong giới hạn
của manifest. Chế độ RESTRICTED cũng yêu cầu quyền được cấp cho người dùng được
nêu tên, tương ứng với access epoch hiện tại của tài liệu và generation chính
sách của ứng dụng. MANAGE được kiểm tra độc lập và không cấp quyền READ. Để
truy cập tri thức cá nhân, người gọi phải là chủ sở hữu hiện tại và vẫn đủ điều
kiện dùng thư viện. Platform operator không được bỏ qua cơ chế nào trong hai
luồng này.

Tìm kiếm áp dụng thẩm quyền nguồn và trạng thái sẵn sàng của embedding trước
khi xếp hạng từ vựng hoặc vector, rồi kiểm tra lại cả hai trước khi trả nội
dung. Cùng điều kiện sẵn sàng đó được áp dụng cho bản xem trước trích dẫn trực
tiếp và việc Assistant tái sử dụng bộ nhớ. Tệp gốc kiểm tra phiên bản nguồn và
thẩm quyền trực tiếp độc lập với embedding. Khi rút ứng dụng, các nguồn của ứng
dụng đó lập tức bị loại khỏi truy xuất. Thay đổi chính sách cập nhật điều kiện
đủ vai trò hiện tại và vô hiệu hóa các grant được cấp cho người dùng trước đó.

## Lựa chọn nguồn của Assistant và bản ghi hội thoại lịch sử {#assistant-source-selection-and-historical-transcripts}

Assistant phân giải các vai trò đủ điều kiện từ tư cách thành viên Core hiện
tại của người gọi cho từng ứng dụng nguồn. Công cụ tìm kiếm có thể thu hẹp kết
quả vào dữ liệu cá nhân hoặc một ứng dụng. Tin nhắn lịch sử chỉ hiển thị với
chủ sở hữu. Các thao tác đọc hiện tại và việc gửi dữ liệu mô hình ra ngoài xác
thực lại nguồn gốc đã lưu. Ngữ cảnh được tạo ra từ nguồn đã bị thu hồi quyền
hoặc không chứng minh được sẽ bị loại bỏ trước khi tái sử dụng. Quyền xem tin
nhắn lịch sử không cấp quyền truy cập trích dẫn trực tiếp.

Nếu bất kỳ nguồn nào trong bản tóm tắt không còn đủ điều kiện, Assistant loại
bỏ toàn bộ bản tóm tắt và xem xét các lượt đủ điều kiện sau con trỏ phạm vi bao
phủ của bản tóm tắt đó. Quá trình tạo câu trả lời thông thường và rút gọn hội
thoại mang theo nguồn gốc của toàn bộ bộ nhớ được đưa vào. Truy vấn tìm kiếm
dẫn xuất và các bước tạo câu trả lời sau đó giữ nguồn gốc của các nguồn đã
từng được cung cấp cho model, kể cả khi observation tương ứng không còn được
đóng gói.

Capability của lượt quyết định tool nào được gọi và bộ nhớ có được dùng hay
không. Tool tri thức kiểm tra lại tính khả dụng hiện tại và revision LLM đã ghim
trước khi truy xuất. Gateway kiểm tra độc lập việc cho phép xử lý trước mỗi lần
gửi. Gateway áp dụng rào chắn tri thức hosted cho quá trình tạo câu trả lời của
lượt có bật tìm kiếm tri thức hoặc bộ nhớ, cũng như cho rút gọn và truy xuất dẫn
xuất, kể cả khi payload không có tham chiếu nguồn. Việc một tool hiển thị với
model không cấp quyền truy cập nguồn hay quyền xử lý nào. Mọi tool sau này gửi
dữ liệu nghiệp vụ đến model phải mang nguồn gốc đáng tin cậy và tuân theo chính
sách xử lý áp dụng. Khi khôi phục sau khi chính sách từ chối, chỉ dùng câu hỏi
ban đầu của người gọi và chỉ dẫn đáng tin cậy. Xem
[Hành vi của Assistant](answers.md).

## Thẩm quyền của dịch vụ và cơ sở dữ liệu {#service-and-database-authority}

Thông tin đăng nhập của API, worker và broker được tách biệt. Quyền truy cập
Core dùng các quyền SQL giới hạn chặt và các hàm xác định thẩm quyền nguồn.
File Service phục vụ byte dùng cho ingestion sau khi kiểm tra danh tính worker,
lease chính xác và metadata tệp gốc. Route tệp gốc của ứng dụng kiểm tra quyền
READ trực tiếp với cap-ai trước và sau khi lấy object. Các đường dẫn nội bộ
nằm ngoài route công khai của APISIX.

## Chính sách xử lý model {#model-processing-policy}

Hai switch áp dụng toàn bộ bản cài đặt trong `cap_ai.processing_settings`,
`allow_hosted_personal` và `allow_hosted_application`, điều khiển việc chấp nhận
xử lý bằng model. Cả bốn mục đích (LLM, EMBEDDING, VLM và RERANKER) cùng dùng
các switch này cho mọi ứng dụng:

| Lớp dữ liệu | Model cục bộ | Model hosted |
| --- | --- | --- |
| QUERY | Cho phép | Cho phép |
| PERSONAL | Cho phép | Cho phép khi `allow_hosted_personal` là true |
| APPLICATION | Cho phép | Cho phép khi `allow_hosted_application` là true |

Ngữ cảnh rỗng hoặc lớp dữ liệu không xác định bị từ chối ở cả hai chế độ.
Ngữ cảnh kết hợp phải được cho phép đối với mọi lớp dữ liệu có trong đó; QUERY
không thể ghi đè một nguồn bị từ chối. Cả hai switch mặc định là false; nếu
thiếu dòng thiết lập thì tri thức hosted bị từ chối.

Bảng này chỉ quy định việc chấp nhận xử lý bằng model. Thẩm quyền hiện tại của
tác nhân hoặc job, quyền READ và trạng thái sẵn sàng trực tiếp của nguồn, nguồn
gốc, liên kết model hợp lệ, bảo mật của đích nhận và cơ chế chống phát lại
operation vẫn phải được áp dụng. Điều kiện từ chối đang áp dụng sẽ được ưu
tiên. Platform operator hiện có đăng ký endpoint của provider; việc đăng ký đó
xác lập thẩm quyền của đích nhận, nhưng tự nó không cho phép gửi dữ liệu tenant.
Trước khi gửi thông tin xác thực hoặc nội dung, phải thực thi giới hạn mục
đích, URL transport chính xác, kết nối ghim DNS, quy tắc phân lớp địa chỉ và
không chuyển hướng. Quyết định cũ không thể cấp quyền cho lần gửi sau: gateway
kiểm tra lại điều kiện chấp nhận dưới shared lock ngay trước khi truyền dữ
liệu. Xem [ADR 0014](../../adr/0014-global-model-processing-policy.md).

Operation key được lưu bền vững để bảo vệ chống phát lại sau khi kết quả không
chắc chắn. Không gửi lần thứ hai cho cùng key sau một kết quả không chắc chắn,
kể cả khi retry từ task executor, SDK hoặc graph. Một từ chối dứt khoát từ nhà
cung cấp thì khác: gateway có thể gửi lại trong cùng key, tối đa hai lần, và ghi
cuộc gọi là chưa gửi vì chưa có gì được xử lý. Provider key được mã hóa trong
PostgreSQL và chỉ có thể ghi qua API, không thể đọc lại. Xem
[Quản trị model](../../tasks/administer/ai-models.md).
