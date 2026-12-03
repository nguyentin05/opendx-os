---
title: Thư viện và Trợ lý
description: Tải tài liệu riêng lên, tìm kiếm trong thư viện và đặt câu hỏi cho Trợ lý.
diataxis: how-to
status: active
last_reviewed: 2026-12-03
source_reviewed: 2026-12-03
---

# Thư viện và Trợ lý

Mục tiêu: lưu tài liệu riêng trong Thư viện cá nhân và đặt câu hỏi cho Trợ lý.

Thư viện cá nhân là bộ sưu tập tri thức chỉ chủ sở hữu mới có quyền truy cập.
Thư viện này tách biệt với tri thức ứng dụng: ứng dụng có thể bật thư viện
riêng, nhưng không bao giờ đọc được tài liệu của bạn. Trợ lý có thể tìm kiếm
trong thư viện cá nhân và phần tri thức ứng dụng mà bạn được phép đọc, rồi trả
lời kèm trích dẫn.

## Trước khi bắt đầu {#before-you-begin}

- Các dịch vụ AI phải đang chạy (`make ai-up`). Xem
  [Cài đặt AI](../administer/ai-models.md#compose-installation).
- Bạn cần vai trò `role_library_user` của ứng dụng Thư viện cá nhân
  (`personal_library`). Lệnh tạo dữ liệu demo cấp vai trò này cho năm tài khoản
  nghiệp vụ; nếu không, hãy nhờ điều hành viên nền tảng cấp quyền.
- Việc lập chỉ mục và tìm kiếm cần model `EMBEDDING` đang hoạt động. `make ai-up`
  không kết nối model; điều hành viên nền tảng kết nối model trong
  **Quản trị AI**. Cho đến khi có model, tài liệu hiển thị
  **Đang chờ mô hình embedding**. Nếu model là hosted, điều hành viên nền tảng
  cũng phải bật **Tri thức cá nhân**; nếu chưa bật, tài liệu hiển thị
  **Đang chờ quản trị viên bật tri thức cho mô hình bên ngoài**.
- Trợ lý cần slot `LLM` đang hoạt động. Tìm kiếm và trích dẫn vẫn dùng được
  khi chưa có slot này; nhưng không thể tạo câu trả lời.

## Tải lên và tìm kiếm {#upload-and-search}

1. Chọn **Trung tâm tri thức** trong sidebar Workspace, sau đó chọn tab
   **Thư viện cá nhân**. Thư viện mở độc lập với chế độ xem ứng dụng hiện tại.
2. Trong mục **Tải tài liệu lên**, chọn file Markdown (`.md`,
   `text/markdown`) hoặc PDF (`application/pdf`) có dung lượng tối đa 20 MiB.
   Các định dạng khác, như DOCX hoặc ảnh, bị từ chối với `415` và mã
   `UNSUPPORTED_FORMAT`, kèm danh sách loại file được chấp nhận. File Service
   lưu bản gốc bất biến chỉ chủ sở hữu truy cập được, đồng thời đưa file vào
   vùng cách ly để quét.
3. Khi file được quét và xác nhận an toàn, Workspace đăng ký tài liệu. Đăng ký
   file bị bộ quét từ chối sẽ trả về `422` với mã `FILE_INFECTED`. File vẫn
   đang được quét sẽ trả về `422` với mã `FILE_NOT_SCANNED`. Worker dùng
   Docling trích xuất văn bản và nguồn gốc của nội dung, gồm OCR tiếng Anh và
   tiếng Việt cho PDF đã quét. Danh sách hiển thị **Đang chờ đánh chỉ mục**,
   **Đang đánh chỉ mục**, **Sẵn sàng** hoặc **Đánh chỉ mục thất bại**.
4. Tìm kiếm bằng **Tìm trong tài liệu của bạn**, mở trích dẫn để xem trước nội
   dung được bảo vệ hoặc tải bản gốc xuống. Chỉ có thể tìm kiếm và mở trích
   dẫn khi chỉ mục embedding hiện hành đã hoàn tất. Nếu lập chỉ mục thất bại,
   chọn **Thử lại** trên dòng tài liệu.
5. Để loại tài liệu khỏi các kết quả truy xuất và trích dẫn mới, chọn **Xoá**
   trên dòng tài liệu. File Service vẫn giữ bản gốc được bảo vệ.

Nếu lần gọi model gần nhất cho tài liệu có kết quả không xác định,
**Thử lại** sẽ yêu cầu bạn xác nhận trước vì lần gọi tiếp theo có thể sử dụng
tài nguyên của provider hoặc phát sinh chi phí. Chấp nhận hộp thoại của trình
duyệt để thử lại. Nếu hosted knowledge switch từ chối lập chỉ mục tài liệu, tài
liệu vẫn hiển thị với `MODEL_PROCESSING_DENIED` và sẽ tiếp tục khi điều hành
viên nền tảng bật switch.

## Hỏi Trợ lý {#ask-the-assistant}

Nút **Trợ lý** trên thanh trên cùng mở các cuộc trò chuyện, bản ghi nội dung
trao đổi và trích dẫn. Trên máy tính, bạn có thể đổi kích thước hoặc mở rộng
ngăn bên cạnh nội dung đang làm việc, hoặc chuyển sang toàn màn hình. Nhấn
Escape để thoát toàn màn hình và khôi phục độ rộng ngăn trước đó. Trên màn
hình hẹp, Trợ lý mở thành hộp thoại có kích thước bằng khung nhìn. Nhấn Escape
hoặc chọn **Đóng trợ lý** để đóng ngăn và đưa tiêu điểm về nút mở. Cuộc trò
chuyện và nội dung nháp vẫn được giữ lại trong phiên hiện tại khi bạn mở lại
ngăn.

Dùng **Lịch sử trò chuyện** để chuyển giữa các cuộc trò chuyện. Nhấn Enter để
gửi câu hỏi, Shift+Enter để xuống dòng. Câu trả lời hỗ trợ Markdown, gồm bảng
và khối code có hàng rào; bạn có thể sao chép toàn bộ câu trả lời hoặc từng
khối code. Sau câu trả lời đầu tiên, cuộc trò chuyện có thể được đặt tiêu đề
dựa trên câu hỏi đầu tiên của bạn. Nếu model không tạo được tiêu đề, tiêu đề
mặc định vẫn được giữ.

- Hỏi trực tiếp câu hỏi thông thường hoặc hỏi về tri thức bạn được đọc. Để chỉ
  tìm trong Thư viện cá nhân, bắt đầu câu hỏi bằng `/personal`.
- Câu trả lời có thể kèm trích dẫn. Khi thiếu bằng chứng, Trợ lý có thể giải
  thích giới hạn đó hoặc hỏi thêm để làm rõ.
- Mỗi lần mở trích dẫn, hệ thống kiểm tra quyền truy cập **hiện tại** của bạn.
  Khi mất vai trò, bạn sẽ không còn quyền truy cập mới vào tài liệu được trích
  dẫn, dù câu trả lời vẫn còn trong bản ghi hội thoại.
- Mỗi cuộc trò chuyện thuộc về một chủ sở hữu. Tin nhắn có thể giữ snapshot
  lịch sử, nhưng trích dẫn vẫn cần quyền đọc còn hiệu lực.
- Lượt trao đổi Trợ lý không thể hoàn tất sẽ trả về `UNAVAILABLE` cùng lý do:
    - `MODEL_UNAVAILABLE`: chưa kết nối model hoặc model không khả dụng.
    - `MODEL_CALL_UNCERTAIN`: request có thể đã đến provider và Trợ lý sẽ
      không gửi lại.
    - `AUTHORIZATION_CHANGED`: quyền truy cập đã thay đổi trước khi câu trả lời
      được lưu hoặc phát lại. Gửi câu hỏi mới để nhận câu trả lời theo quyền
      hiện tại của bạn.
    - `MODEL_INPUT_TOO_LARGE`: câu hỏi cùng ngữ cảnh cần thiết vượt quá
      [giới hạn ngữ cảnh làm việc](../administer/ai-models.md#assistant-working-context).
- Kết quả tìm kiếm được phân quyền nhưng không có câu trả lời (`SEARCH_ONLY`)
  đến từ câu trả lời ứng dụng có phạm vi cố định, không phải từ Trợ lý.

Chế độ xem bản ghi và công việc vẫn hoạt động nếu dịch vụ Trợ lý bị gián đoạn.

## Quyền riêng tư và giới hạn {#privacy-and-limits}

- Chỉ chủ sở hữu hiện tại mới đọc được tri thức cá nhân. Có `role_operator`
  cũng không thay đổi điều này. Khi vai trò thư viện bị thu hồi hoặc tài khoản
  bị vô hiệu hóa, quyền truy cập nội dung mới sẽ bị chặn dù tài liệu đã được
  lập chỉ mục.
- Quyền đọc tài liệu và quyền gửi tài liệu đến model hosted là hai quyết định
  riêng. Xử lý nội dung cá nhân bằng hosted model cần bật switch
  `Tri thức cá nhân` áp dụng toàn bộ cài đặt; mặc định switch này tắt.
- Trợ lý chỉ gửi dữ liệu qua Model Gateway có audit. Operation có thể đã được
  gửi sẽ không bao giờ được gửi lại.
- Các định dạng được hỗ trợ, giới hạn OCR và ranh giới tin cậy của parser được
  mô tả trong [hướng dẫn AI](../administer/ai-models.md) và
  [ADR 0011](../../adr/0011-python-intelligence-runtime.md).

## Xác minh {#verification}

Chạy `make test-ai` để kiểm tra quyền PostgreSQL, ingestion và trích dẫn.
Đường đi Core File Service được kiểm thử riêng bằng
`scripts/test-rag.sh source` trên hệ thống đã cấu hình. Các điều kiện phân
quyền chính xác nằm trong [tài liệu tham chiếu phân quyền RAG](../../reference/rag/authorization.md).
