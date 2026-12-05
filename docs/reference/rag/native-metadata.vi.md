---
title: Metadata và job tri thức gốc
description: Quyền sở hữu metadata cap-ai, job, lease, delegation và migration.
diataxis: reference
status: active
last_reviewed: 2026-12-04
source_reviewed: 2026-12-04
---

# Metadata và job tri thức

Alembic quản lý schema `cap_ai`. Core quản lý người dùng, vai trò, ứng dụng,
tệp gốc và sổ migration riêng. Mỗi tài liệu AI tham chiếu một tệp Core bất
biến. Tài liệu ứng dụng lưu ACL và access epoch. Tài liệu cá nhân lưu chủ sở
hữu. Version xác định các byte đã được xác minh. Grant ràng buộc người dùng
được nêu tên với access epoch và generation chính sách hiện tại của ứng dụng.
Một tài liệu có một version mong muốn và tối đa một version đang hoạt động.

Đăng ký ghi tài liệu, version và job trong cùng một transaction. Dispatcher
đưa các nguồn hiện tại đủ điều kiện vào hàng đợi và polling mỗi hai giây.
Model bị thiếu hoặc tắt, hay việc xử lý bị từ chối, khiến job tiếp tục chờ mà
không tiêu thụ broker hoặc processing attempt. Dispatcher khôi phục lease hết
hạn và job chưa được dispatch với số lần thử lại có giới hạn.

Worker staging toàn bộ text chunk cùng nguồn gốc của chúng trong một
transaction, sau đó lưu embedding theo các batch ổn định gồm tám chunk. Worker
nhường lượt sau lát embedding 45 giây và tiếp tục từ các vector đã commit. Mỗi
lần ghi kiểm tra lease, version mong muốn, nguồn đang hoạt động và revision
đích. Lỗi đã biết là chưa gửi sẽ lùi thời gian thử lại và dùng attempt mới.
Nếu ledger ghi nhận khả năng đã gửi hoặc gửi thành công nhưng thiếu batch, lập
chỉ mục thất bại với `MODEL_CALL_UNCERTAIN` cho đến khi người dùng có quyền
xác nhận attempt mới một cách rõ ràng.

Hoàn tất đặt job và version thành `READY`, đồng thời kích hoạt version trong
cùng một transaction. Tìm kiếm và trích dẫn yêu cầu `chunk_count` lớn hơn
không, chính xác số ordinal chunk liên tiếp đó, và
`indexed_embedding_revision` đã công bố phải bằng revision embedding hiện tại
đang bật. Mọi vector phải khớp revision và số chiều đó. Việc đổi revision lập
tức ẩn các chỉ mục không tương thích khỏi toàn bộ truy xuất trực tiếp.
Dispatcher xếp lại các version mong muốn hiện tại và tái sử dụng văn bản đã
staging. Tắt slot sẽ tạm dừng dispatch. Bật lại cùng revision có thể lập tức
khôi phục các version đã công bố tương thích.

## Danh mục tri thức cho định tuyến {#knowledge-catalog-for-routing}

Assistant suy ra một danh mục định tuyến từ `cap_ai.documents` cho mỗi lượt.
Một tài liệu chỉ được đưa vào khi active version tồn tại,
`cap_ai.can_search_source` cho phép tác nhân hiện tại và vai trò đang thực hiện
trên tài liệu và version đó, và `cap_ai.embedding_ready` chấp nhận active
version. ID danh mục là `personal` cho tài liệu có chủ sở hữu và
`app_<application_id>` cho tài liệu ứng dụng. Tài liệu được nhóm theo phạm vi
với số lượng chính xác được phép đọc và các chủ đề xếp theo tần suất; một bản
render danh mục bị giới hạn bởi `ai_kb_catalog_max_chars` (mặc định 1200 ký tự).
Một phạm vi có chủ đề chỉ render nhãn, số lượng và các chủ đề hàng đầu, ví dụ
`- personal (12 docs): payroll, leave, policy`, nên tiêu đề và tên tệp không đi
vào prompt. Một phạm vi chưa có chủ đề, như các version `PENDING` hoặc bị chính
sách `SKIPPED`, fallback sang tối đa ba tiêu đề đã làm sạch trong ngoặc kép, ví
dụ `- app_hr (4 docs): "Leave policy.pdf"; "Handbook.docx"; "Travel.pdf"`. Danh
mục cũng mang một `SourceRef` cho mỗi tài liệu được hiển thị.

Danh mục là metadata cho prompt, không phải bảng mới. Nó được dựng lại mỗi lượt
và không bao giờ được lưu trong `cap_ai.messages`. Grant mới, việc gỡ vai trò,
kích hoạt version hoặc đổi revision embedding sẽ thay đổi danh mục của lượt kế
tiếp mà không cần migrate dữ liệu. Vì các tiêu đề trong bản render được suy ra
từ những tài liệu được hiển thị, Assistant thêm các tham chiếu nguồn của danh
mục vào processing context của mỗi lượt tạo. Chỉ các đoạn do tool trả về mới
đóng góp provenance được lưu của lượt; metadata danh mục thì không.

### Metadata khi ingest

Revision `0020` thêm `summary`, `topics`, `metadata_status` và
`metadata_updated_at` vào `cap_ai.document_versions`. Các cột này được suy ra từ
một version bất biến và không bao giờ là điều kiện để tìm kiếm. Sau khi worker
hoàn tất một version READY, nó dựng một đoạn trích có giới hạn từ tiêu đề, tiêu
đề các mục và 2.500 ký tự đầu của các chunk đã staging, rồi yêu cầu `LLM` được
gán trả về một đối tượng JSON gồm tóm tắt và ba hoặc bốn chủ đề từ khóa ngắn gọn
bằng chính ngôn ngữ của tài liệu. Lời gọi dùng danh tính người
tải tài liệu với `can_read` trên version và chính sách xử lý model thông thường;
không thêm mục đích model mới. Kết quả không hợp lệ ghi `FAILED`; bị từ chối bởi
chính sách ghi `SKIPPED`; cả hai đều không ném lỗi. Danh tính người tải phải hiện
được phép đọc version. Người tải không đọc được version, ví dụ người quản lý tải
cho một vai trò họ không giữ, sẽ để metadata ở `SKIPPED` thay vì suy ra nội dung
mà người tải không được phép đọc.

Lần ghi là một `UPDATE` có điều kiện fenced theo version ID, `status='READY'` và
`indexed_embedding_revision` mà đoạn trích được tạo cho. Một version bị rebuild
reset hoặc được lập chỉ mục lại sang revision khác sẽ khiến lần ghi thành no-op.
Vai trò worker nhận `UPDATE` trên bốn cột metadata và `EXECUTE` trên
`cap_ai.source_uploader`; vai trò API giữ `SELECT` và cũng có thể ghi các cột
này. Không có backfill và không có job metadata riêng: các version cũ vẫn ở
`PENDING` cho đến khi một lần ingest hoặc rebuild hoàn tất lại chúng.

Alembic revision `0008` giữ lại tệp gốc, ID tài liệu/version, grant, message,
chunk và model ledger. Revision này giữ các chỉ mục tương thích, đầy đủ ở trạng
thái đã công bố, đồng thời xếp các version READY cũ đang mong muốn nhưng thiếu
vector hoặc có vector không tương thích. Job thất bại hiện có cần được người
dùng có quyền thử lại. Revision `0015` chuyển toàn bộ tệp gốc sang Core sau
[bước dọn dẹp có phạm vi](../../tasks/administer/application-knowledge.md#upgrade-from-package-knowledge).

Alembic revision `0009` thay bảng chính sách theo từng ứng dụng/mục đích bằng
singleton `cap_ai.processing_settings` có ràng buộc, đồng thời giữ lại mọi
bảng khác. Khi nâng cấp, cả hai switch tri thức hosted đều tắt; thiếu
singleton đồng nghĩa tri thức hosted bị từ chối. Dispatcher xử lý lớp bị tắt
giống như model bị thiếu: job chờ với `MODEL_PROCESSING_DENIED`, giữ văn bản đã
staging và ledger, rồi tiếp tục khi lớp được bật. Tắt tri thức hosted không
xóa tài liệu, vector hoặc lịch sử và không bỏ qua việc kiểm tra READ cùng trạng
thái sẵn sàng hiện tại. Xem
[ADR 0014](../../adr/0014-global-model-processing-policy.md).

## Bộ nhớ hội thoại của Assistant {#assistant-conversation-memory}

`cap_ai.messages` giữ bản ghi hội thoại gốc. Checkpoint luân phiên trong
`cap_ai.conversations` lưu `summary`, hợp các nguồn gốc đầu vào trong
`summary_sources` và `summarized_through_seq`. Con trỏ này bắt đầu từ 0 và khi
thu gọn thành công sẽ kết thúc ở một tin nhắn Assistant đã hoàn tất. Nó đánh
dấu phạm vi được bao phủ ở đầu lịch sử. Một số cặp không còn đủ điều kiện
trong phạm vi đó có thể đã bị lược bỏ. Runtime quét số lượng cặp giới hạn sau
con trỏ và có thể lược bỏ lịch sử cũ hơn khỏi ngữ cảnh làm việc.

Bộ nhớ và quá trình rút gọn chỉ nhận các lượt `ANSWERED` hoàn chỉnh có câu trả
lời không rỗng và nguồn gốc do server ghi lại còn đọc được. Một lượt có thể
không có tham chiếu nguồn nào khi nó không dùng nội dung lấy từ nguồn. Câu trả
lời có trích dẫn và câu trả lời grounded cũ bắt buộc có nguồn gốc không rỗng và
còn đọc được.

Mỗi tool exchange hoàn tất được lưu nguyên văn nếu không vượt
`tool_inline_result_max_bytes`, hoặc dưới dạng stub gọn nếu lớn hơn. Lỗi tool
có thể phục hồi được lưu dưới dạng inline với `is_error`; các exchange đã chạy
trước khi một bước model sau đó thất bại vẫn được gắn vào lượt `UNAVAILABLE`.

Revision `0019` thêm `cap_ai.tool_calls`, ledger chỉ chứa metadata cho việc tái
sử dụng tool chỉ đọc. Mỗi hàng lưu cuộc trò chuyện, tool call ID, tên và version
của tool, tham số đã chuẩn hóa, hash SHA-256 của tham số, result refs có cấu
trúc, source IDs, status và TTL; không bao giờ lưu raw chunk. Composite index
theo `(conversation_id, tool_name, args_hash, tool_version, expires_at)` giữ
việc tái sử dụng tách biệt theo cuộc trò chuyện. API chỉ nhận `SELECT`,
`INSERT` và `UPDATE (turn_seq)`. Tái sử dụng khớp chính xác kiểm tra lại quyền
truy cập hiện tại, active version của tài liệu, trạng thái sẵn sàng của
embedding và từng citation trước khi dựng lại items; mọi miss đều fallback
sang tìm kiếm trực tiếp. Tool `search_knowledge` dùng ledger version `2`; tham
số chuẩn hóa gồm truy vấn, các scope ID duy nhất đã sắp xếp và giới hạn truy
xuất hiện tại, nên thứ tự và scope trùng lặp quy về một entry.

Runtime lưu bản tóm tắt đã xác thực, được nén gọn, cùng nguồn gốc và con trỏ
trong một transaction. Lần ghi kiểm tra chủ sở hữu hiện tại và thẩm quyền tác
nhân, trạng thái sẵn sàng và READ của nguồn, lease của lượt đang chạy cùng
con trỏ trước đó được mong đợi. Lời gọi model chạy ngoài transaction ghi này.
Checkpoint thất bại giữ nguyên bộ nhớ trước đó; xóa hội thoại sẽ xóa cả ba
trường bộ nhớ.

Revision `0011` xóa các bản tóm tắt trích đoạn cũ và khởi tạo con trỏ cùng
singleton `cap_ai.assistant_settings`. Migration giữ nguyên message gốc, ID,
nguồn gốc và model operation ledger. Revision `0012` bổ sung helper chỉ dùng
qua API để khóa và xác thực vai trò reader hiện tại khi lưu checkpoint.
Revision `0016` bổ sung `tool_exchanges` và ngưỡng kết quả tool inline, giữ
nguyên các dòng transcript hiện có. Revision `0017` bổ sung các giới hạn agent
đã xác thực (số lần gọi tool mỗi lượt, số bước graph, số kết quả truy xuất và
tỷ lệ trigger/target của compaction) vào cùng singleton và chỉ cấp quyền cập
nhật các cột đó cho API. Revision `0018` thực thi
`recursion_limit >= 2 * max_tool_calls_per_turn + 2`, giới hạn tương thích cho
vòng lặp một tool tuần tự. Revision `0019` thêm ledger `cap_ai.tool_calls` chỉ
chứa metadata như mô tả ở trên.

## Profile chỉ mục theo ngữ cảnh {#contextual-index-profile}

Revision `0013` bổ sung profile chỉ mục nội bộ; revision `0014` công bố cách
biểu diễn có xét đến hình. Các hàng dẫn xuất của version ghi lại cách biểu
diễn đã tạo ra chúng: `document_versions.index_profile` có thể null,
`document_versions.figure_status` chứa cảnh báo chú thích tùy chọn có giới hạn,
và mỗi hàng `document_chunks` lưu `index_text` (văn bản model embedding nhận),
`chunk_type` (`TEXT`, `TABLE` hoặc `FIGURE`), các trường từ vựng chính xác
(`lexical_title`, `lexical_headings`, `lexical_body`) cùng bản đã chuẩn hóa
của chúng (`folded_title`, `folded_headings`, `folded_body`). Hai index có
trọng số được sinh tự động bao phủ các trường từ vựng và trường đã chuẩn hóa
(`search_weighted`, `folded_search`, trọng số A/B/C cho title, headings và
body); cột `search_vector` gốc không thay đổi.

`cap_ai.current_index_profile()` trả về tên profile nội bộ
(`contextual-v2-figures`). Đây là helper cơ sở dữ liệu, không phải bảng
registry; index hiện có vẫn giữ profile đăng ký công khai
`standard-text-v1`. Quá trình staging ghi `index_text` và các trường từ vựng,
đồng thời công bố `chunk_count` cùng profile hiện tại trong một transaction.
Worker embedding `index_text`, và dùng `body` nếu hàng được staging trước
revision này.

Chú thích hình tùy chọn là một chunk `FIGURE` dẫn xuất, không phải văn bản
nguồn nguyên văn. Chunk chứa element id, đường dẫn mục và trang của hình; chú
thích được chia đoạn theo cùng giới hạn với đầu ra parser. Parser thu thập tối
đa bốn hình, mỗi hình là PNG có kích thước giới hạn. Nếu lời gọi cho hình bị
từ chối, không chắc chắn hoặc hết thời gian trước khi hoàn tất, các chunk văn
bản và bảng vẫn có thể tìm kiếm, đồng thời version ghi một giá trị
`figure_status` có giới hạn; job báo `FIGURE_PARTIAL` hoặc
`MODEL_CALL_UNCERTAIN`. Operation cho hình đã được ghi nhận sẽ không phát lại,
và profile trong `figure_operation_key` giữ cho key của các cách biểu diễn cũ
không trùng nhau.

Tìm kiếm, trích dẫn và tái sử dụng bộ nhớ Assistant yêu cầu profile hiện tại
ngoài tất cả kiểm tra sẵn sàng trước đó (trạng thái READY, số lượng chunk,
vector tương thích đầy đủ, provider và slot đang bật). Các hàng được tạo từ
profile cũ giữ `index_profile` hiện có (hoặc NULL), nên không thể tìm kiếm.
Version được staging một phần bằng profile cũ giữ các chunk đã staging và
không tự động staging lại, vì vậy cũng không khả dụng: staging một profile
phải hoàn tất toàn bộ hoặc không có gì.

Quá trình nâng cấp không xóa dữ liệu: giữ lại tệp gốc, ID tài liệu và version,
grant, nội dung cùng nguồn gốc của chunk, model registry, operation ledger và
conversation. Bản cài đặt không được rebuild rõ ràng sẽ giữ các chỉ mục cũ ở
trạng thái không khả dụng; quy trình chỉ dành cho phát triển nằm tại
[Rebuild chỉ mục dẫn xuất](../../tasks/administer/ai-models.md#rebuild-the-derived-index-development-only).
