---
title: Bộ nhớ của Assistant
description: "Cách Assistant giữ working context trong một giới hạn, nén các lượt cũ thành rolling summary có provenance và đưa ra câu trả lời dựa trên evidence kèm trích dẫn."
diataxis: explanation
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Bộ nhớ của Assistant

Assistant là công cụ hội thoại có thể trả lời câu hỏi chung và tìm kiếm tri thức
mà caller được phép đọc. Để theo dõi các lượt trước, Assistant cần memory, và
memory là nơi dễ mất quy tắc truy cập nhất: một bản tóm tắt được viết khi bạn
có thể đọc tài liệu không được tồn tại sau khi bạn mất quyền truy cập tài liệu
đó. Vì thế, Assistant tách ba thứ:

- **transcript**: các tin nhắn gốc, chỉ chủ cuộc trò chuyện nhìn thấy;
- **working context**: nội dung một cuộc gọi mô hình thực tế nhận, giới hạn bởi
  một ngưỡng trên toàn cài đặt;
- **rolling summary**: bản thay thế gọn cho các lượt cũ, mang provenance của mọi
  nội dung tạo ra bản tóm tắt.

## Một lượt {#one-turn}

```mermaid
flowchart TD
    Q["Question<br/>(Idempotency-Key)"] --> L["Load memory<br/>summary + newest turns"]
    L --> V{"Every source in a<br/>memory item still readable?"}
    V -->|"no: drop that item"| L2["Usable memory"]
    V -->|yes| L2
    L2 --> P{"Over 80% of the<br/>working context?"}
    P -->|yes, once per turn| S["Compact oldest turns<br/>into the summary"]
    P -->|no| M
    S --> M["Model call"]
    M -->|tool call, at most 2| K["search_knowledge<br/>current READ only"]
    K --> M
    M --> A{"Final answer valid?"}
    A -->|"GENERAL, or GROUNDED with<br/>citations from this turn"| R["ANSWERED"]
    A -->|no| N["NO_EVIDENCE"]
    M -->|"uncertain or unavailable"| U["UNAVAILABLE + reason"]
    R --> F["Recheck access,<br/>store the turn"]
    N --> F
    U --> F
```

## Giới hạn ngữ cảnh làm việc {#the-working-context-limit}

Một người vận hành nền tảng (`role_operator`) đặt một **giới hạn working
context** cho cài đặt, từ 4.096 đến 131.072 input token; mặc định là 16.384.
Đối với mô hình hosted tại endpoint của chính OpenAI khi cửa sổ được biết từ
metadata đi kèm, Assistant cũng dành chỗ cho output của mô hình. Mọi cuộc gọi
còn phải khớp giới hạn `input_chars` của revision mô hình.

Assistant đếm instructions, messages và tool definitions đã serialize trước mỗi
cuộc gọi, dùng tokenizer nội bộ khi nhận diện được mô hình và dùng ước lượng
byte bảo thủ trong trường hợp ngược lại. Câu hỏi hiện tại và trusted instructions
không bao giờ bị cắt. Assistant thêm history và evidence theo đơn vị nguyên
vẹn, nên mô hình không bao giờ thấy nửa lượt hoặc nửa đoạn. Nếu chỉ câu hỏi và
instructions đã không khớp, lượt trả lời kết thúc ở `UNAVAILABLE` kèm
`MODEL_INPUT_TOO_LARGE`.

## Tóm tắt tuần hoàn {#rolling-summaries}

Khi các lượt mới nhất cộng summary sẽ dùng 80% hoặc nhiều hơn ngân sách token
hoặc character, Assistant có thể nén. Nó lấy các lượt đã hoàn tất cũ nhất sau
cursor của summary, yêu cầu `LLM` gộp chúng vào summary hiện có và nhằm đưa
context xuống còn một nửa ngân sách. Việc nén tối đa một lần mỗi lượt và chỉ
thực hiện khi lượt còn đủ thời gian cho câu trả lời sau đó.

Summary mới chỉ được giữ nếu không rỗng, nằm trong output limit và nhỏ hơn văn
bản mà nó thay thế. Nó được lưu cùng cursor và hợp nhất provenance của đầu vào
trong một transaction, transaction này kiểm tra lại caller sở hữu cuộc trò
chuyện, vẫn giữ vai trò, vẫn đọc được mọi nguồn và không có lượt nào khác di
chuyển cursor. Nếu có lỗi, memory trước đó vẫn giữ nguyên. Các tin nhắn gốc
không bao giờ được ghi lại.

Chỉ các lượt đã hoàn tất và có câu trả lời (`GENERAL` hoặc `GROUNDED`) mới trở
thành memory. Các lượt từ chối hoặc không khả dụng thì không.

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

Assistant có một tool, `search_knowledge`, và có thể gọi tool này tối đa hai lần
mỗi lượt. Mỗi tìm kiếm trả về tối đa năm đoạn từ các nguồn mà caller có thể đọc
ngay lúc này. Mô hình phải kết thúc bằng một trong ba mode:

| Mode | Meaning |
| --- | --- |
| `GENERAL` | Câu trả lời chung không tuyên bố về tổ chức và không có trích dẫn |
| `GROUNDED` | Câu trả lời về nội bộ, với từ một đến tám trích dẫn khác nhau lấy từ kết quả tìm kiếm của lượt này |
| `INSUFFICIENT` | Không đủ evidence; không có văn bản trả lời |

Trích dẫn không đến từ evidence của lượt này, tool calls sai dạng và answers sai
dạng đều dẫn đến từ chối thay vì trả lời chưa kiểm tra. Mỗi stored citation dẫn
đến live preview kiểm tra mỗi lần mở rằng reader sở hữu cuộc trò chuyện, tin
nhắn đã trích dẫn nó và reader vẫn đọc được nguồn.

## Kết quả {#outcomes}

| Status | When |
| --- | --- |
| `ANSWERED` | Câu trả lời `GENERAL` hoặc `GROUNDED` hợp lệ |
| `NO_EVIDENCE` | Assistant từ chối hoặc quyền truy cập thay đổi trong lượt (`AUTHORIZATION_CHANGED`) |
| `UNAVAILABLE` | Lượt không thể hoàn tất; reason nêu lý do, ví dụ `MODEL_UNAVAILABLE`, `MODEL_CALL_UNCERTAIN`, `MODEL_INPUT_TOO_LARGE` hoặc `ASSISTANT_UNAVAILABLE` |

Khi chính sách xử lý từ chối payload hoặc tìm kiếm không có kết quả, Assistant
thực hiện một lần thử sạch với chỉ trusted instruction và câu hỏi gốc, không có
tools, history hoặc evidence. Sau đó Assistant có thể đưa ra câu trả lời chung
hoặc giải thích thông tin cần thiết. Trước khi lưu lượt, Assistant kiểm tra
quyền truy cập thêm một lần; nếu vai trò hoặc nguồn bị mất trong lượt, Assistant
thay câu trả lời bằng `NO_EVIDENCE` và `AUTHORIZATION_CHANGED`. Một yêu cầu
lặp với cùng `Idempotency-Key` trả về response đã lưu sau cùng lần kiểm tra đó.

## Tiêu đề được sinh tự động {#generated-titles}

Cuộc trò chuyện mới bắt đầu với tiêu đề mặc định, **Private conversation** hoặc
dạng tiếng Việt **Cuộc trò chuyện riêng**. Sau khi lượt đầu tiên kết thúc bằng
câu trả lời hoặc một lời từ chối, Assistant yêu cầu cùng revision `LLM` chạy
ngầm để tạo tiêu đề từ câu hỏi đầu tiên bằng ngôn ngữ của câu hỏi. Tiêu đề chỉ
được chấp nhận khi là một dòng văn bản thuần tối đa 60 ký tự, không markup, không
địa chỉ email, số dài, identifiers hoặc links, và chỉ khi cuộc trò chuyện vẫn
giữ tiêu đề mặc định. Nếu không, tiêu đề mặc định được giữ nguyên.

## Ví dụ {#example}

Một planner hỏi: "Những nhà cung cấp nào trong danh sách được duyệt giao bạc
đạn?" Assistant tìm kiếm, trích dẫn danh sách nhà cung cấp được duyệt (nguồn
ứng dụng) và trả lời `GROUNDED`. Sau mười lượt, cuộc trò chuyện gần giới hạn
và các lượt đầu được gộp thành một summary ghi danh sách nhà cung cấp là nguồn.

Sau đó planner mất vai trò ứng dụng cấp quyền xem danh sách nhà cung cấp. Trong
lượt tiếp theo, summary bị bỏ toàn bộ và các lượt đã ghi nhớ trích dẫn danh sách
cũng bị bỏ qua. Assistant không thể nhớ danh sách nói gì nữa, và trích dẫn cũ
mở ra với trạng thái "not found". Transcript vẫn hiển thị các tin nhắn trước
cho chủ sở hữu.

## Các bảo đảm bạn nhận được {#what-guarantees-you-get}

- Cuộc trò chuyện và transcript chỉ thuộc chủ sở hữu; người vận hành nền tảng
  không được quyền truy cập.
- Memory chỉ được tái sử dụng khi mọi nguồn đứng sau vẫn còn đọc được; văn bản
  suy ra không tồn tại lâu hơn quyền truy cập tạo ra nó.
- Tuyên bố nội bộ yêu cầu trích dẫn từ evidence được truy xuất trong cùng lượt.
- Câu hỏi và trusted instructions luôn đến mô hình nguyên vẹn, hoặc lượt kết
  thúc với `MODEL_INPUT_TOO_LARGE` rõ ràng.
- Cuộc gọi mô hình có thể đã được gửi không được lặp lại; lượt kết thúc ở
  `UNAVAILABLE` kèm `MODEL_CALL_UNCERTAIN`.

## Giới hạn {#limits}

- Summary có mất mát; Assistant không có tool để gọi lại các lượt ngoài working
  context.
- Với hosted `LLM` và cả hai công tắc tri thức hosted tắt, Assistant không có
  memory và không có tìm kiếm: mỗi lượt chỉ thấy câu hỏi hiện tại.
- Một lượt giữ lease 200 giây trên toàn bộ cuộc gọi mô hình và chạy tối đa hai
  tìm kiếm; câu hỏi giới hạn 3.000 ký tự.
- Mỗi cuộc trò chuyện chỉ chạy một lượt mỗi lần; yêu cầu thứ hai trong khi lượt
  đang chạy bị từ chối.
- Câu trả lời giới hạn 8.000 ký tự.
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
