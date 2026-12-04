---
title: Bộ nhớ của Assistant
description: Cách Assistant dùng tools và memory hội thoại được phép dùng trong một working context có giới hạn.
diataxis: explanation
status: active
last_reviewed: 2026-12-03
source_reviewed: 2026-12-03
---

# Bộ nhớ của Assistant

Assistant là một Agent đa năng: có thể trả lời trực tiếp, hỏi lại để làm rõ
hoặc dùng tools. Runtime chọn các LangChain tools khả dụng cho từng lượt và
thực thi chúng qua LangGraph `ToolNode`. Tìm kiếm tri thức là tool tích hợp sẵn
hiện có. Việc memory có được dùng hay không được đánh giá riêng, không phụ
thuộc vào tool nào khả dụng.

Tools đến từ một registry. Mỗi đăng ký khai báo predicate khả dụng riêng dựa
trên session, tác nhân và LLM binding hiện tại, nên registry chỉ quyết định mô
hình được cung cấp tool nào; khi thực thi vẫn kiểm tra lại quyền truy cập và
chính sách xử lý. Skills là lớp prompt lưu trong `SKILL.md` với YAML frontmatter
đã xác thực (`name`, `trigger`, `requires_tools`). Một skill chỉ được thêm khi
trigger khớp với yêu cầu và mọi tool mà nó yêu cầu đều khả dụng. Skills không
thể bỏ qua authorization của harness. Một tìm kiếm tri thức chỉ đọc có thể tái
sử dụng entry khớp chính xác từ tool-call ledger sau khi kiểm tra lại quyền,
active version, readiness và citation; mọi miss đều fallback sang tìm kiếm
trực tiếp.

Assistant giữ ba loại dữ liệu hội thoại:

- **transcript**: các tin nhắn gốc, chỉ chủ cuộc trò chuyện nhìn thấy
- **working context**: nội dung một cuộc gọi mô hình thực tế nhận, giới hạn bởi
  một ngưỡng trên toàn cài đặt
- **rolling summary**: bản thay thế gọn cho các lượt cũ, mang provenance của mọi
  nội dung tạo ra bản tóm tắt.

## Một lượt {#one-turn}

```mermaid
flowchart TD
    Q["Question"] --> C["Select tools and check memory eligibility"]
    C --> M["Generate with permitted context"]
    M -->|"Offered tool call, up to two"| T["ToolNode"]
    T -->|"Authorized observations"| M
    M -->|"Valid final answer"| A["ANSWERED"]
    M -->|"Execution failure"| U["UNAVAILABLE"]
    A --> F["Recheck access and store the turn"]
    U --> F
```

## Giới hạn ngữ cảnh làm việc {#the-working-context-limit}

Working context gồm câu hỏi hiện tại, trusted instructions, memory được phép
dùng, cùng tool definitions và observations mà cuộc gọi mô hình đó sử dụng.
Tool definitions chiếm chỗ trong lúc mô hình còn được gọi các tool đó. Sau lần
gọi tool thứ hai, mô hình vẫn có thể tổng hợp câu trả lời từ các observations
đã được cấp quyền. Assistant xếp các tin nhắn và đoạn văn theo đơn vị nguyên
vẹn để mỗi phần giữ được ý nghĩa và provenance. Xem
[cài đặt context](../../tasks/administer/ai-models.md#assistant-working-context)
và [quy tắc xếp context](../../reference/rag/answers.md).

## Tóm tắt tuần hoàn {#rolling-summaries}

Khi cuộc trò chuyện tiến gần giới hạn context, Assistant có thể gộp các lượt
cũ được phép dùng vào một rolling summary. Việc này chừa chỗ cho các lượt gần
đây và kết quả tool. Checkpoint ghi lại các lượt mà nó bao phủ và các nguồn đã
đóng góp vào nó. Chủ sở hữu vẫn thấy transcript gốc. Compaction chạy nền sau
khi lượt được lưu, dưới lock theo từng cuộc trò chuyện và compare-and-set trên
con trỏ summary; `fit_memory` đồng bộ vẫn giới hạn lượt tiếp theo.
[Hợp đồng memory hội thoại](../../reference/rag/native-metadata.md#assistant-conversation-memory)
định nghĩa checkpoint và các kiểm tra điều kiện cho câu trả lời hiện tại lẫn
câu trả lời cũ.

## Provenance và cấp quyền lại {#provenance-and-re-authorization}

Mỗi lượt được ghi nhớ và mỗi summary ghi lại phiên bản tài liệu mà nội dung dựa
vào. Trước khi Assistant tái sử dụng memory, nó kiểm tra từng mục theo quyền
truy cập hiện tại của caller và trạng thái sẵn sàng của nguồn:

- lượt được ghi nhớ có nguồn không còn đọc được sẽ bị bỏ qua;
- summary có bất kỳ nguồn nào không đọc được sẽ bị bỏ **toàn bộ**, vì không thể
  tách lại văn bản thành từng phần theo nguồn gốc.

Memory còn mang provenance tiếp sang các bước sau. Một tìm kiếm mà mô hình yêu
cầu sau khi đọc memory, summary được viết từ đó và bước sinh cuối cùng đều mang
các lớp của các nguồn, nên [chính sách xử lý](data-processing.md) áp dụng cho
memory như đối với evidence mới.

## Câu trả lời dựa trên bằng chứng và trích dẫn {#grounded-answers-and-citations}

Mô hình soạn một câu trả lời không rỗng và có thể trích dẫn evidence mà nó nhận
được trong bước sinh cuối cùng. Backend ghi lại kết quả thực thi. Một câu hỏi
làm rõ hoặc một lời giải thích giới hạn vẫn là lượt `ANSWERED`, kể cả khi tool
không tìm thấy đoạn phù hợp. Tuyên bố nội bộ vẫn phải dựa trên evidence hiện
hành. Mỗi bản xem trước trích dẫn kiểm tra quyền truy cập hiện tại.
[Hợp đồng câu trả lời](../../reference/rag/answers.md) định nghĩa định dạng đầu
ra của mô hình và cách lọc trích dẫn.

## Kết quả {#outcomes}

Lỗi thực thi trả về `UNAVAILABLE` kèm reason. Khi chính sách xử lý từ chối,
Assistant có thể thực hiện một lần thử tách biệt chỉ với trusted instructions
và câu hỏi gốc của caller. Thay đổi quyền truy cập có thể khiến response bị giữ
lại khi lưu hoặc khi phát lại.
[Conversation API](../../reference/api/capability-routes.md#owner-conversations)
định nghĩa cách phát lại và khả năng tương thích với response cũ.

## Tiêu đề được sinh tự động {#generated-titles}

Cuộc trò chuyện mới bắt đầu với tiêu đề mặc định, **Private conversation** hoặc
dạng tiếng Việt **Cuộc trò chuyện riêng**. Sau lượt trả lời đầu tiên đủ điều
kiện, Assistant yêu cầu cùng revision `LLM` chạy ngầm để tạo tiêu đề từ câu hỏi
đầu tiên bằng ngôn ngữ của câu hỏi. Tiêu đề chỉ được chấp nhận khi là một dòng
văn bản thuần tối đa 60 ký tự, không markup, không địa chỉ email, số dài,
identifiers hoặc links, và chỉ khi cuộc trò chuyện vẫn giữ tiêu đề mặc định.
Nếu không, tiêu đề mặc định được giữ nguyên.

## Ví dụ {#example}

Một planner hỏi: "Những nhà cung cấp nào trong danh sách được duyệt giao bạc
đạn?" Assistant tìm kiếm, trích dẫn danh sách nhà cung cấp được duyệt (nguồn
ứng dụng) và trả lời câu hỏi. Sau mười lượt, cuộc trò chuyện gần giới hạn và
các lượt đầu được gộp thành một summary ghi danh sách nhà cung cấp là nguồn.

Sau đó planner mất vai trò ứng dụng cấp quyền xem danh sách nhà cung cấp. Trong
lượt tiếp theo, summary bị bỏ toàn bộ và các lượt đã ghi nhớ có dùng danh sách
cũng bị bỏ qua. Assistant không thể nhớ danh sách nói gì nữa, và trích dẫn cũ
mở ra với trạng thái "not found". Transcript vẫn hiển thị các tin nhắn trước
cho chủ sở hữu.

## Các bảo đảm bạn nhận được {#what-guarantees-you-get}

- Cuộc trò chuyện và transcript chỉ thuộc chủ sở hữu; người vận hành nền tảng
  không được quyền truy cập.
- Memory chỉ được tái sử dụng khi mọi nguồn đứng sau vẫn còn đọc được; văn bản
  suy ra không tồn tại lâu hơn quyền truy cập tạo ra nó.
- Tuyên bố nội bộ phải dựa trên evidence hiện hành. Memory vẫn giữ provenance
  của nguồn kể cả khi câu trả lời không có trích dẫn.
- Câu hỏi và trusted instructions luôn đến mô hình nguyên vẹn, hoặc lượt kết
  thúc với `MODEL_INPUT_TOO_LARGE` rõ ràng.
- Cuộc gọi mô hình có thể đã được gửi không được lặp lại; lượt kết thúc ở
  `UNAVAILABLE` kèm `MODEL_CALL_UNCERTAIN`.

## Giới hạn {#limits}

- Summary có mất mát; Assistant không có tool để gọi lại các lượt ngoài working
  context.
- Với hosted `LLM` khi cả hai công tắc tri thức hosted đều tắt hoặc thiếu dòng
  cài đặt, Assistant chỉ gửi trusted instructions và câu hỏi gốc.
- Một lượt giữ lease 200 giây trên toàn bộ cuộc gọi mô hình. Giới hạn số lần
  gọi tool, số bước graph, số kết quả truy xuất và tỷ lệ trigger/target của
  compaction là cài đặt toàn hệ thống. Câu hỏi giới hạn 3.000 ký tự.
- Mỗi cuộc trò chuyện chỉ chạy một lượt mỗi lần; yêu cầu thứ hai trong khi lượt
  đang chạy bị từ chối.
- Xóa cuộc trò chuyện loại nó khỏi chế độ xem của chủ sở hữu và xóa summary;
  các tin nhắn đã lưu vẫn giữ trong cơ sở dữ liệu.

## Liên quan {#related}

- [Library and Assistant](../../tasks/use/library-and-assistant.md#ask-the-assistant):
  cách sử dụng Assistant.
- [AI models: Assistant working context](../../tasks/administer/ai-models.md#assistant-working-context):
  đặt giới hạn.
- [Model answers and Assistant](../../reference/rag/answers.md),
  [conversation memory](../../reference/rag/native-metadata.md#assistant-conversation-memory),
  và [Assistant source selection](../../reference/rag/authorization.md#assistant-source-selection-and-historical-transcripts).
- [Owner conversations API](../../reference/api/capability-routes.md#owner-conversations).
- [Knowledge sources](knowledge-sources.md) và
  [Data processing](data-processing.md).
