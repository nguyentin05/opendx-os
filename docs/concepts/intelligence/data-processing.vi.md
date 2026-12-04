---
title: Xử lý dữ liệu
description: Cách hai công tắc tri thức được lưu trữ trên toàn cài đặt và chính sách xử lý quyết định mô hình có thể nhận dữ liệu nào.
diataxis: explanation
status: active
last_reviewed: 2026-12-04
source_reviewed: 2026-12-04
---

# Xử lý dữ liệu

Đọc tài liệu và gửi tài liệu đến mô hình là hai quyết định riêng biệt. Quy tắc
truy cập quyết định ai được phép đọc nguồn; chính sách xử lý quyết định nội dung
có được gửi đến mô hình đã gắn hay không. Mô hình nội bộ chạy trong mạng của
chính tổ chức, nên mô hình có thể nhận mọi thứ caller được phép đọc. Mô hình
được lưu trữ chạy bên ngoài tổ chức, nên nội dung tài liệu chỉ đến mô hình
được lưu trữ khi một công tắc trên toàn cài đặt cho phép lớp dữ liệu đó
([ADR 0014](../../adr/0014-global-model-processing-policy.md)).

## Các lớp dữ liệu {#data-classes}

Gateway gắn nhãn mọi payload nó gửi bằng các lớp mà payload chứa:

| Class | What it is |
| --- | --- |
| `QUERY` | Người dùng đã nhập: tìm kiếm, câu hỏi hoặc tin nhắn đầu tiên dùng làm tiêu đề |
| `PERSONAL` | Nội dung từ tài liệu thư viện cá nhân, hoặc nội dung được suy ra từ tài liệu đó |
| `APPLICATION` | Nội dung từ nguồn tri thức ứng dụng, hoặc nội dung được suy ra từ nguồn đó |

Nội dung được suy ra giữ nguyên nguồn gốc của nó. Một truy vấn tìm kiếm mà
Assistant viết sau khi đọc tài liệu, bản tóm tắt cuộc trò chuyện và câu trả lời
được ghi nhớ đều mang provenance của các nguồn đứng sau, nên chúng được tính
cả là `PERSONAL` hoặc `APPLICATION` lẫn `QUERY`.

## Hai công tắc {#the-two-switches}

| Class | `LOCAL` model | `HOSTED` model |
| --- | --- | --- |
| `QUERY` | Allowed | Allowed once a platform operator binds the hosted model |
| `PERSONAL` | Allowed | Only with `allow_hosted_personal` (**Tri thức cá nhân**) |
| `APPLICATION` | Allowed | Only with `allow_hosted_application` (**Tri thức ứng dụng**) |

Cả hai công tắc mặc định **tắt** trên một cài đặt mới và sau khi nâng cấp. Chúng
áp dụng cho cả bốn mục đích, mọi ứng dụng và mọi revision hosted hiện tại lẫn
tương lai, nên không có ngoại lệ theo từng ứng dụng hoặc từng mô hình để quản
lý. Gắn một mô hình hosted là quyết định gửi văn bản `QUERY` đến mô hình đó;
các công tắc quyết định liệu nội dung tri thức có được đi theo hay không.

Một payload có thể kết hợp nhiều lớp. Mọi lớp trong payload đều phải được phép;
một lớp bị từ chối sẽ chặn toàn bộ payload và `QUERY` không ghi đè nguồn bị từ
chối. Nếu dòng settings bị thiếu, tri thức hosted bị từ chối thay vì được mặc
định cho phép.

## Cách đưa ra quyết định {#how-a-decision-is-made}

```mermaid
flowchart TD
    A["Payload for the bound model"] --> B{"Caller or indexing job<br/>still authorized?"}
    B -->|no| D["MODEL_PROCESSING_DENIED"]
    B -->|yes| C{"Every source still<br/>readable and ready?"}
    C -->|no| D
    C -->|yes| E{"Model execution"}
    E -->|LOCAL| OK["Send"]
    E -->|HOSTED| F{"Only QUERY?"}
    F -->|yes| OK
    F -->|no| G{"Switch on for every<br/>PERSONAL / APPLICATION<br/>class present?"}
    G -->|yes| OK
    G -->|no| D
```

Gateway đưa ra quyết định khi chuẩn bị cuộc gọi và lặp lại dưới shared lock ngay
trước khi request rời đi, nên việc tắt công tắc hoặc gỡ vai trò ở khoảng giữa
sẽ dừng việc gửi. Chính sách xử lý không tự cấp quyền: thẩm quyền hiện tại,
quyền truy cập nguồn trực tiếp, trạng thái sẵn sàng, gắn kết mô hình hợp lệ,
kiểm tra đích đến và bảo vệ khỏi replay vẫn phải được áp dụng.

## Dữ liệu nào đi đến đâu {#which-data-goes-where}

| Call | Classes in the payload |
| --- | --- |
| Indexing: embedding a chunk, describing a picture | Chỉ lớp của nguồn (`PERSONAL` hoặc `APPLICATION`) |
| Search: embedding the question | `QUERY`, cộng provenance của mọi memory hoặc evidence đã định hình truy vấn |
| Search: reranking candidates | `QUERY` và các lớp của các đoạn ứng viên |
| Application answer | `QUERY` và các lớp của evidence |
| Assistant generation and summary | `QUERY`, các lớp của evidence và memory được đưa vào, các lớp của danh mục tri thức trực tiếp khi danh mục được render, và các lớp của mọi nguồn gợi ý trước truy xuất |
| Assistant hint probe | `QUERY`, cộng các lớp của mọi nguồn danh mục trực tiếp |
| Conversation title | Chỉ `QUERY`: câu hỏi đầu tiên |
| Probe | Dữ liệu tổng hợp cố định; không có dữ liệu tenant |

## Danh mục tri thức và định tuyến {#knowledge-catalog-and-routing}

Assistant dựng lại danh mục tri thức cho tác nhân hiện tại ở mỗi lượt. Danh mục
chỉ liệt kê tài liệu đang hoạt động, đã sẵn sàng embedding và được
`can_search_source` cho phép cho vai trò đang thực hiện, nhóm thành phạm vi
`personal` và `app_<application_id>` với số tài liệu và một vài tiêu đề mẫu.
Bản render của danh mục là một phần của trusted instructions, nên gateway coi
các tiêu đề đó là nội dung suy ra từ mọi tài liệu được hiển thị.

Mọi lượt tạo Assistant đều thêm các tham chiếu nguồn của danh mục vào processing
context, kể cả khi câu trả lời là câu hỏi tổng quát. Vì vậy hosted `LLM` cần
công tắc cho mọi lớp `PERSONAL` và `APPLICATION` được nêu trong danh mục; nếu
không, payload bị từ chối và lượt chỉ có thể fallback về chế độ question-only,
không có tools, history hoặc danh mục. `LLM` cục bộ có thể nhận danh mục cho mọi
nguồn người gọi được phép đọc.

Khi model gọi `search_knowledge`, mỗi scope ID được yêu cầu được kiểm tra với
cùng danh mục trực tiếp. ID không xác định, rỗng hoặc không được phép sẽ fail
closed dưới dạng lỗi tool có thể phục hồi và liệt kê các phạm vi hợp lệ.
Evidence thu được chỉ mang các nguồn tác nhân được phép đọc, và payload model
sau đó gồm lớp của chúng cùng câu hỏi. Bản thân danh mục không bao giờ được lưu
trong lịch sử hội thoại.

### Gợi ý trước truy xuất {#pre-retrieval-hints}

Khi danh mục có phạm vi hợp lệ và `search_knowledge` được cung cấp, Assistant
nhúng câu hỏi đã làm sạch một lần trước lượt tạo đầu tiên. Lần thăm dò mang các
tham chiếu nguồn của danh mục trực tiếp, nên payload của nó được phân loại là
`QUERY` cộng mọi lớp nguồn trong danh mục. Vì vậy `EMBEDDING` hosted cần cùng
các công tắc như một lượt tạo có danh mục, dù lần thăm dò không gửi văn bản tài
liệu nào.

Sau đó lần thăm dò đọc các chunk đã được cấp quyền và sẵn sàng embedding trong
PostgreSQL và trả về gợi ý chỉ chứa metadata: scope, document và version ID,
tiêu đề đã làm sạch và độ tương đồng cosine. Nội dung chunk ở lại trong cơ sở
dữ liệu. Khối gợi ý được render tham gia trusted instructions, và các nguồn gợi
ý tham gia processing context của mọi lượt tạo. Embedding gợi ý thất bại giảm
cấp thành không có gợi ý; nó không bỏ qua chính sách tạo câu trả lời.

Turn cũng cache embedding truy vấn trong bộ nhớ. `search_knowledge` chỉ tái sử
dụng khi mọi nguồn trong turn hiện tại là tập con của các nguồn mà embedding
được tạo ra. Một nguồn mới buộc nhúng lại với context mở rộng, để gateway có
thể đánh giá lớp mới. Gợi ý và cache không bao giờ được lưu.

## Việc từ chối có tác dụng gì {#what-a-denial-does}

Một lời từ chối là kết quả rõ ràng, không bao giờ âm thầm đổi mô hình:

- **Lập chỉ mục** bằng mô hình embedding hoặc vision hosted khi lớp bị tắt sẽ
  chờ ở trạng thái pending với `MODEL_PROCESSING_DENIED`. Văn bản staged và
  ledger được giữ lại, và lập chỉ mục tiếp tục qua dispatcher khi lớp được bật.
  Mô tả ảnh thất bại không chặn lập chỉ mục.
- **Tìm kiếm** giữ thứ hạng không cần cuộc gọi bị từ chối; vector đã lập chỉ mục
  vẫn có thể tìm được vì thứ hạng chạy trong PostgreSQL.
- **Câu trả lời ứng dụng** trả về `SEARCH_ONLY`: các kết quả đã được cấp quyền
  nhưng không có văn bản được sinh.
- **Assistant** với hosted `LLM` và cả hai công tắc tắt hoạt động ở chế độ
  question-only: nó gửi một instruction đáng tin cậy và câu hỏi gốc, không có
  tools, history hoặc evidence. Khi một công tắc được bật và payload sau đó
  chứa một lớp bị từ chối, lượt trả lời sẽ fallback một lần về cùng việc sinh
  question-only.

Tắt một công tắc không xóa tài liệu, vector hoặc lịch sử cuộc trò chuyện, và
cũng không làm nội dung đã lập chỉ mục có thể đọc được bởi người mới. Không thể
rút lại các lần gửi đã hoàn tất trước thay đổi.

## Kiểm toán {#audit}

Một người vận hành nền tảng hiện tại (`role_operator`) thay đổi các công tắc
qua Quản trị AI. Mỗi thay đổi được ghi là `SET_PROCESSING_SETTINGS` kèm giá trị
cũ và mới cùng quản trị viên thực hiện, còn ledger vận hành của gateway cho
thấy mỗi cuộc gọi đã dùng revision nào và kết thúc thế nào.

## Ví dụ {#example}

Một cài đặt gắn một hosted `LLM` và một mô hình `EMBEDDING` nội bộ, với
`allow_hosted_personal` bật và `allow_hosted_application` tắt.

- Mô hình nội bộ nhúng các ghi chú cá nhân của kỹ sư, nên lập chỉ mục không cần
  công tắc. Sổ tay bảo trì, một nguồn ứng dụng, cũng được lập chỉ mục theo cách
  tương tự.
- Kỹ sư hỏi Assistant về một ghi chú, và tìm kiếm chỉ tìm thấy các đoạn từ ghi
  chú đó. Evidence là `PERSONAL`, công tắc được bật và hosted `LLM` trả lời kèm
  trích dẫn.
- Sau đó kỹ sư hỏi về sổ tay bảo trì. Evidence là `APPLICATION`, không được phép
  gửi đến mô hình hosted, nên gateway từ chối payload đó. Assistant chỉ trả lời
  một lần từ chính câu hỏi và không đưa ra tuyên bố nào về sổ tay.
- Cuộc trò chuyện mới vẫn có thể nhận tiêu đề được sinh từ câu hỏi đầu tiên,
  vì yêu cầu tiêu đề chỉ là `QUERY`.

## Các bảo đảm bạn nhận được {#what-guarantees-you-get}

- Khi chưa có công tắc rõ ràng, không có nội dung cá nhân hoặc ứng dụng đến mô
  hình hosted.
- Payload hỗn hợp chỉ được phép khi mọi lớp trong đó đều được phép.
- Danh mục tri thức được render mang lớp của mọi nguồn mà nó nêu, nên một lớp bị
  từ chối sẽ chặn lượt tạo đó kể cả khi câu hỏi là câu hỏi tổng quát.
- Gợi ý trước truy xuất chỉ chứa metadata; nội dung chunk không bao giờ là một
  phần của khối gợi ý, và một lớp bị từ chối sẽ chặn lần thăm dò gợi ý trước khi
  nó chạy.
- Nội dung suy ra từ một nguồn mang lớp của nguồn đó sang các cuộc gọi sau.
- Thay đổi chính sách có hiệu lực ở lần gửi tiếp theo, kể cả các cuộc gọi đang
  thực hiện nhưng chưa rời khỏi tiến trình.
- Mọi thay đổi công tắc đều được kiểm toán kèm giá trị cũ và mới.

## Giới hạn {#limits}

- Các công tắc áp dụng trên toàn cài đặt; không thể khác nhau theo ứng dụng,
  theo người hoặc theo mô hình.
- Văn bản `QUERY` được gửi đến mọi mô hình hosted đã gắn mà không cần công tắc.
  Nếu câu hỏi đã nhập không được phép rời khỏi mạng, chỉ gắn các mô hình nội bộ.
- Với mô hình `EMBEDDING` hosted và một lớp bị tắt, các nguồn thuộc lớp đó không
  được lập chỉ mục trong khi công tắc tắt, nên chúng không thể tìm kiếm được,
  kể cả bằng từ khóa.
- Không thể thu hồi các lần gửi bên ngoài đã hoàn tất.
- Hosted `LLM` chỉ có thể dùng danh mục tri thức khi mọi lớp được nêu trong đó
  đều được phép. Khi chỉ bật một công tắc tri thức, danh mục cũng nêu lớp còn
  lại sẽ bị từ chối cho lượt tạo đó; lượt vẫn có thể fallback về chế độ
  question-only nếu việc từ chối có thể phục hồi.
- Lần thăm dò gợi ý với `EMBEDDING` hosted có thể bị từ chối khi một lớp nguồn
  trong danh mục bị tắt, dù lần thăm dò chỉ gửi văn bản câu hỏi. Turn tiếp tục
  không có gợi ý; lần thăm dò không bao giờ vượt qua các công tắc.

## Liên quan {#related}

- [AI models and providers](../../tasks/administer/ai-models.md#configure-a-model-in-workspace):
  thiết lập công tắc.
- [Library and Assistant](../../tasks/use/library-and-assistant.md#privacy-and-limits):
  những gì người dùng nhìn thấy.
- [RAG authorization: model-processing policy](../../reference/rag/authorization.md#model-processing-policy)
  và [model answers](../../reference/rag/answers.md).
- [Models and gateway](models-and-gateway.md) và
  [Assistant memory](assistant-memory.md).
- [ADR 0014](../../adr/0014-global-model-processing-policy.md).
