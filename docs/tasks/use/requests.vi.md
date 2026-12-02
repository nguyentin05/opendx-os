---
title: Đề nghị
description: Tạo, gửi và theo dõi đề nghị mua sắm trong Workspace UI.
diataxis: how-to
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Đề nghị

Mục tiêu: tạo, gửi và theo dõi đề nghị mua sắm trong Workspace UI.

Trang này dùng ứng dụng procurement (**Mua sắm vật tư**) làm ví dụ. Đề nghị
được xử lý theo chuỗi phê duyệt cố định: bạn tạo và gửi đề nghị, quản lý phòng
ban xem xét, rồi bộ phận tài chính phê duyệt ngân sách. Không ai được phê duyệt
đề nghị của chính mình.
[Lệnh và trạng thái](../../concepts/building-blocks/commands-and-states.md)
giải thích mô hình trạng thái, command và version.

## Trước khi bắt đầu {#before-you-begin}

1. Mở Workspace UI và đăng nhập.
2. Mở **Mua sắm vật tư** từ **Không gian của tôi** (home) hoặc mục
   **Ứng dụng** trong sidebar.
3. Nếu bạn có nhiều hơn một vai trò trong ứng dụng, chọn
   **Vai trò đang dùng** rồi chọn **Tạo và gửi yêu cầu mua sắm**. Đây là vai
   trò người gửi đề nghị `role_procurement_requester`. Nếu bạn chỉ có một vai
   trò, điều khiển này sẽ không xuất hiện.

Nếu không thấy ứng dụng, có thể bạn chưa có vai trò trong ứng dụng đó. Bạn cũng
cần thuộc một phòng ban: nếu không, đề nghị mới không thể lưu được. Hãy yêu cầu
điều hành viên nền tảng cấp cả hai
([Thiết lập chuỗi phê duyệt mua sắm](../administer/users-and-roles.md#set-up-the-procurement-approval-chain)).

## Tạo đề nghị {#create-a-request}

1. Mở **Yêu cầu mua sắm** và chọn **Tạo mới**.
2. Điền các trường:

    | Trường | Để lưu | Để gửi | Ý nghĩa |
    | --- | --- | --- | --- |
    | **Tên nhà cung cấp** | Bắt buộc | Bắt buộc | Tên nhà cung cấp |
    | **Mô tả hàng hoá** | Bắt buộc | Bắt buộc | Mặt hàng bạn muốn mua |
    | **Số tiền báo giá** | Bắt buộc | Bắt buộc | Giá được báo, lớn hơn 0 |
    | **Tệp báo giá của nhà cung cấp** | Tùy chọn | Bắt buộc, đã quét sạch | Báo giá của nhà cung cấp, là file ([Đính kèm báo giá](#attach-the-quote)) |
    | **Nhà cung cấp** | Tùy chọn | Tùy chọn | Nhà cung cấp trong danh sách của ứng dụng |

3. Chọn **Lưu hồ sơ**.

Kết quả mong đợi: đề nghị ở trạng thái **Nháp**, version `1`. Chỉ bạn mới đọc
được bản nháp. Mỗi lần chỉnh sửa sẽ tăng version. Để sửa bản nháp, mở bản ghi
và chọn **Sửa hồ sơ**.

## Đính kèm báo giá {#attach-the-quote}

Bạn có thể lưu bản nháp mà chưa đính kèm báo giá, nhưng không thể gửi đề nghị
cho đến khi đã đính kèm báo giá và file được quét xác nhận an toàn.

1. Trong biểu mẫu tạo hoặc sửa, chọn file tại **Tệp báo giá của nhà cung cấp**.
   Dùng file PDF, PNG hoặc JPEG tối đa 20 MiB. File bắt đầu tải lên ngay khi
   bạn chọn; trong lúc tải, giao diện hiển thị **Đang tải tệp…**.
2. Chờ quét. Trường hiển thị trạng thái quét và tự cập nhật:

    | Thông báo | Trạng thái | Cần làm |
    | --- | --- | --- |
    | Đang chờ quét tệp. | Đang chờ quét (`QUARANTINED`) | Chờ; bạn vẫn có thể lưu bản nháp |
    | Tệp đã quét xong và an toàn. | Sạch (`CLEAN`) | Không cần làm gì; **Tải tệp** đã dùng được |
    | Tệp bị chặn vì phát hiện mã độc. | Bị từ chối (`INFECTED`) | Chọn file khác. **Lưu hồ sơ** sẽ bị vô hiệu hóa khi file bị từ chối còn được chọn |
    | Không lấy được trạng thái quét tệp. | Không đọc được trạng thái | Chọn **Kiểm tra lại trạng thái quét** |

3. Chọn **Lưu hồ sơ**.

Kết quả mong đợi: đề nghị hiển thị tên file và trạng thái
**Tệp đã quét xong và an toàn.**. Nền tảng giữ file trong vùng cách ly cho đến
khi bộ quét xác nhận file an toàn. Tệp đính kèm là bất biến: chọn file khác sẽ
tạo danh tính file và lượt quét mới. Để tìm hiểu cách ly và quét file hoạt động,
xem [File](../../concepts/building-blocks/files.md).

## Gửi đề nghị {#submit}

1. Khi đề nghị đang ở trạng thái **Nháp**, mở đề nghị và chọn **Gửi duyệt**.
2. Chọn **Xác nhận Gửi duyệt**.

Command kiểm tra:

- vai trò đang dùng là vai trò người gửi đề nghị và bạn có thể đọc bản ghi;
- version bạn đang xem vẫn là version hiện hành;
- mọi trường bắt buộc đã được điền;
- báo giá đã được đính kèm và quét xác nhận an toàn.

Kết quả mong đợi: trang hiển thị **Gửi duyệt đã hoàn tất.**, trạng thái chuyển
thành **Chờ quản lý duyệt** và workflow tạo work item xem xét cho quản lý phòng
ban của bạn.

### Nếu thao tác bị từ chối {#if-the-action-is-refused}

Thay vào đó, trang sẽ hiển thị một trong các thông báo sau:

| Thông báo (nghĩa tiếng Anh) | Mã | Cần làm |
| --- | --- | --- |
| Cần đính kèm Tệp báo giá của nhà cung cấp trước khi Gửi duyệt. (Attach the quote before submitting.) | — | Đính kèm báo giá, lưu rồi gửi lại |
| Tệp đính kèm chưa được quét xong hoặc bị chặn. Hãy chờ quét xong hoặc tải tệp khác. (The attachment isn't scanned yet or was blocked.) | `422` | Mở đề nghị. Nếu file hiển thị **Đang chờ quét tệp.**, hãy chờ; nếu file bị chặn, chọn file khác, lưu rồi gửi lại |
| Hồ sơ vừa được người khác thay đổi. Hãy tải lại rồi thử lại. (Someone else changed the record.) | `409` | Chọn **Tải lại hồ sơ**, kiểm tra thay đổi rồi thử lại |
| Vai trò hiện tại không được thực hiện hành động này trên hồ sơ. (Your acting role can't run this action on this record.) | `403` | Chuyển **Vai trò đang dùng** sang **Tạo và gửi yêu cầu mua sắm**; nếu không có vai trò đó, hãy hỏi điều hành viên |
| Hồ sơ này không khả dụng với vai trò hiện tại. (This record isn't available to your acting role.) | `404` | Kiểm tra vai trò đang dùng. Chỉ người gửi mới đọc được bản nháp của mình |
| Dữ liệu của hành động không hợp lệ… hoặc *field* là bắt buộc. (Invalid data, or a required field is missing.) | `400` | Sửa trường được nêu và thử lại |
| Phiên đăng nhập đã hết hạn. Hãy đăng nhập lại. (Your session expired.) | `401` | Đăng nhập lại |

Các thông báo tương tự áp dụng cho mọi thao tác trên bản ghi, bao gồm cả phê
duyệt trong [Việc của tôi](my-work.md#if-an-approval-is-refused).

## Theo dõi trạng thái {#follow-the-state}

| Trạng thái | Nhãn trong UI | Ai thao tác tiếp theo |
| --- | --- | --- |
| `DRAFT` | Nháp | Bạn: sửa, gửi hoặc hủy |
| `SUBMITTED` | Chờ quản lý duyệt | Quản lý phòng ban phê duyệt hoặc từ chối; bạn vẫn có thể hủy |
| `BUDGET_REVIEW` | Chờ duyệt ngân sách | Bộ phận tài chính: duyệt ngân sách hoặc từ chối |
| `APPROVED` | Đã duyệt | Không ai; đề nghị đã ở trạng thái kết thúc |
| `REJECTED` | Bị từ chối | Không ai; hãy đọc lý do |
| `CANCELLED` | Đã huỷ | Không ai; bạn đã hủy đề nghị |

Khi từ chối, hệ thống lưu lý do. Mở bản ghi để đọc lý do đó. Bạn không thể sửa
hoặc gửi lại đề nghị đã bị từ chối hoặc đã hủy. Thay vào đó, hãy tạo đề nghị
mới.

Nếu bạn đồng thời là quản lý trong phòng ban của mình, một quản lý khác phải
phê duyệt đề nghị. Nếu không có người khác, hãy hỏi điều hành viên hoặc hủy đề
nghị.

## Đọc lịch sử {#read-the-history}

Mở đề nghị và xem mục **Lịch sử**. Mục này liệt kê lần lượt từng thay đổi,
thời gian, người thực hiện, thao tác, trạng thái sau thao tác và vai trò đang
dùng. Lịch sử tải lại khi version bản ghi thay đổi. Vai trò không có quyền
đọc bản ghi sẽ không thấy lịch sử.

## Hủy đề nghị {#cancel}

1. Khi đề nghị ở trạng thái **Nháp** hoặc **Chờ quản lý duyệt**, chọn
   **Huỷ yêu cầu**.
2. Chọn **Xác nhận Huỷ yêu cầu**.

Kết quả mong đợi: trạng thái chuyển thành **Đã huỷ** và đề nghị rời khỏi chuỗi
phê duyệt.

## Bạn có thể xem gì {#what-you-can-see}

- Người gửi thấy các đề nghị của chính họ (phạm vi `own`).
- Quản lý thấy đề nghị trong phòng ban của mình, nhưng không thấy bản nháp.
- Bộ phận tài chính thấy đề nghị trong toàn tổ chức sau khi chúng rời trạng
  thái bản nháp.

Backend thực thi các quy tắc này, không phải màn hình. Xem
[Ghi dữ liệu, version và audit](../../reference/data-contracts/writes-and-versions.md)
để biết hợp đồng command và
[Danh tính, vai trò và phạm vi](../../reference/data-contracts/identity-and-roles.md)
để biết quy tắc phạm vi.

Tiếp theo: [phê duyệt hoặc từ chối việc đang chờ bạn](my-work.md).
