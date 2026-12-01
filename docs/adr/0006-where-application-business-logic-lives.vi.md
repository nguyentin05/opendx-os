---
title: Nơi lưu trữ logic nghiệp vụ của ứng dụng
description: Sử dụng các lệnh, payload và workflow theo hướng khai báo thay vì viết mã riêng cho từng ứng dụng.
diataxis: explanation
status: active
last_reviewed: 2026-11-15
source_reviewed: 2026-11-15
---

# ADR 0006: Nơi đặt logic nghiệp vụ của ứng dụng

- **Trạng thái:** Đã chấp thuận
- **Ngày:** 2026-11-15

## Bối cảnh {#context}

Một ứng dụng Tier 3 là một gói gồm các khai báo (manifest, các tệp workflow, dữ liệu tri thức) và không có backend riêng ([ADR 0001](0001-three-tier-composable-architecture.md)). Các lệnh của ứng dụng chỉ thay đổi trạng thái của bản ghi và từ chối mọi payload. Vì vậy, ứng dụng không thể vừa truyền dữ liệu kèm theo một quyết định (chẳng hạn lý do từ chối), vừa không thể biểu đạt các quy tắc vượt ra ngoài phạm vi "ai được phép chuyển bản ghi từ trạng thái nào". Có ba vị trí có thể chứa nhiều logic hơn:

1. manifest, được cap-process thực thi: các payload của lệnh được khai báo, các điều kiện kiểm tra và những trường được tính toán đơn giản;
2. workflow: logic nhiều bước trong các luồng Kestra gọi đến các tác động của capability;
3. dịch vụ ứng dụng: một gói cung cấp dịch vụ riêng và đăng ký dịch vụ đó làm hook.

## Quyết định {#decision}

1. **Ưu tiên khai báo.** Logic quyết định liệu một bản ghi có được thay đổi hay không và thay đổi như thế nào được khai báo trong manifest, sau đó được nền tảng thực thi bên trong transaction thay đổi bản ghi:
   - ai được phép thực hiện và trên những bản ghi nào: vai trò, phạm vi truy cập và `recordFilter` trong các quy tắc truy cập và lệnh (đang được áp dụng);
   - một lệnh ghi những gì: lệnh khai báo một `payload`, tức các cột của bản ghi mà bên gọi thiết lập thông qua lệnh đó. cap-process kiểm tra payload theo khai báo và kiểu dữ liệu của các cột, sau đó ghi dữ liệu trong cùng câu lệnh thay đổi trạng thái. Nhờ vậy, trạng thái, dữ liệu của bản ghi, dòng kiểm toán và sự kiện được commit cùng nhau. Payload chỉ được phép ghi vào các cột nghiệp vụ thông thường, không được ghi vào các cột hệ thống, tệp đính kèm hoặc các trường tham chiếu;
   - những gì liên quan đến một bản ghi: các bảng con ([ADR 0008](0008-an-application-declares-several-tables.md)).
2. **Sử dụng workflow cho các hoạt động diễn ra sau đó.** Những phản ứng sau khi một lệnh được commit (chẳng hạn tạo công việc cho một người thực hiện, sau đó gửi thông báo hoặc chuyển cấp xử lý) được khai báo dưới dạng các tác động và chạy bằng một luồng Kestra thuộc gói ứng dụng thông qua các endpoint tác động của capability. Một luồng chỉ được sử dụng các trigger, cơ chế rẽ nhánh, ghi log và những endpoint do nền tảng cung cấp ([triển khai workflow](../reference/api/events.md#workflow-deployment)). Workflow không bao giờ quyết định một lệnh có được chấp nhận hay không, vì điều đó sẽ đưa quyết định ra khỏi transaction của lệnh.
3. **Không sử dụng dịch vụ ứng dụng.** Một gói không cung cấp mã để nền tảng thực thi hoặc gọi đến: không có SQL, không có script trong các luồng và không có dịch vụ hook.
4. **Nhu cầu mới phải mở rộng nền tảng, không mở rộng gói ứng dụng.** Một quy tắc mà manifest chưa thể biểu đạt sẽ được bổ sung dưới dạng một cấu trúc khai báo (kèm theo quy tắc xác thực và cơ chế thực thi trong cap-process hoặc operator) hoặc dưới dạng một capability, để mọi ứng dụng đều có thể sử dụng.

## Hệ quả {#consequences}

- Một thao tác từ chối sẽ lưu lý do cùng với thay đổi trạng thái; cơ chế tương tự cũng áp dụng cho ghi chú giải quyết, số tiền được phê duyệt hoặc ngày đến hạn.
- `payload` trong yêu cầu thực thi lệnh không còn luôn để trống. Nó là một phần của dấu vân tay idempotency, vì vậy cùng một key nhưng có payload khác sẽ tạo ra xung đột.
- Giao diện người dùng xác định các trường mà một lệnh cần thông qua `stateMachine.commands[].payload` và kiểu dữ liệu của các cột, sau đó yêu cầu người dùng nhập những trường đó khi thực thi lệnh.
- Việc thêm một ứng dụng vẫn không làm thay đổi mã của Tier 1 hoặc Tier 2.

Các khả năng chưa được hỗ trợ và không được tìm cách обход qua bằng cách triển khai trong gói ứng dụng:

- điều kiện kiểm tra lệnh vượt ngoài `recordFilter`, chẳng hạn so sánh hai cột hoặc áp dụng ngưỡng số tiền theo vai trò;
- các cột được tính toán, chẳng hạn tổng giá trị được suy ra từ các dòng trong bảng con;
- điều kiện tiên quyết đối với các dòng trong bảng con, chẳng hạn "phải có ít nhất một dòng";
- các tác động khác ngoài `create_work_item`.

Mỗi khả năng trong số này đều là một ứng viên cho quyết định 4.

## Các phương án đã cân nhắc {#alternatives-considered}

- **Dịch vụ ứng dụng (phương án 3).** Đây là phương án linh hoạt nhất, nhưng mỗi ứng dụng sẽ trở thành một thành phần triển khai riêng với thông tin xác thực, quy trình nâng cấp và hoạt động đánh giá bảo mật riêng. Nền tảng cũng không còn có thể suy ra quyền, hoạt động kiểm toán và việc kiểm tra phiên bản từ các khai báo; đồng thời, nguyên tắc "thêm ứng dụng không làm thay đổi mã" sẽ không còn đúng. Bị từ chối.
- **Đưa các quyết định vào workflow.** Một luồng phê duyệt hoặc từ chối lệnh sẽ chạy sau transaction của lệnh hoặc cần một transaction thứ hai. Khi đó, trạng thái, kiểm toán và sự kiện có thể không nhất quán; đồng thời, phải bảo đảm an toàn khi thử lại riêng cho từng luồng. Bị từ chối; workflow chỉ phản ứng, không đưa ra quyết định.
- **Ngôn ngữ script trong manifest.** Các biểu thức được cap-process đánh giá có thể đồng thời hỗ trợ điều kiện kiểm tra và các trường được tính toán, nhưng chúng đòi hỏi một sandbox, giới hạn chi phí thực thi và một cơ chế biểu đạt thứ hai cho những chức năng mà bộ lọc và phạm vi truy cập hiện đã đáp ứng. Chưa lựa chọn phương án này; thay vào đó, các cấu trúc khai báo sẽ được bổ sung từng bước.