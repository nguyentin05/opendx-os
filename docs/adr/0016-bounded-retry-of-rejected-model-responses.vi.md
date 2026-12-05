---
title: Thử lại có giới hạn cho phản hồi mô hình bị từ chối
description: Gateway thử lại một từ chối rõ ràng từ nhà cung cấp, không bao giờ thử lại một lần gửi không chắc chắn, để lỗi năng lực tạm thời không làm hỏng cả lượt.
diataxis: explanation
status: active
last_reviewed: 2026-12-05
source_reviewed: 2026-12-05
---

# ADR 0016: Thử lại có giới hạn cho phản hồi mô hình bị từ chối

Đã chấp thuận ngày 2026-12-05.

## Bối cảnh

[ADR 0010](0010-model-operations-without-monetary-admission.md) cấm gửi lại một
vận hành có thể đã được gửi, vì gateway không thể biết nhà cung cấp đã xử lý nó
hay chưa. Quy tắc đó nói về một kết quả *không chắc chắn*: timeout hoặc mất kết
nối để lại cuộc gọi trong nghi vấn.

Một từ chối của nhà cung cấp thì không hề không chắc chắn. Khi nhà cung cấp trả
về một HTTP status như 429 hoặc 503, nó đã trả lời request và không xử lý request
đó. Lần gửi thứ hai không thể nhân đôi một kết quả mô hình, nên an toàn khi thử
lại từ chối đó mà không làm yếu cam kết rằng một vận hành không chắc chắn không
bao giờ được phát lại. 500/502 được coi là cùng loại từ chối tạm thời, dù nhà
cung cấp về lý thuyết có thể đã sinh kết quả trước khi lỗi; việc thử lại có giới
hạn chấp nhận rủi ro xử lý trùng nhỏ đó để không làm hỏng một lượt vì một sự cố
năng lực.

## Quyết định

1. Gateway chỉ thử lại một phản hồi bị từ chối: 429 không kèm
   `insufficient_quota`, 503, và 500/502. Số lần thử lại giới hạn ở hai, với
   backoff mũ ngắn cộng jitter. Không lỗi nào khác được thử lại: timeout hoặc
   mất kết nối giữ `MODEL_CALL_UNCERTAIN` và không bao giờ được gửi lại; mọi lần
   thử dùng chung một giới hạn thời gian của cuộc gọi.
2. Việc thử lại nằm trong một operation key đã ghi nhận. Vận hành được ghi nhận
   một lần và kết thúc một lần; một lần thử lại thêm một POST, không thêm một
   dòng ledger, nên ranh giới một-key-một-vận-hành của ADR 0010 không đổi.
3. Mỗi lần thử lặp lại hàng rào gắn kết và xử lý cùng giới hạn thời gian của
   cuộc gọi, và không bao giờ đổi mô hình. Assistant cung cấp kiểm tra lease của
   lượt, chạy trước mỗi lần thử và trước backoff, nên một lần thử lại không thể
   ngủ hoặc gửi vượt hạn của lượt.
4. Từ chối vĩnh viễn thất bại ngay, không thử lại. Từ chối vì vượt context
   window ánh xạ thành `MODEL_INPUT_TOO_LARGE`; xác thực, quyền, yêu cầu sai,
   không tìm thấy, đầu vào không xử lý được và chính sách nội dung ánh xạ thành
   `MODEL_UNAVAILABLE`.
5. Một từ chối dứt khoát được ghi `FAILED_UNSENT`, vì chưa có kết quả mô hình
   nào được xử lý và một lần thử sau dưới key mới là an toàn; khi mọi lần thử đều
   bị từ chối, gateway trả `MODEL_UNAVAILABLE`. Chỉ một lần gửi không chắc chắn —
   timeout hoặc mất kết nối — được ghi `UNCERTAIN`, và chính trạng thái đó mới
   cấm phát lại. Synthetic probe chỉ gửi một lần và không thử lại.
6. Một lần thử lại ghi cảnh báo với mục đích, số lần thử, lớp lỗi và backoff —
   không bao giờ ghi nội dung prompt, đoạn trích đã truy xuất hoặc thông tin xác
   thực.

## Hệ quả

Một lỗi năng lực tạm thời không còn làm hỏng ngay một lượt Assistant hay một lô
lập chỉ mục, đổi lại tối đa hai request thêm cho mỗi cuộc gọi bị từ chối và, với
500/502, một khả năng nhỏ xử lý trùng phía nhà cung cấp. Thử lại có giới hạn
không thêm đường tự động sang mô hình khác, và không đổi ý nghĩa của một kết quả
không chắc chắn đối với caller.
