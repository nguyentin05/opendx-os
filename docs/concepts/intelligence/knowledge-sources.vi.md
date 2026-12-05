---
title: Nguồn tri thức
description: "Nguồn tri thức, cách lập chỉ mục và tìm kiếm, cùng những người được phép đọc: tri thức ứng dụng và thư viện cá nhân."
diataxis: explanation
status: active
last_reviewed: 2026-12-04
source_reviewed: 2026-12-04
---

# Nguồn tri thức

Nguồn tri thức là một tài liệu mà Assistant và câu trả lời của ứng dụng có thể
sử dụng. Có hai loại nguồn; chúng dùng chung một dịch vụ lập chỉ mục và tìm
kiếm nhưng giữ thẩm quyền truy cập riêng biệt:

- **Tri thức ứng dụng** được một người có vai trò quản lý của ứng dụng tải lên
  trong Workspace ở runtime. Nguồn thuộc về ứng dụng, không thuộc người tải
  lên. Chính sách `spec.knowledge.application` trong manifest xác định ai
  được quản lý tài liệu và tập vai trò tối đa được phép đọc
  ([ADR 0015](../../adr/0015-runtime-application-knowledge-policy.md)).
- **Tri thức cá nhân** là thư viện riêng thuộc sở hữu của một người. Ứng dụng
  có thể bật thư viện bằng switch `personalLibrary`, nhưng ứng dụng không bao
  giờ đọc nội dung; chỉ chủ sở hữu được đọc.

Trong cả hai trường hợp, nguồn chỉ có thể tìm kiếm sau khi đã được quét, phân
tích, chia đoạn và embedding hoàn tất; mọi lần tìm kiếm đều kiểm tra lại quyền
truy cập hiện tại của người gọi.

## Cách một nguồn trở nên có thể tìm kiếm {#how-a-source-becomes-searchable}

```mermaid
flowchart LR
    A["Tải lên từ ứng dụng hoặc<br/>tải lên cá nhân"] --> B["Tiếp nhận<br/>ClamAV, kích thước,<br/>media type, SHA-256"]
    B --> C["Đăng ký<br/>tài liệu, version, job"]
    C --> D["Hàng đợi job<br/>chờ model và chính sách"]
    D --> E["Worker phân tích<br/>Docling, OCR"]
    E --> F["Chia đoạn<br/>văn bản + nguồn gốc"]
    F --> G["Staging toàn bộ chunk"]
    G --> H["Embedding theo lô 8<br/>có thể tiếp tục"]
    H --> I["READY với revision<br/>embedding đang hoạt động"]
    I --> J["Tìm kiếm<br/>từ vựng + vector"]
    J --> K["Trả lời kèm trích dẫn"]
```

### Đăng ký {#registration}

Cả hai loại đều bắt đầu bằng việc tải tệp PDF hoặc Markdown tối đa 20 MiB lên
Core File Service. Dịch vụ đưa tệp vào vùng cách ly và dùng ClamAV để quét:

- Người gọi hiện có vai trò quản lý tải tài liệu ứng dụng lên. Tệp được lưu
  dưới dạng `APP_KNOWLEDGE` và không bao giờ được dùng làm tệp đính kèm bản ghi.
  Khi tệp sạch, người quản lý đăng ký tệp cùng chế độ đọc và các vai trò. Tính
  năng tải lên tắt cho đến khi bản cài đặt đặt
  `RAG_APP_KNOWLEDGE_UPLOAD_ENABLED=true`.
- Tài liệu cá nhân được tải lên theo chế độ chỉ chủ sở hữu. Người tải cần một
  vai trò hiện tại trong ứng dụng Ready đã bật thư viện. Khi tệp sạch,
  Workspace đăng ký tệp với `cap-ai`.

Không thể đăng ký tệp bị bộ quét từ chối hoặc chưa quét xong.
[Hợp đồng tri thức](../../reference/rag/knowledge-contract.md) định nghĩa
chính sách manifest và việc tiếp nhận tệp. [Tệp](../building-blocks/files.md)
giải thích vùng cách ly và quá trình quét.

Đăng ký ghi tài liệu, version và job ingestion trong một transaction. Mỗi tài
liệu có một version mong muốn và tối đa một version đang hoạt động. Xóa tài
liệu sẽ loại nó khỏi tìm kiếm ngay lập tức. Để thay tài liệu, người quản lý
xóa tài liệu cũ rồi tải lên tệp mới.

### Phân tích và chia đoạn {#parsing-and-chunking}

Worker đọc tệp gốc thông qua delegation gắn với job hiện tại, kiểm tra lại
kích thước và SHA-256, rồi phân tích bằng Docling. Markdown và PDF là các định
dạng được hỗ trợ. PDF được phân tích bố cục bằng asset ngoại tuyến đã ghim,
nhận dạng cấu trúc bảng và OCR tiếng Anh, tiếng Việt bằng Tesseract để chuyển
các trang scan thành văn bản. Docling không tải ảnh hoặc dịch vụ từ xa.

Mỗi mục văn bản hoặc bảng được chuyển thành một hay nhiều chunk, tối đa 1.800
ký tự mỗi chunk. Chunk giữ nguồn gốc: tiêu đề các mục phía trên, phần tử
Docling tạo ra nó và số trang. Nguồn gốc này được hiển thị trong trích dẫn.

Khi có model `VLM` được gán, quá trình lập chỉ mục còn mô tả tối đa bốn hình
trong tài liệu và thêm từng mô tả thành một figure chunk. Mô tả thất bại không
dừng việc lập chỉ mục; version vẫn có thể tìm kiếm và ghi lại cảnh báo.

### Embedding bắt buộc và có thể tiếp tục {#mandatory-resumable-embedding}

Mọi chunk phải có vector từ revision `EMBEDDING` đang hoạt động trước khi
version có thể tìm kiếm ([ADR 0013](../../adr/0013-mandatory-embedding.md)).
Worker staging toàn bộ chunk trước, sau đó embedding theo lô tám chunk và
commit từng lô. Sau mỗi lát embedding 45 giây, worker nhường lượt và tiếp tục
sau đó từ các vector đã commit, nhờ vậy tài liệu dài không giữ worker quá lâu.

Việc lập chỉ mục sẽ chờ thay vì thất bại khi môi trường chưa sẵn sàng:

- Nếu chưa gán model `EMBEDDING`, hoặc dùng model hosted nhưng lớp dữ liệu của
  nguồn bị tắt, job vẫn chờ (`MODEL_UNAVAILABLE` hoặc
  `MODEL_PROCESSING_DENIED`) và tự tiếp tục khi điều kiện thay đổi.
- Khi revision embedding thay đổi, các version được lập chỉ mục bằng revision
  cũ lập tức rời khỏi tìm kiếm trực tiếp và được embedding lại từ văn bản đã
  lưu.
- Không gửi lại một batch nếu lời gọi có thể đã đến provider. Job thất bại với
  `MODEL_CALL_UNCERTAIN` cho đến khi người dùng có quyền xác nhận một lần thử
  mới; các vector đã commit vẫn được giữ lại.

[Tài liệu tham chiếu metadata và job](../../reference/rag/native-metadata.md)
mô tả lease, attempt và bước hoàn tất.

### Metadata danh mục

Khi một version trở thành READY, dịch vụ cũng có thể suy ra metadata tìm kiếm:
một tóm tắt ngắn và vài chủ đề cho danh mục định tuyến của Assistant. Lời gọi
chỉ dùng tiêu đề, các tiêu đề mục và phần văn bản đầu, tuân theo cùng chính sách
xử lý model như lập chỉ mục, và không bao giờ làm chậm khả năng sẵn sàng. Lời
gọi bị từ chối hoặc thất bại để version vẫn tìm kiếm được và ghi `SKIPPED` hoặc
`FAILED`; một lần ingest hoặc rebuild sau đó có thể thử lại khi chính sách cho phép.

## Cách hoạt động của tìm kiếm {#how-search-works}

Việc xếp hạng diễn ra trong PostgreSQL trên các nguồn mà người gọi hiện được
phép đọc và có chỉ mục hoàn chỉnh cho revision embedding đang hoạt động.

- Xếp hạng **từ vựng** dùng tìm kiếm toàn văn PostgreSQL trên từng chunk.
- Xếp hạng **vector** embedding câu hỏi rồi sắp xếp các chunk tương thích theo
  khoảng cách cosine bằng pgvector.
- Reciprocal rank fusion kết hợp hai danh sách ứng viên.
- Khi có model `RERANKER`, model này sắp xếp lại các ứng viên đã hợp nhất.
- Trước khi trả kết quả, hệ thống kiểm tra lại từng mục theo vai trò hiện tại
  của người gọi và quyền truy cập nguồn.

Người gọi có thể chọn truy xuất `LEXICAL`, không gọi model, hoặc chế độ mặc
định `HYBRID`. Nếu embedding truy vấn hoặc reranker không khả dụng trong lúc
tìm kiếm thông thường, kết quả sẽ dùng phương pháp xếp hạng còn hoạt động.
Scope giới hạn tìm kiếm vào thư viện cá nhân, một ứng dụng hoặc tất cả nguồn
người gọi được đọc.

## Ai được đọc nội dung nào {#who-may-read-what}

Mỗi nguồn có một chế độ phân quyền:

| Chế độ | Ai được đọc |
| --- | --- |
| Personal | Chỉ chủ sở hữu, khi vẫn đủ điều kiện dùng thư viện |
| `ROLE` | Người gọi có vai trò ứng dụng hiện tại nằm trong các vai trò được phép của nguồn |
| `RESTRICTED` | Người gọi có vai trò được phép **và** được cấp quyền đích danh cho tài liệu hiện tại |

Core cung cấp thẩm quyền tại thời điểm request: tài khoản phải đang hoạt động
và có vai trò; ứng dụng phải ở trạng thái Ready. Claim trong token không bao
giờ tự cấp quyền, và platform operator (`role_operator`) không bỏ qua quyền sở
hữu cá nhân. Quyền quản lý tài liệu và grant không bao gồm quyền đọc; tải tài
liệu lên cũng không cấp thêm quyền cho người tải. Khi sự tồn tại của một bản
ghi nhạy cảm, yêu cầu bị từ chối sẽ trả lời như thể không tìm thấy. Xem
[tài liệu tham chiếu phân quyền RAG](../../reference/rag/authorization.md)
để biết các quy tắc chính xác.

## Ví dụ {#example}

Một nhân viên đội bảo trì tải `pump-overhaul.pdf`, sổ tay scan dài 40 trang,
lên thư viện cá nhân.

1. File Service lưu bản gốc ở chế độ chỉ chủ sở hữu và ClamAV quét tệp.
   Workspace đăng ký sau khi tệp sạch; thư viện hiển thị trạng thái đang chờ.
2. Worker OCR các trang, staging 120 chunk và gắn mục cùng trang tương ứng cho
   từng chunk. Worker embedding theo lô tám chunk; thư viện hiển thị tiến độ
   cho đến khi version sẵn sàng.
3. Nhân viên tìm "impeller clearance". Xếp hạng từ vựng và vector cùng tìm
   thấy chunk ở trang 17; kết quả liên kết đến bản xem trước trích dẫn.
4. Một đồng nghiệp trong cùng đội tìm các từ đó. Tài liệu riêng tư thuộc chủ
   sở hữu nên không nằm trong các nguồn của đồng nghiệp và không xuất hiện
   trong kết quả, kể cả dưới dạng số lượng bị ẩn. Mở trực tiếp liên kết trích
   dẫn của chủ sở hữu cũng trả lời "không tìm thấy".

Nếu một quản lý bảo trì tải sổ tay vào thư viện của ứng dụng bảo trì dưới dạng
tài liệu `ROLE` dành cho vai trò kỹ thuật viên thay vì vậy, cả hai đồng nghiệp
đều nhìn thấy tài liệu khi còn giữ vai trò đó, và cả hai sẽ không còn thấy khi
vai trò bị thu hồi.

## Các bảo đảm {#what-guarantees-you-get}

- Worker chỉ phân tích nội dung sau khi quét và xác minh checksum, đồng thời
  chỉ phân tích bản gốc bất biến.
- Một version chỉ có thể tìm kiếm khi mọi chunk đều có vector từ revision
  embedding đang hoạt động; tìm kiếm không có trạng thái lập chỉ mục một phần.
- Tìm kiếm và trích dẫn kiểm tra lại quyền truy cập hiện tại cùng trạng thái
  sẵn sàng trước khi trả nội dung, nên vai trò bị thu hồi hoặc ứng dụng bị rút
  có hiệu lực từ request tiếp theo.
- Chỉ chủ sở hữu được đọc nội dung cá nhân; ứng dụng bật thư viện không bao giờ
  đọc nội dung đó.
- Việc lập chỉ mục tiếp tục từ công việc đã commit; lời gọi model không chắc
  chắn không được lặp lại nếu chưa có xác nhận rõ ràng.

## Giới hạn {#limits}

- Chỉ hỗ trợ Markdown và PDF. OCR nhận dạng tiếng Anh và tiếng Việt.
- Mỗi đầu vào tối đa 20 MiB, mỗi PDF tối đa 100 trang và mỗi tài liệu tối đa
  512 chunk; tài liệu lớn hơn sẽ không lập chỉ mục được.
- `VLM` mô tả tối đa bốn hình cho mỗi tài liệu.
- Chủ đề của danh mục và tóm tắt dẫn xuất phía sau là best-effort; version vẫn
  tìm kiếm được khi chúng bị bỏ qua hoặc thất bại.
- Tìm kiếm toàn văn dùng cấu hình trung lập ngôn ngữ `simple`: khớp từ như
  được viết, không stemming.
- Tìm kiếm vector so sánh câu hỏi với mọi chunk tương thích của nguồn đủ điều
  kiện; không có chỉ mục nearest-neighbour xấp xỉ, nên chi phí tăng theo lượng
  dữ liệu đã lập chỉ mục.
- Số chiều embedding nằm trong khoảng 1 đến 4,096.
- Khi chưa gán model `EMBEDDING`, không thể tìm kiếm bất cứ nội dung nào, kể cả
  tìm kiếm từ vựng.
- Xóa mục khỏi thư viện sẽ loại mục đó khỏi các lượt tìm kiếm và trích dẫn mới;
  File Service vẫn giữ bản gốc được bảo vệ.

## Liên quan {#related}

- [Tổng quan Intelligence](index.md)
- [Thư viện và Assistant](../../tasks/use/library-and-assistant.md): tải lên,
  tìm kiếm, thử lại và xóa.
- [Tri thức ứng dụng](../../tasks/administer/application-knowledge.md): khai
  báo chính sách, tải tài liệu lên và nâng cấp từ tri thức đóng gói.
- [Model AI và provider](../../tasks/administer/ai-models.md): gán các slot
  `EMBEDDING`, `VLM` và `RERANKER`; thử lại việc lập chỉ mục ứng dụng thất bại.
- [Hợp đồng tri thức](../../reference/rag/knowledge-contract.md),
  [metadata và job](../../reference/rag/native-metadata.md),
  [API tri thức](../../reference/rag/api.md) và
  [phân quyền RAG](../../reference/rag/authorization.md).
- [Xử lý dữ liệu](data-processing.md): khi nào model embedding hosted có thể
  nhận nguồn dữ liệu.
