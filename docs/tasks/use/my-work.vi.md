---
title: Việc của tôi
description: Phê duyệt, từ chối và theo dõi các bản ghi và work item đang chờ bạn.
diataxis: how-to
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Việc của tôi

Mục tiêu: xử lý các bản ghi và work item đang chờ bạn.

Chọn **Việc của tôi** trong sidebar Workspace. Trang có hai danh sách. Chúng
trông giống nhau nhưng lấy dữ liệu từ các nguồn khác nhau:

- **Chờ tôi xử lý**, hộp thư đến của bản ghi, được xác định từ trạng thái bản
  ghi. Danh sách gồm các bản ghi có trạng thái hiện tại cho phép một trong các
  vai trò của bạn chạy command.
- Danh sách work item bên dưới hiển thị các tác vụ được workflow mở, chẳng hạn
  **Duyệt yêu cầu mua sắm**.

Trang chủ **Không gian của tôi** hiển thị bản xem trước của cả hai: ba bản ghi
mới nhất trong hộp thư **Chờ tôi xử lý** và tối đa năm work item trong mục
**Cần bạn chú ý**. Mỗi bản xem trước liên kết đến
**Xem tất cả trong Việc của tôi**.

Tùy thuộc vào vai trò và ứng dụng bạn có thể mở, bạn có thể thấy một, cả hai
hoặc không thấy danh sách nào.

## Nên dùng danh sách nào {#which-list-to-use}

Người phê duyệt nên làm việc từ mục **Chờ tôi xử lý**:

- Mục này hiển thị các bản ghi mà vai trò của bạn có thể xử lý ngay, tối đa 20
  bản ghi cho mỗi ứng dụng, bảng và vai trò (xem bên dưới). Quy tắc này áp
  dụng cho cả quản lý và bộ phận tài chính.
- Mục này áp dụng bộ lọc bản ghi của từng command, vì vậy chỉ hiện bản ghi mà
  bạn có thể chạy command tương ứng. Người gửi thấy bản nháp (**Nháp**) của
  mình đang chờ gửi.
- Bản ghi rời khỏi danh sách ngay khi trạng thái thay đổi.

Work item đóng vai trò nhắc việc. Trong quy trình procurement, chỉ quản lý
phòng ban nhận work item; work item đóng khi đề nghị được phê duyệt, từ chối
hoặc hủy. Bộ phận tài chính không nhận work item.

## Chờ tôi xử lý {#chờ-tôi-xử-lý}

Với mỗi ứng dụng và vai trò bạn có, trang truy vấn các bảng có command bạn
được phép chạy và hiển thị các bản ghi có trạng thái là trạng thái bắt đầu của
một trong các command đó. Danh sách được sắp xếp theo thời điểm cập nhật gần
nhất.

- Danh sách hiển thị tối đa 20 bản ghi cho mỗi ứng dụng, bảng và vai trò. Không
  có nút “xem thêm”: để tìm bản ghi cũ hơn, mở danh sách của ứng dụng (ví dụ
  **Yêu cầu mua sắm**) rồi sắp xếp hoặc lọc.
- Quyền đọc cùng phạm vi bản ghi cũng được áp dụng cho danh sách, vì vậy bạn
  không thấy bản ghi mà mình không thể đọc.
- Nếu truy vấn thất bại, danh sách hiển thị **Một số hồ sơ chưa tải được. Hãy
  thử lại.** cùng nút **Thử lại**, thay vì che giấu lỗi.

Chọn một bản ghi để mở bằng vai trò có thể xử lý bản ghi đó. Các thao tác bạn
có thể chạy sẽ hiển thị trên bản ghi.

## Work item {#work-items}

Danh sách work item tải tác vụ từ các ứng dụng mà vai trò của bạn có quyền đọc
work item. Mỗi mục có tiêu đề, mô tả, mức ưu tiên, cột trên bảng, bản ghi
nguồn và thời điểm tạo.

- Các mục đã hoàn tất (cột bảng **Hoàn tất**, `DONE`) sẽ bị ẩn.
- Lọc các mục đã tải theo **Ứng dụng** và **Mức ưu tiên**.
- Danh sách tải 20 mục mỗi lần. Chọn **Tải thêm** để lấy 20 mục tiếp theo.

Work item liên kết đến bản ghi nguồn. Khi mở work item, hệ thống tải lại vai
trò của bạn trước khi đọc bản ghi, vì vậy vai trò bị thu hồi sẽ lập tức ngăn
bạn đọc bản ghi. Thao tác trên bản ghi được cập nhật trong vòng 5 giây
([Khi thay đổi có hiệu lực](../administer/users-and-roles.md#when-a-change-takes-effect)).

## Phê duyệt đề nghị {#approve-a-request}

1. Mở đề nghị từ **Chờ tôi xử lý**, work item hoặc danh sách của ứng dụng.
2. Kiểm tra các trường, file báo giá đính kèm và **Lịch sử**. Báo giá cần hiển
   thị **Tệp đã quét xong và an toàn.**.
3. Với vai trò quản lý phòng ban, chọn **Duyệt**, rồi **Xác nhận Duyệt**. Đề
   nghị chuyển từ **Chờ quản lý duyệt** sang **Chờ duyệt ngân sách**.
4. Với vai trò bộ phận tài chính, chọn **Duyệt ngân sách**, rồi
   **Xác nhận Duyệt ngân sách**. Đề nghị chuyển sang **Đã duyệt**.

Kết quả mong đợi: trang hiển thị **Duyệt đã hoàn tất.** hoặc
**Duyệt ngân sách đã hoàn tất.** và bản ghi rời khỏi hộp thư của bạn.

### Nếu phê duyệt bị từ chối {#if-an-approval-is-refused}

| Thông báo (nghĩa tiếng Anh) | Mã | Nguyên nhân thường gặp | Cần làm |
| --- | --- | --- | --- |
| Vai trò hiện tại không được thực hiện hành động này trên hồ sơ. (Your acting role can't run this action on this record.) | `403` | Sai vai trò đang dùng hoặc bạn là người gửi: không ai được phê duyệt đề nghị của chính mình | Đổi **Vai trò đang dùng**. Nếu đây là đề nghị của bạn, quản lý khác phải phê duyệt |
| Hồ sơ này không khả dụng với vai trò hiện tại. (This record isn't available to your acting role.) | `404` | Đề nghị ngoài phạm vi của bạn, ví dụ thuộc phòng ban khác, hoặc bạn đã chuyển sang phòng ban khác | Kiểm tra vai trò đang dùng. Nếu bạn cần thấy đề nghị, hãy nhờ điều hành viên kiểm tra phòng ban của bạn |
| Hồ sơ vừa được người khác thay đổi. Hãy tải lại rồi thử lại. (Someone else changed the record.) | `409` | Có người đã thao tác trên bản ghi từ lúc bạn tải bản ghi | Chọn **Tải lại hồ sơ**. Nếu bản ghi vẫn chờ bạn xử lý, hãy thử lại |
| Tệp đính kèm chưa được quét xong hoặc bị chặn. Hãy chờ quét xong hoặc tải tệp khác. (The attachment isn't scanned yet or was blocked.) | `422` | Báo giá chưa được quét sạch | Từ chối đề nghị kèm lý do hoặc yêu cầu người gửi thay báo giá. Chỉ người gửi mới có thể thay file, và chỉ khi đề nghị còn là bản nháp |

## Từ chối đề nghị {#reject-a-request}

1. Chọn **Từ chối**.
2. Điền **Rejection reason** (bắt buộc) và chọn **Xác nhận Từ chối**.

Kết quả mong đợi: trạng thái chuyển thành **Bị từ chối**. Lý do được lưu cùng
thay đổi trạng thái và hiển thị cho người gửi. Đề nghị đã bị từ chối là trạng
thái kết thúc. Nếu không nhập lý do, thao tác bị từ chối với thông báo
**Rejection reason là bắt buộc.**. Nhãn này hiển thị bằng tiếng Anh vì
manifest procurement không đặt nhãn tiếng Việt cho trường này; UI tạo nhãn từ
tên cột `rejection_reason`.

## Khi danh sách trống {#when-a-list-is-empty}

- **Không có ứng dụng:** **Tài khoản của bạn chưa có ứng dụng nào.** Bạn không
  có vai trò trong ứng dụng đã cài. Hãy nhờ điều hành viên cấp vai trò.
- **Hộp thư không có mục:** **Không có hồ sơ nào đang chờ bạn xử lý.** Không có
  bản ghi nào ở trạng thái mà vai trò của bạn có thể xử lý. Bản nháp chỉ người
  gửi xem được, không xuất hiện với quản lý.
- **Không có work item:** **Chưa có việc nào dành cho tài khoản của bạn.**
  Workflow chưa mở work item. Các mục sẽ xuất hiện sau vài giây kể từ command
  kích hoạt workflow.
- **Quyền vừa thay đổi:** chọn **Làm mới quyền** trên thanh trên cùng. Bạn
  không cần đăng nhập lại. Quyền đọc cập nhật ngay, thao tác cập nhật trong
  vòng 5 giây và danh sách tự cập nhật trong vòng 60 giây
  ([Khi thay đổi có hiệu lực](../administer/users-and-roles.md#when-a-change-takes-effect)).

## Liên quan {#related}

- [Đề nghị](requests.md): tạo và gửi đề nghị.
- [Triển khai workflow và sự kiện](../../reference/api/events.md): cách command
  mở work item.
- [Tích hợp UI](../develop/integrate-the-ui.md#7-work-items): các lệnh gọi
  phía sau hai danh sách.
