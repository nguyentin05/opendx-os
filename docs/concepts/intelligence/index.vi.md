---
title: Trí tuệ
description: Cách model, chính sách xử lý và nguồn tri thức hỗ trợ tìm kiếm, câu trả lời ứng dụng và Assistant.
diataxis: explanation
status: active
last_reviewed: 2026-12-03
source_reviewed: 2026-12-03
---

# Trí tuệ

Trí tuệ là tùy chọn. Một cài đặt có thể chạy ứng dụng, tệp và quy trình mà không
có model, embedding hoặc vector index nào. Khi được bật, khả năng `cap-ai`
chuyển tài liệu thành tri thức có thể tìm kiếm. Assistant có thể trả lời trực
tiếp hoặc dùng tìm kiếm tri thức khi cần bằng chứng. Trí tuệ không bao giờ mở
rộng phạm vi những gì một người được phép đọc: mọi yêu cầu đều kiểm tra quyền truy cập hiện tại của người gọi, quá trình
lập chỉ mục kiểm tra lại xem mỗi nguồn có còn mới hay không, và mọi lần gọi model
đều đi qua một gateway được kiểm toán để quyết định dữ liệu có được phép rời khỏi
cài đặt hay không.

| Phần | Câu hỏi được trả lời | Trang |
| --- | --- | --- |
| Nguồn tri thức | Tri thức đến từ đâu, nó được lập chỉ mục ra sao và ai được đọc? | [Nguồn tri thức](knowledge-sources.md) |
| Model và gateway | Có những model nào và một lần gọi đến model an toàn bằng cách nào? | [Model và gateway](models-and-gateway.md) |
| Xử lý dữ liệu | Hosted model được nhận dữ liệu nào? | [Xử lý dữ liệu](data-processing.md) |
| Bộ nhớ của Assistant | Assistant nhớ cuộc hội thoại và nền đáp câu trả lời bằng cách nào? | [Bộ nhớ của Assistant](assistant-memory.md) |

## Model, slot và gateway {#models-slots-and-the-gateway}

Tổ chức chạy hoặc mua model của mình; nền tảng không cung cấp model nào. Một
platform operator (người thực thi vai trò `role_operator`) đăng ký từng model
tại một provider và gắn model đó vào một **slot**, tức mục đích mà model phục vụ:
`EMBEDDING` để lập chỉ mục và tạo search vector, `LLM` để trả lời và vận hành
Assistant, và `VLM` tùy chọn để mô tả hình ảnh cùng `RERANKER` để sắp xếp lại
kết quả tìm kiếm. Mỗi slot giữ tối đa một revision model đang hoạt động; bỏ gắn
khỏi một slot sẽ tắt mục đích đó.

Mỗi provider có một execution class, được cố định lúc đăng ký:

- **`LOCAL`**: endpoint chỉ phân giải tới địa chỉ private hoặc loopback, nên model
  chạy trong mạng riêng của tổ chức.
- **`HOSTED`**: endpoint là HTTPS và chỉ phân giải tới địa chỉ public, chẳng hạn
  API của một model API bên thứ ba. Một model do tổ chức tự chạy trên địa chỉ
  public cũng là `HOSTED`.

Mọi lần gọi model đều đi qua **Model Gateway** trong `cap-ai`. Ngay trước mỗi lần
gửi, gateway kiểm tra model vẫn còn được gắn, người gọi vẫn có quyền truy cập,
dữ liệu được phép gửi đến execution class đó và đích đến là địa chỉ đã đăng ký.
Gateway ghi mỗi lần gọi vào **operation ledger** (`cap_ai.model_operations`):
mục đích, model revision, kết quả và số lượng token. Ledger không lưu nội dung
prompt hay câu trả lời. Một lần gọi có thể đã đến provider sẽ không bao giờ được
gửi lại ([Model và gateway](models-and-gateway.md)).

## Một hosted model nhận gì {#what-a-hosted-model-receives}

Gateway gán cho từng payload các data class: `QUERY` (văn bản người dùng nhập),
`PERSONAL` (nội dung từ hoặc được suy ra từ tài liệu thư viện cá nhân) và
`APPLICATION` (nội dung từ hoặc được suy ra từ tri thức do ứng dụng cung cấp).
Một model `LOCAL` có thể nhận mọi class.

!!! warning "Gắn một hosted model sẽ gửi văn bản đã phân loại cho model đó"
    Khi một platform operator gắn một model `HOSTED`, văn bản người dùng nhập
    luôn đến model đó: truy vấn tìm kiếm, câu hỏi cho Assistant và câu hỏi đầu
    tiên của cuộc hội thoại, câu này trở thành tiêu đề. Nội dung tài liệu chỉ
    đến hosted model khi một công tắc tri thức được lưu trữ, do platform operator
    đặt trong AI Management, cho phép class tương ứng:
    `allow_hosted_personal` cho `PERSONAL` và `allow_hosted_application` cho
    `APPLICATION`. Cả hai mặc định đều tắt.
    Các đoạn bằng chứng, ứng viên reranker, lịch sử hội thoại, bản tóm tắt và
    câu trả lời đã ghi nhớ mang class của tài liệu đứng sau chúng, nên chúng cần
    các công tắc tương tự. Payload có bất kỳ class bị từ chối nào sẽ không được
    gửi. Để giữ câu hỏi đã nhập trong mạng, chỉ gắn các model `LOCAL`.

[Xử lý dữ liệu](data-processing.md) liệt kê các class của mỗi lần gọi và tác dụng
của việc từ chối.

## Toàn bộ đường đi {#the-whole-path}

Biểu đồ theo dõi một tài liệu từ lúc tải lên đến câu trả lời có trích dẫn. Mũi
tên liền nằm trong cài đặt. Mũi tên chấm là các lần gọi model, và mỗi lần đều đi
qua Model Gateway.

```mermaid
flowchart LR
    subgraph Sources
        P["Application Knowledge<br/>managed in Workspace"]
        U["Personal library<br/>owner-only upload"]
    end
    P --> A["Admission<br/>ClamAV, size, format, checksum"]
    U --> A
    A --> W["Worker<br/>Docling parse, OCR, chunk"]
    W --> S[("Staged chunks<br/>text and provenance")]
    S --> E["Embed in batches"]
    E --> I[("Index for the active<br/>embedding revision")]
    Q["Question"] --> R["Search<br/>lexical + vector, fused, reranked"]
    I --> R
    R --> C["Access recheck"]
    C --> G["Generate from authorized evidence"]
    G --> C2["Access recheck<br/>before returning"]
    E -.-> GW["Model Gateway<br/>processing policy, operation ledger,<br/>destination checks"]
    R -.-> GW
    G -.-> GW
    GW -.-> M["LOCAL or HOSTED<br/>model provider"]
```

1. **Một nguồn được đưa vào.** Một quản lý tải tài liệu ứng dụng lên
   Workspace, hoặc một người tải tệp Markdown hoặc PDF vào thư viện cá nhân.
   Tệp được quét và xác minh trước khi bất kỳ phần nào phân tích nó.
2. **Worker lập chỉ mục tài liệu.** Trình phân tích tài liệu Docling trích xuất
   văn bản và provenance của nó (section, page, element); worker chia văn bản
   thành các chunk, và model trong slot `EMBEDDING` tạo embedding cho từng
   chunk. Chỉ một chỉ mục hoàn chỉnh mới làm một revision có thể tìm kiếm.
3. **Một câu hỏi được hỏi.** Tìm kiếm xếp hạng các nguồn người gọi có thể đọc
   theo từ và theo ý nghĩa, có thể sắp xếp lại các ứng viên bằng reranker và
   kiểm tra lại quyền truy cập trước khi trả về bất kỳ thứ gì.
4. **Một câu trả lời được tạo.** Câu trả lời ứng dụng với phạm vi cố định dùng
   bằng chứng truy xuất đã được cấp quyền. Trong ví dụ này, Assistant dùng tìm
   kiếm tri thức như một tool và tổng hợp câu trả lời từ các kết quả được phép.
   Xem thêm cách [bộ nhớ của Assistant](assistant-memory.md) hỗ trợ câu trả lời
   trực tiếp và các lượt hỏi tiếp theo.

Ở bước 2, 3 và 4, gateway quyết định payload có được phép gửi tới model đã gắn
hay không, như mô tả trong [Một hosted model nhận gì](#what-a-hosted-model-receives).

## Một ví dụ thực tế {#a-worked-example}

Một kỹ thuật bảo trì hỏi Assistant: "Bu-lông nắp bơm cần lực siết torque bao
nhiêu?"

- Một người quản lý tri thức tải sổ tay bảo trì bơm lên bộ sưu tập tri thức
  của ứng dụng bảo trì. Sổ tay dùng quyền truy cập `ROLE` cho vai trò kỹ thuật
  viên. Worker lập chỉ mục sổ tay sau khi tải lên.
- Assistant tìm kiếm các nguồn kỹ thuật viên có thể đọc lúc đó: sổ tay và thư
  viện cá nhân của chính kỹ thuật viên. Nó tìm thấy bảng lực siết và số trang.
- Cài đặt sử dụng model `LLM` local, nên nội dung ứng dụng có thể đến model đó.
  Câu trả lời trích dẫn sổ tay; mở trích dẫn sẽ hiển thị đoạn văn và số trang.
- Một đồng nghiệp không có vai trò kỹ thuật viên hỏi cùng câu hỏi. Sổ tay không
  nằm trong các nguồn đồng nghiệp có thể đọc, nên tìm kiếm không trả về bằng
  chứng nào và Assistant nói rằng nó thiếu bằng chứng hiện tại thay vì đoán.

## Thời gian chạy {#the-runtime}

`cap-ai` là một dịch vụ FastAPI với truy xuất Haystack và một Assistant LangGraph.
`cap-ai-worker` chạy tác vụ Celery bằng Docling và xử lý từng tác vụ một; broker
Celery của nó là hàng đợi PGMQ bên trong PostgreSQL, nên thời gian chạy
Intelligence không thêm broker riêng. Chúng chia sẻ một Python image. PostgreSQL
cũng cung cấp full-text search và pgvector index, còn Alembic migration sở hữu
schema `cap_ai` ([ADR 0011](../../adr/0011-python-intelligence-runtime.md)).
Schema `core` của nền tảng vẫn là cơ quan có thẩm quyền đối với người dùng, vai
trò, ứng dụng và bản gốc tệp: `cap-ai` đọc schema đó tại thời điểm yêu cầu và
không bao giờ lấy quyền truy cập từ token claim hoặc danh sách vai trò do
khách hàng cung cấp.

Trình phân tích tài liệu chạy trong tiến trình worker mà không có sandbox. Nó giữ
quyền cơ sở dữ liệu của worker, login queue và model credentials, nên triển khai
worker ở nơi tài liệu mà worker phân tích được tin cậy ở mức đó.

## Những gì được bảo đảm {#what-guarantees-you-get}

- Việc đọc nguồn và gửi nguồn đó đến hosted model là hai quyết định riêng biệt.
  Một tài liệu mà bạn được phép đọc chỉ đến hosted model khi công tắc class của
  tài liệu đó được bật.
- Mọi yêu cầu kiểm tra quyền truy cập theo trạng thái `core` hiện tại, kể cả ngay
  trước lần gọi model và lại trước khi kết quả được trả về. Một platform operator
  không thể bỏ qua quyền sở hữu cá nhân.
- Một lần gọi model có kết quả không rõ được ghi nhận và không bao giờ gửi lại;
  người gọi thấy kết quả rõ ràng thay vì kết quả được đoán.
- Câu trả lời chỉ trích dẫn bằng chứng được truy xuất cho câu hỏi hiện tại, và
  một trích dẫn chỉ mở được khi người đọc vẫn còn quyền truy cập.
- Bỏ gắn model hoặc tắt công tắc tri thức hosted không bao giờ xóa tài liệu,
  vector hoặc lịch sử hội thoại.

## Giới hạn {#limits}

- Các định dạng được hỗ trợ là Markdown và PDF; OCR bao phủ văn bản tiếng Anh.
- Một nguồn chỉ có thể tìm kiếm sau khi chỉ mục hoàn chỉnh tồn tại cho active
  embedding model. Nếu không có model `EMBEDDING` được gắn, không có gì có thể
  tìm kiếm.
- Mỗi input giới hạn 20 MiB, mỗi PDF 100 trang và mỗi tài liệu 512 chunk.
- Worker xử lý từng tác vụ lập chỉ mục một.
- Trình phân tích chạy với quyền của worker.
- Nền tảng không cung cấp model và không gắn model nào khi cài đặt; một platform
  operator gắn từng slot.
- [Chưa được triển khai](../architecture/index.md#not-yet-implemented) liệt kê
  các phần nền tảng chưa tồn tại.

## Liên quan {#related}

- [Thư viện và Assistant](../../tasks/use/library-and-assistant.md): tải lên,
  tìm kiếm và đặt câu hỏi.
- [Model và provider AI](../../tasks/administer/ai-models.md): đăng ký
  provider, gắn slot và đặt công tắc cùng timeout.
- [Tri thức ứng dụng](../../tasks/administer/application-knowledge.md):
  bật thư viện ứng dụng và quản lý tài liệu của ứng dụng.
- [Tham chiếu RAG](../../reference/rag/index.md): các hợp đồng chính xác.
- Các ADR [0009](../../adr/0009-native-rag-identity-and-source-boundaries.md),
  [0010](../../adr/0010-model-operations-without-monetary-admission.md),
  [0011](../../adr/0011-python-intelligence-runtime.md),
  [0012](../../adr/0012-dynamic-provider-management.md),
  [0013](../../adr/0013-mandatory-embedding.md) và
  [0014](../../adr/0014-global-model-processing-policy.md).
