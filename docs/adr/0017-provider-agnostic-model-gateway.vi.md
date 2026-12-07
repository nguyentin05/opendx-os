---
title: Model Gateway không phụ thuộc nhà cung cấp
description: Registry protocol, probe còn mới, fallback có thứ tự an toàn và kiểm tra egress mức socket quản lý các lệnh gọi model.
diataxis: explanation
status: active
last_reviewed: 2026-12-07
source_reviewed: 2026-12-07
---

# ADR 0017: Model Gateway không phụ thuộc nhà cung cấp

Đã chấp thuận ngày 2026-12-07.

## Bối cảnh

Ban đầu gateway chỉ hiểu một nhóm nhỏ protocol provider cố định và lưu danh sách
đó trong các nhánh ứng dụng cùng constraint của database. Thêm provider đòi hỏi
thay đổi code và schema phối hợp. Một probe thành công cũng có thể làm căn cứ
cho binding vô thời hạn, còn HTTP client được inject không bao phủ socket do
client protocol khác mở.

Fallback chỉ cải thiện tính sẵn sàng khi biết candidate trước chưa xử lý request.
Nó phải giữ ranh giới xử lý dữ liệu giữa thực thi nội bộ và hosted, đồng thời
bảo toàn cam kết không phát lại trạng thái `UNCERTAIN`.

## Quyết định

1. Lưu protocol provider được hỗ trợ trong registry `ProtocolSpec`. Mỗi entry
   định nghĩa LiteLLM prefix, transport client, mục đích được hỗ trợ, base URL
   mặc định và request parameter được phép. Registry được công khai cho quản
   trị viên; protocol được xác thực theo mục đích model.
2. Lưu request parameter và capability khai báo có giới hạn theo từng revision.
   Khi có thể, suy ra hỗ trợ tools và vision từ catalog đi kèm LiteLLM; chỉ
   capability được khai báo rõ là không hỗ trợ mới chặn cuộc gọi trước khi gửi.
3. Yêu cầu probe `SUCCEEDED` còn mới khi liên kết model hoặc thêm fallback.
   Khoảng thời gian mặc định là 30 ngày và có thể cấu hình. Migration `0022`
   backfill các model operation đã thành công trước đó. Hành động probe ghi
   quản trị viên thực hiện trong `model_audit`.
4. Cho phép fallback có thứ tự chỉ với `LLM`, `VLM` và `RERANKER`, cùng lớp
   thực thi với primary. Chỉ dùng candidate tiếp theo sau khi provider từ chối
   theo cách chứng minh chưa gửi hoặc mismatch capability cục bộ. Lần gửi không
   chắc chắn, từ chối chính sách, lỗi thẩm quyền, lỗi ngân sách hoặc revision bị
   ghim sẽ kết thúc cuộc gọi. Retry và candidate dùng chung deadline.
   `EMBEDDING` không bao giờ fallback.
5. Giữ kiểm tra method, origin, path, query, redirect, proxy, TLS SNI và địa chỉ
   được ghim trên HTTP client được inject. Request hook cho phép đúng API base
   path hoặc path con. Thêm `socket.connect` guard theo context cho socket mở
   ngoài client đó. `enforce` chặn đích không được liệt kê; `audit` ghi địa chỉ
   và port để rollout. Hook này không kiểm tra DNS lookup hay UDP `sendto`, và
   thread con không kế thừa context; `NetworkPolicy` ở container hoặc host vẫn
   là lớp ranh giới thứ ba. Database send fence tạm cho phép chỉ các địa chỉ và
   port đã phân giải của database.
6. Chấp nhận danh sách key xoay vòng phân tách bằng dấu phẩy trong
   `AI_MODEL_MASTER_KEY`. Key đầu mã hóa credential mới; mọi key trong danh sách
   đều giải mã credential hiện có.

## Hệ quả

Quản trị viên có thể thêm protocol được hỗ trợ mà không cần migration enum
protocol, nhưng phải đăng ký probe thành công còn mới trước khi đổi binding hoặc
danh sách fallback. Fallback có thứ tự giúp phục hồi sau lỗi provider dứt khoát
mà không đổi lớp thực thi hoặc phát lại lần gửi không chắc chắn. Socket guard
có thể bắt các đường mà HTTP client được inject không thấy nhưng không thay thế
network policy: DNS, UDP và socket trong thread con nằm ngoài phạm vi của nó.
Kết nối đầu tiên bị từ chối được ghi là `FAILED_UNSENT`; nếu đã có kết nối được
cho phép trước đó thì ghi `UNCERTAIN` và không fallback. Xử lý thận trọng: mọi
kết nối socket được cho phép trước đó đều được xem là có thể đã gửi request, kể
cả khi chưa gửi payload model. `audit` cung cấp chế độ quan sát tạm thời cho
socket path chưa được mô hình hóa. Khi xoay key, cả hai AI service phải dùng
cùng danh sách key có thứ tự cho đến khi credential được mã hóa lại bằng key đầu.
