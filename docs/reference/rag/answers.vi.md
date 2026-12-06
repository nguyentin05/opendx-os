---
title: Câu trả lời từ model
description: Gateway trả lời tùy chọn, trích dẫn và quy tắc xử lý hosted.
diataxis: reference
status: active
last_reviewed: 2026-12-06
source_reviewed: 2026-12-06
---

# Câu trả lời từ model và Assistant

Câu trả lời ứng dụng dùng phạm vi được yêu cầu và bằng chứng hiện tại. Khi
không thể tạo câu trả lời, Workspace vẫn có thể hiển thị kết quả truy xuất mà
người dùng được phép xem. Assistant có thể trả lời câu hỏi tổng quát, yêu cầu
làm rõ hoặc sử dụng các công cụ khả dụng. Mọi khẳng định nội bộ
phải có bằng chứng được cung cấp cho lượt tạo hiện tại; câu trả lời chỉ được
đưa vào trích dẫn từ chính bằng chứng đó.

Trước khi chạy Assistant, dịch vụ chọn các LangChain tools khả dụng cho lượt
đó theo người gọi hiện tại và chính sách xử lý. Cùng một tập tool cung cấp
schema gửi nhà cung cấp, danh sách tên tool được phép và đường thực thi của
harness. Mỗi tool tự kiểm tra tham số và tự mô tả cách dùng. Harness thực thi
tuần tự các lời gọi hợp lệ trong cùng một tin nhắn assistant trong một bước
graph, tối đa phần còn lại của `max_tool_calls_per_turn`; các lời gọi vượt ngân
sách không được thực thi. Vì vậy các lời gọi độc lập chỉ tốn một lần gọi quyết
định và một lần gọi tổng hợp, còn lời gọi phụ thuộc kết quả trước sẽ chờ bước
tiếp theo. Mỗi lời gọi được thực thi ghép 1:1 với kết quả. Lượt tạo cuối cùng
sau lần gọi được phép cuối vẫn có thể dùng kết quả và bộ nhớ đã được cấp
quyền, nhưng không kèm schema tool nào.
Tool tri thức trả về JSON mà model nhìn thấy, cùng một artifact đáng tin cậy
phía server chứa tham chiếu nguồn và bằng chứng trích dẫn tùy chọn; chỉ phần
JSON được ghép vào hội thoại gửi nhà cung cấp, còn artifact không bao giờ đi
vào đầu vào của model. Harness gom kết quả tool thành công và khớp lời gọi vào
tập observation có giới hạn. Các mục được đóng gói đóng góp nguồn và ID trích
dẫn mới. Nguồn đã dùng trong lượt vẫn nằm trong provenance của lượt kể cả khi
observation tương ứng không còn được đóng gói.

Trước mỗi lượt tạo, runtime dựng lại danh mục tri thức trực tiếp cho người gọi
hiện tại. Một tài liệu chỉ được đưa vào khi có active version,
`cap_ai.can_search_source` cho phép người gọi và vai trò đang thực hiện trên
tài liệu và version đó, và `cap_ai.embedding_ready` chấp nhận active version.
Danh mục nhóm tài liệu theo phạm vi: `personal` cho thư viện cá nhân của người
gọi và `app_<application_id>` cho một ứng dụng. Danh mục báo số tài liệu của
từng phạm vi và các chủ đề đã làm sạch hàng đầu trong một bản render có giới
hạn, đồng thời mang một tham chiếu nguồn cho mỗi tài liệu được hiển thị. Một
phạm vi có chủ đề chỉ render nhãn, số tài liệu và chủ đề, ví dụ
`- personal (12 docs): payroll, leave, policy`. Một phạm vi chưa có chủ đề, như
các version còn `PENDING` hoặc bị chính sách `SKIPPED`, fallback sang tối đa ba
tiêu đề đã làm sạch trong ngoặc kép thay vì bị mù, ví dụ
`- app_hr (4 docs): "Leave policy.pdf"; "Handbook.docx"; "Travel.pdf"`. Bản
render là metadata không đáng tin cậy nằm trong trusted instructions. Các tham
chiếu nguồn của danh mục được thêm vào processing context của mọi lượt tạo
Assistant, nhưng bản thân danh mục không bao giờ được ghi vào
`cap_ai.messages`.

Danh mục báo số tài liệu được phép đọc của từng phạm vi và các chủ đề xếp theo
tần suất. Các trường này được suy ra khi tài liệu trở thành READY: một lời gọi
LLM có giới hạn chỉ đọc tiêu đề, các tiêu đề mục và 2.500 ký tự đầu của
version, yêu cầu ba hoặc bốn chủ đề từ khóa ngắn gọn bằng chính ngôn ngữ của
tài liệu, rồi lưu một tóm tắt 300 ký tự và tối đa sáu chủ đề trên version tài
liệu. Tóm tắt được lưu nhưng không hiển thị trong bản render danh mục, nên tiêu
đề tài liệu và do đó tên tệp không đi vào prompt khi đã có chủ đề. Lời gọi được
kiểm tra chính sách và fenced theo version cùng revision embedding; việc bị từ chối ghi
`SKIPPED` và lỗi ghi `FAILED` mà không ảnh hưởng khả năng sẵn sàng. Danh mục chỉ
tổng hợp các dòng người gọi hiện tại được phép đọc, không tự gọi model, và giới
hạn chủ đề cùng ký tự render bằng `ai_kb_catalog_max_topics_per_source` và
`ai_kb_catalog_max_chars`.

Khi danh mục hiện diện, trusted instructions yêu cầu model gọi
`search_knowledge` cho yêu cầu liên quan đến chủ đề trong danh mục, kể cả khi
model đã biết câu trả lời tổng quát. Tool nhận một hoặc nhiều scope ID từ danh
mục trực tiếp. ID rỗng, không xác định hoặc không được phép sẽ fail closed dưới
dạng `TOOL_EXECUTION_ERROR` có thể phục hồi và liệt kê chính xác các phạm vi hợp
lệ của lượt; runtime không bao giờ tin actor hoặc role do model cung cấp. Kết
quả ghi phạm vi và tiêu đề tài liệu cho từng đoạn. Kết quả rỗng nêu các phạm vi
đã tìm và các phạm vi được phép chưa thử, để model có thể thử lại trước khi trả
lời từ kiến thức tổng quát. Các endpoint REST `/search` và `/answers` giữ
nguyên dạng `Scope` cố định (`ALL`, `PERSONAL` hoặc `APP`).

Một tìm kiếm tri thức chỉ đọc có thể tái sử dụng entry khớp chính xác từ
tool-call ledger. Harness kiểm tra lại `can_read` hiện tại, active version của
tài liệu, trạng thái sẵn sàng của embedding và từng citation trước khi dựng
lại items; bất kỳ kiểm tra nào thất bại sẽ fallback sang tìm kiếm trực tiếp.
Items tái sử dụng mang nguồn của chúng vào cùng chính sách xử lý như evidence
mới. Harness không tái sử dụng entry thất bại hoặc hết hạn; ledger chỉ lưu
metadata và tham chiếu, không bao giờ lưu raw chunk. Tool tri thức dùng ledger
version `2`: tham số chuẩn hóa gồm truy vấn, các scope ID duy nhất đã sắp xếp
và giới hạn truy xuất hiện tại, nên thứ tự và scope trùng lặp quy về một entry.

Lỗi tham số hoặc thực thi tool có thể phục hồi được trả lại model dưới dạng
kết quả tool `TOOL_EXECUTION_ERROR` có cấu trúc và vẫn tính vào giới hạn gọi
tool, để model sửa tham số hoặc trả lời an toàn. Lỗi model, policy,
authorization, pairing và recursion vẫn kết thúc lượt ở `UNAVAILABLE`. Mỗi
observation được lưu khi lượt hoàn tất: nguyên văn nếu không vượt
`tool_inline_result_max_bytes`, hoặc stub gọn nếu lớn hơn. Exchange đã lưu mang
tool call ID, tên tool, tham số, source ID, dấu `is_error` và tóm tắt kết quả;
loading dựng lại lời gọi tool cùng kết quả. Các exchange đã chạy trước khi một
bước model sau đó thất bại vẫn được gắn vào lượt, trừ khi thay đổi quyền truy
cập khiến response bị giữ lại. Compaction chạy nền sau khi lượt được lưu, dưới
lock theo từng cuộc trò chuyện và compare-and-set trên con trỏ summary;
`fit_memory` đồng bộ vẫn giới hạn lượt tiếp theo nếu summary nền chưa sẵn sàng.

Tools được cung cấp qua một registry. Mỗi đăng ký khai báo predicate khả dụng
riêng dựa trên session, tác nhân và LLM binding hiện tại; việc nằm trong registry
chỉ quyết định mô hình được cung cấp tool nào. Khi thực thi, harness vẫn kiểm
tra lại quyền truy cập tác nhân, trạng thái sẵn sàng của nguồn và chính sách xử
lý. Skills là lớp hướng dẫn được phát hiện từ YAML frontmatter của `SKILL.md`
đã xác thực. Một skill chỉ được thêm vào trusted instructions khi trigger khớp
với yêu cầu hiện tại và mọi tool nó yêu cầu đều được cung cấp cho session này.
Skills không bao giờ bỏ qua authorization hoặc chính sách xử lý của harness.

Điều kiện dùng bộ nhớ hội thoại được đánh giá tách biệt với việc chọn tool.
Theo chính sách hiện tại, cả bộ nhớ và tool tri thức đều khả dụng với LLM cục
bộ, hoặc với LLM hosted khi bật một trong hai switch hosted knowledge. Mọi
payload vẫn phải qua [chính sách xử lý](authorization.md#model-processing-policy).
Khi cả hai switch đều tắt hoặc thiếu hàng chính sách cho lượt chạy hosted,
Assistant chỉ gửi chỉ dẫn đáng tin cậy và câu hỏi gốc.

Với câu trả lời cuối, model viết trực tiếp Markdown sạch; không có lớp bọc JSON
bên ngoài. Để trích dẫn một đoạn ngay trong câu trả lời, model viết liên kết
Markdown chuẩn `[nhãn ngắn](#cite-<citation_id>)`, dùng tiêu đề mục hoặc tiêu đề
tài liệu làm nhãn và đúng `citation_id` từ kết quả tool. Trusted instructions cấm
viết UUID thô thành văn bản hiển thị, khối văn xuôi `Citations: ...`, hoặc danh
sách `Nguồn tham khảo` hay `References` ở cuối câu trả lời. Workspace hiển thị
liên kết nội tuyến khớp thành một chip bấm được để mở phần xem trước trích dẫn;
khi có ít nhất một liên kết nội tuyến khớp với trích dẫn đã lưu cùng lượt, danh
sách nguồn ở cuối được ẩn đi, còn các lượt cũ không có liên kết nội tuyến vẫn
giữ danh sách đó, đã loại trùng theo tiêu đề tài liệu. Liên kết có ID không nằm
trong trích dẫn của lượt được hiển thị dưới dạng văn bản thường.

Runtime đọc các liên kết `#cite-<uuid>` trong phần văn bản không phải code của
câu trả lời, bỏ qua khối code có rào và code nội tuyến, loại ID trùng, và chỉ
giữ các ID nằm trong bằng chứng đã cung cấp cho lượt tạo cuối. Payload cũ
`{"answer": ..., "citation_ids": [...]}` vẫn được bóc tách để tương thích ngược,
nhưng câu trả lời Markdown thuần không bao giờ cần đến nó. Việc xử lý trích dẫn
theo hướng fail-open: liên kết nội tuyến bị thiếu, không xác định hay không khớp
không bao giờ làm hỏng lượt, và `answer` đã lưu không bao giờ bị viết lại hay cắt
bỏ. Một câu trả lời hợp lệ có thể không có trích dẫn và có thể giải thích một
giới hạn hoặc đặt câu hỏi làm rõ, kể cả sau khi tool trả kết quả rỗng. Runtime
ghi câu trả lời hợp lệ đã hoàn tất là `ANSWERED`. Runtime ghi lỗi thực thi là
`UNAVAILABLE` kèm lý do, gồm cả đầu ra cuối rỗng hoặc sai định dạng và lời gọi
tool không hợp lệ. Provenance đáng tin cậy bao phủ tài liệu nguồn đã dùng trong
lượt, không phụ thuộc vào việc model chọn trích dẫn nào. Mỗi trích dẫn đã lưu
mang `id`, `title`, `snippet`, `url` và `section_path` từ provenance.

Một lần từ chối xử lý đã được xác định có thể dẫn đến một lượt tạo độc lập dưới
operation key riêng. Lượt này chỉ nhận chỉ dẫn đáng tin cậy và câu hỏi gốc, và
dùng cùng định dạng câu trả lời cuối. Lượt này không có tool, lịch sử hội
thoại, truy vấn đã viết lại hoặc bằng chứng truy xuất. Nếu kết quả tool có mục
nhưng không mục nào vừa context làm việc, lượt trả `UNAVAILABLE` với
`MODEL_INPUT_TOO_LARGE`. Nếu không rõ một lời gọi model đã được gửi hay chưa,
lượt đó kết thúc mà không gửi thêm lời gọi model.

Trong [giới hạn context làm việc](../../tasks/administer/ai-models.md#assistant-working-context),
Assistant dùng lại bản tóm tắt cuốn chiếu đã được cấp quyền và các lượt gần đây
đã hoàn tất. Mỗi lượt có thể nén một lần phần tiền tố cũ nhất trong các lượt đã
hoàn tất đủ điều kiện. Quá trình nén bắt đầu theo tỷ lệ trigger đã cấu hình
(mặc định 80%) của một trong hai giới hạn đầu vào và nhắm đến tỷ lệ target đã
cấu hình (mặc định 50%) nếu khả thi. Lịch sử và bằng chứng được đóng gói theo
các đơn vị đầy đủ. Việc tính độ vừa của context trả lời có tính cả schema tool
được cung cấp cho lượt tạo đó. Bản thân lời gọi nén không có tool. Câu hỏi hiện
tại và chỉ dẫn đáng tin cậy được giữ nguyên.
Nếu payload bắt buộc không thể vừa giới hạn, lượt trả `UNAVAILABLE` với
`MODEL_INPUT_TOO_LARGE`. Bản tóm tắt mất mát thông tin hỗ trợ các lượt tiếp
theo và giữ nguồn gốc của dữ liệu đầu vào. Assistant không có tool để truy hồi
các lượt nằm ngoài context làm việc. Xem
[bộ nhớ hội thoại](native-metadata.md#assistant-conversation-memory).

Runtime chỉ gửi dữ liệu model qua Model Gateway đã được kiểm toán. Tạo câu
trả lời, embedding, vision và reranking có slot và quyết định xử lý độc lập.
Cả truy xuất từ vựng và hybrid đều yêu cầu chỉ mục embedding hiện tại hoàn
chỉnh. Câu trả lời ứng dụng có phạm vi cố định có thể trả `SEARCH_ONLY` cùng
bằng chứng sẵn sàng mà người dùng được phép truy cập. Xem
[phản hồi lượt Assistant](../api/capability-routes.md#owner-conversations) và
[Model Gateway](api.md#model-gateway).
