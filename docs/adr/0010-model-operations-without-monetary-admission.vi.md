---
title: Các thao tác mô hình không cần phê duyệt ngân sách
description: Trạng thái điều phối được lưu trữ bền vững theo từng thao tác thay thế cơ chế giữ chỗ và quyết toán ngân sách; các migration mô hình tùy chọn được điều chỉnh lại dựa trên một baseline thống nhất.
diataxis: explanation
status: active
last_reviewed: 2026-11-23
source_reviewed: 2026-11-23
---

# ADR 0010: Thao tác mô hình không cần phê duyệt ngân sách

[ADR 0011](0011-python-intelligence-runtime.md) cập nhật các quyết định bên dưới liên quan đến runtime, quản trị mô hình, parser và triển khai.

- **Trạng thái:** Đã chấp thuận. Thay thế một phần các nội dung trong [ADR 0009](0009-native-rag-identity-and-source-boundaries.md) được liệt kê tại mục [Các nội dung của ADR 0009 bị thay thế](#supersession-of-adr-0009); tất cả các quyết định khác của ADR 0009 vẫn được giữ nguyên.
- **Ngày:** 2026-11-23
- **Chủ sở hữu quyết định:** Chủ sở hữu repository/sản phẩm.

## Bối cảnh {#context}

ADR 0009 D10 lựa chọn phương án hạch toán thực tiễn cho MVP đối với các lệnh gọi mô hình của Agent giữa các ứng dụng: một ứng dụng `Ready` thực sự, được cấu hình bằng `AI_AGENT_BILLING_APP_ID`, sẽ sử dụng một tài khoản ngân sách APP do quản trị viên cấp, bên cạnh các tài khoản INSTALLATION và USER. Khi đó, việc cho phép thực hiện thao tác phụ thuộc vào các bảng `cap_ai.budget_accounts`, `model_reservations`, `reservation_allocations`, `usage_ledger` và các profile có định giá (`pricing_revision`, `input_unit_price`, `output_unit_price`); kết quả của thao tác được mô tả là một lần quyết toán (settlement).

Mô hình này có ba vấn đề. Nền tảng không tính phí sử dụng mô hình, vì vậy việc đặt ra một giới hạn tiền tệ chỉ tạo ra một bản sao của hợp đồng với nhà cung cấp thay vì bảo vệ nền tảng. Việc giữ chỗ (reservation) không phải là yếu tố thực sự quan trọng đối với an toàn; những yếu tố quan trọng là một thao tác có thể đã được gửi đi hay chưa và thao tác đó đã sử dụng bao nhiêu token. Ngoài ra, định danh phiên bản định giá đã bị đưa vào các khai báo profile, tài liệu danh mục và fixtures vốn không có trách nhiệm quản lý vấn đề tiền tệ.

Đề xuất thiết kế đã được xem xét vào ngày 2026-11-20 thay thế cơ chế phê duyệt chi tiêu bằng trạng thái thao tác được lưu trữ bền vững. Các tác vụ 1–3 trong kế hoạch triển khai lại từ đầu ngày 2026-11-22 đã thực hiện thay đổi này. Quyết định này ghi nhận kết quả đó cùng quy tắc triển khai được áp dụng sau đó.

## Quyết định {#decision}

1. **Một bản ghi thao tác được lưu trữ bền vững là ranh giới kiểm soát việc tiếp nhận và tính idempotency.** Gateway ghi chính xác một hàng `cap_ai.model_operations` cho mỗi khóa thao tác hiện có, thông qua ba giao diện `SECURITY DEFINER` có phạm vi hẹp, thuộc quyền sở hữu của `dxos_ai_owner` và chỉ cho phép `dxos_ai_gateway` thực thi:
   `claim_model_operation`, `begin_model_operation` và `finish_model_operation`.
   Các trạng thái gồm `CLAIMED`, `MAY_HAVE_SENT`, `SUCCEEDED`, `FAILED_UNSENT` và `UNCERTAIN`, cùng ma trận chuyển trạng thái, quy tắc dữ liệu riêng cho từng trạng thái và cơ chế phát lại khi hoàn tất được định nghĩa trong `cap_ai/0004_models_vectors.sql`. Token điều phối được lưu trữ chỉ được sử dụng trong ranh giới của owner. Mọi vai trò runtime đều bị thu hồi quyền truy cập trực tiếp vào bảng.

2. **Các đối tượng liên quan đến tiền tệ bị loại bỏ.** `0004` không còn tạo các bảng `budget_accounts`, `model_reservations`, `reservation_allocations`, `usage_ledger` hoặc bảng `model_calls` cũ; đồng thời không còn định nghĩa các hàm `reserve_model`, `settle_model`, `begin_model_call`, `finish_model_call` hoặc `pending_model_charges`. Giá và `pricing_revision` bị loại bỏ khỏi profile, giới hạn, khai báo và runtime. Các bộ đếm token chỉ có giá trị quan sát: chúng chỉ được ghi nhận khi trạng thái là `SUCCEEDED` và có giá trị NULL khi trạng thái là `UNCERTAIN` hoặc `FAILED_UNSENT`.

3. **Danh mục nghiêm ngặt sử dụng phiên bản schema 2.** Phiên bản 1 và mọi tài liệu v2 có chứa `input_unit_price`, `output_unit_price` hoặc `pricing_revision` đều bị từ chối với lỗi rõ ràng về phiên bản không được hỗ trợ hoặc trường không xác định. Định danh profile bất biến, mục đích, lớp thực thi, giới hạn tài nguyên và sự phân tách giữa quản trị viên/runtime vẫn không thay đổi.

4. **Thiết lập ứng dụng tiêu thụ của Agent là `AI_AGENT_PROCESSING_APP_ID`.** Giá trị này vẫn phải là một ứng dụng thực sự đã đăng ký và hiện đang ở trạng thái `Ready`; nó xác định phạm vi xem xét query PERSONAL của Agent và quy kết thao tác về ứng dụng. Giá trị này không phải tài khoản ngân sách và không cấp bất kỳ quyền hạn nào đối với nguồn dữ liệu. Tên `AI_AGENT_BILLING_APP_ID` đã ngừng sử dụng và không được chấp nhận làm giá trị dự phòng.

5. **Mã trạng thái không chắc chắn được công khai là `MODEL_CALL_UNCERTAIN`.** Luồng trả lời tùy chọn trả về HTTP 200 `SEARCH_ONLY` cùng lý do này, câu trả lời có giá trị null và không có trích dẫn hoặc thông tin sử dụng. Khi `require_generation: true`, hệ thống trả về 503 `MODEL_CALL_UNCERTAIN`. `MODEL_UNAVAILABLE` vẫn là mã 503 riêng biệt dành cho trường hợp thiếu binding mô hình hoặc binding đã bị vô hiệu hóa. `MODEL_OPERATION_CONFLICT` và các lỗi binding khác vẫn được giữ ở phạm vi nội bộ; chỉ giao diện công khai mới gộp chúng thành mã không chắc chắn. Client không được gửi lại yêu cầu trong cả hai trường hợp.

6. **Giao diện nhập dữ liệu công bố cùng mã trạng thái không chắc chắn.** Migration `0004` lưu `error_code='MODEL_CALL_UNCERTAIN'` trên một embedding ingestion job có lời gọi mô hình có thể đã được gửi đi. Mã này không phải thông tin riêng tư: người đọc hiện đang có quyền READ đối với nguồn dữ liệu sẽ nhìn thấy mã này thông qua `cap_ai.ingestion_metadata` và `GET /api/cap/ai/ingestions/{id}`, endpoint này tuần tự hóa kết quả của function mà không ánh xạ lại mã. Vì vậy, `MODEL_CALL_UNCERTAIN` là tên gọi thống nhất cho kết quả không chắc chắn được công khai trên cả giao diện trả lời và giao diện nhập dữ liệu; mã này vẫn không phải trạng thái quyết toán hay một thông tin về tiền tệ. Trạng thái của ingestion job vẫn là `FAILED`, khác với trạng thái thao tác được lưu trữ bền vững `UNCERTAIN`: job ghi nhận rằng quá trình tạo embedding chưa hoàn tất, còn thao tác ghi nhận rằng lời gọi có thể đã được gửi đi và tuyệt đối không được gửi lại. Mọi người đọc khác vẫn nhận được kết quả bị ẩn như trước: không có job, không có trạng thái và không có mã lỗi.

7. **Triển khai là một quy trình dựng lại có tên cụ thể, không phải nâng cấp.** Các migration `0004` và `0005` đã được điều chỉnh lại là một ngoại lệ triển khai một lần theo hướng bắt đầu từ trạng thái sạch, được mô tả bên dưới. Mỗi chủ sở hữu môi trường bị ảnh hưởng phải cấp phát hoặc dựng lại một cơ sở dữ liệu có tên cụ thể trên revision đã được phê duyệt, khởi tạo cơ sở dữ liệu đó, nạp các khai báo v2 hợp lệ và các phê duyệt mô hình, sau đó cấu hình các binary tương ứng kết nối đến cơ sở dữ liệu này. Xung đột checksum sẽ chặn cả hai migration runner trước khi bất kỳ SQL miền nghiệp vụ nào được áp dụng, bất kể các cờ tùy chọn.

8. **Không khôi phục toàn bộ dữ liệu ứng dụng cũ lên schema đã được điều chỉnh lại.** Việc dump/restore toàn bộ `cap_ai` sẽ đưa các quan hệ và hàng dữ liệu liên quan đến tiền tệ đã bị loại bỏ trở lại, đồng thời mang theo các hàng thao tác không còn tương thích với schema. Sau khi dựng lại, cần tái tạo trạng thái của capability mô hình: công bố lại các gói ứng dụng, đăng ký lại các nguồn tri thức, nhập lại các ứng viên danh mục v2, phê duyệt lại các chính sách xử lý và cấp lại quyền truy cập tài liệu. Dữ liệu trong các schema capability khác chỉ có thể được bảo toàn theo quyết định riêng của chủ sở hữu và sau khi xem xét migration đối với từng schema đó; đây không bao giờ là lý do để khôi phục toàn bộ `cap_ai`.

## Các nội dung của ADR 0009 bị thay thế {#supersession-of-adr-0009}

[ADR 0009](0009-native-rag-identity-and-source-boundaries.md) vẫn là quyết định về định danh, nguồn dữ liệu và chính sách xử lý. ADR này chỉ thay thế các nội dung sau:

- **D10** (các lệnh gọi mô hình của Agent giữa các ứng dụng được tính phí vào tài khoản ngân sách APP, cấu hình bằng `AI_AGENT_BILLING_APP_ID`). Nội dung này được thay thế bằng các quyết định 1, 4 và 5 tại đây: trạng thái thao tác được lưu trữ bền vững, thiết lập ứng dụng xử lý và mã trạng thái không chắc chắn được công khai. Yêu cầu ứng dụng tiêu thụ phải là một ứng dụng `Ready` thực sự và mọi nguồn dữ liệu thực tế phải được phân quyền độc lập vẫn được giữ nguyên.
- **Các yêu cầu về reservation/settlement** trong bảng sửa đổi đặc tả hợp đồng của ADR 0009 ("Model operation/accounting producers", "Keep Gateway reservations/settlement") và trong các đặc tả hợp đồng chuẩn về phân quyền, API và câu trả lời. Cơ chế giữ chỗ INSTALLATION/APP/USER mang tính nguyên tử, quyết toán idempotent, các bất biến về số tiền được giữ lại và sổ ghi nhận mức sử dụng không còn được áp dụng. Thay vào đó, ma trận chuyển trạng thái của thao tác được lưu trữ bền vững và thông tin quan sát về token được ghi nhận sẽ thay thế các cơ chế này.
- **Quy tắc về migration đã áp dụng**, trong đó quy định các migration sau `0005` phải được bổ sung theo hướng cộng thêm và checksum của các migration `0001`/`0004`/`0005` đã áp dụng tuyệt đối không được thay đổi. Quy tắc của ADR 0009 vẫn được giữ nguyên đối với mọi migration khác và mọi thay đổi trong tương lai. Ngoại lệ này có phạm vi hẹp và chỉ áp dụng một lần: `0004` và `0005` đã được điều chỉnh trực tiếp để phù hợp với baseline phát triển được phối hợp thống nhất; bước kiểm tra checksum trước migration hiện phát hiện checksum cũ đã được áp dụng và từ chối tiếp tục; biện pháp khắc phục duy nhất được chấp nhận là dựng lại cơ sở dữ liệu có tên cụ thể theo quyết định 7. Không có hàng dữ liệu ledger nào bị chỉnh sửa, không bỏ qua bất kỳ checksum nào và không nâng cấp trực tiếp bất kỳ installation hiện có nào.

Các quyết định bảo mật của ADR 0009 được giữ nguyên: định danh và các vai trò có thẩm quyền từ DB theo ADR 0007, các điều kiện truy cập nguồn dữ liệu, nguồn dữ liệu cá nhân chỉ dành cho chủ sở hữu, phê duyệt có kiểm toán đối với xử lý PERSONAL hosted, phân quyền AGENT theo từng nguồn, bản ghi hội thoại lịch sử chỉ dành cho chủ sở hữu với yêu cầu xác thực lại quyền truy cập trước khi sử dụng, định danh dịch vụ và cơ sở dữ liệu theo nguyên tắc đặc quyền tối thiểu, cùng lệnh cấm sử dụng superuser/BYPASSRLS và truy cập mô hình trực tiếp.

Ứng dụng vận hành chỉ được sử dụng để quy kết và xác định phạm vi xem xét. Ứng dụng này không bao giờ cấp quyền truy cập hoặc thay thế việc phân loại của bất kỳ nguồn dữ liệu nào bằng phân loại của chính nó, và không bao giờ được lựa chọn từ JSON của request.

## Hệ quả {#consequences}

- Nền tảng không còn thực thi giới hạn chi tiêu bằng tiền tệ. Giới hạn chi tiêu thuộc phạm vi hợp đồng với nhà cung cấp. Các giới hạn tài nguyên (token đầu vào/đầu ra, byte, timeout), trạng thái bật của profile, quyền hạn của slot, phê duyệt xử lý và kill switch vẫn không thay đổi, tiếp tục là các cơ chế kiểm soát của nền tảng.
- Thuộc tính an toàn có thể quan sát được thay đổi từ "chi tiêu được quyết toán tối đa một lần" thành "một thao tác có thể đã được gửi đi sẽ không bao giờ được gửi lại". Số lượng token là bằng chứng dành cho người vận hành, không phải một bút toán tính phí.
- Việc mất xác nhận cho một thao tác begin đã được commit, xác nhận hoàn tất hoặc phản hồi từ nhà cung cấp sẽ khiến thao tác giữ trạng thái `MAY_HAVE_SENT` hoặc `UNCERTAIN`. Cả hai trạng thái đều không cho phép gửi lại.
- Người vận hành phải đọc `cap_ai.model_operations` để theo dõi hoạt động và xử lý các trường hợp cần nâng cấp xử lý. Trong baseline này không có reconciler và cũng không có adapter hóa đơn.
- Một adapter LOCAL giả lập được sử dụng để kiểm thử ranh giới điều phối dùng chung. Việc cung cấp adapter phục vụ mô hình LOCAL vẫn nằm ngoài phạm vi, do đó một trường hợp kiểm thử LOCAL giả lập thành công không phải bằng chứng cho thấy khả năng phục vụ mô hình cục bộ đã tồn tại.
- Một môi trường triển khai đang sử dụng checksum mô hình cũ đã được áp dụng không thể khởi chạy các binary mới trên cơ sở dữ liệu cũ. Chủ sở hữu môi trường đó phải dựng lại một cơ sở dữ liệu có tên cụ thể.

## Hệ quả đối với tài liệu {#consequences-for-documentation}

- [Phân quyền](../reference/rag/authorization.md#model-processing-policy), [câu trả lời](../reference/rag/answers.md) và [đặc tả hợp đồng API](../reference/rag/api.md#model-gateway) mô tả trạng thái thao tác được lưu trữ bền vững và thông tin quan sát về token thay cho ngân sách và quyết toán.
- [Hướng dẫn về mô hình](../tasks/administer/ai-models.md) mô tả danh mục v2, thiết lập ứng dụng xử lý, mã trạng thái không chắc chắn được công khai trên giao diện nhập dữ liệu và điều kiện xác nhận đủ tiêu chuẩn.
- [Cài đặt](../tasks/operate/install-compose.md) và [xác minh](../contribute/verification.md) mô tả quy trình dựng lại cơ sở dữ liệu có tên cụ thể và các bằng chứng cần có cho quy trình này.