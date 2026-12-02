---
title: Bắt đầu nhanh
description: Tạo dữ liệu tổ chức demo, chạy đề nghị mua sắm qua chuỗi phê duyệt và kiểm tra kết quả trong Workspace UI.
diataxis: tutorial
status: active
last_reviewed: 2026-12-02
source_reviewed: 2026-12-02
---

# Bắt đầu nhanh: phê duyệt đề nghị mua sắm

Trong hướng dẫn này, bạn tạo dữ liệu tổ chức demo, chạy script đưa một đề nghị
mua sắm qua toàn bộ chuỗi phê duyệt của ứng dụng mẫu procurement, rồi kiểm tra
kết quả trong Workspace UI. Script đăng nhập bằng các tài khoản demo và gọi
cùng gateway mà UI sử dụng: tải lên báo giá để quét virus, tạo đề nghị qua
GraphQL và chuyển đề nghị qua các trạng thái bằng những command có kèm version
của bản ghi. Phần cuối tùy chọn hướng dẫn bạn tự gửi và phê duyệt đề nghị trong
UI.

Workspace UI hiển thị bằng tiếng Việt. Trang này giữ nguyên nhãn trên giao
diện dưới dạng **in đậm**, kèm bản dịch tiếng Anh trong ngoặc.

## Trước khi bắt đầu {#before-you-begin}

- Hoàn tất [Cài đặt](installation.md). `scripts/test-compose.sh` kết thúc bằng
  `[test-compose] PASS` và in `PASS  procurement Ready`, nghĩa là Operator đã
  cài ứng dụng procurement.
- Cài Python 3.12 trở lên để chạy `scripts/seed-demo.py` (xem
  [Cài đặt](installation.md)).

## Tạo dữ liệu tổ chức demo {#seed-the-demo-organization}

Từ thư mục gốc của repository, chạy:

```bash
scripts/seed-demo.py seed
```

Lệnh chờ tối đa 180 giây để Operator đăng ký vai trò của các ứng dụng. Sau đó
lệnh tạo ba phòng ban và sáu tài khoản Keycloak, rồi in một dòng như
`Demo accounts (password: Demo@2026), sign in at http://localhost:5173`,
tiếp theo là bảng tài khoản. Bạn có thể chạy lại lệnh an toàn.

Mọi tài khoản demo đều dùng mật khẩu `Demo@2026`, trừ khi bạn đặt biến
`DEMO_PASSWORD` trong `.env` hoặc shell trước khi chạy `seed` (giá trị trong
shell được ưu tiên). Khi có `DEMO_PASSWORD`, script in tên biến thay vì mật khẩu.

| Tài khoản | Phòng ban | Vai trò |
| --- | --- | --- |
| `an.nguyen` | Phòng Kinh doanh (Sales) | người gửi đề nghị procurement, nhân viên timesheet |
| `cuong.le` | Phòng Kinh doanh (head) | người gửi đề nghị và quản lý procurement, quản lý thư viện tri thức của ứng dụng, quản lý timesheet |
| `binh.tran` | Phòng Kỹ thuật (Engineering) | người gửi đề nghị procurement, kỹ thuật viên maintenance, nhân viên timesheet |
| `dung.pham` | Phòng Kỹ thuật (head) | quản lý procurement, quản lý maintenance, quản lý timesheet |
| `giang.vo` | Phòng Tài chính (Finance) | bộ phận tài chính procurement, nhân viên timesheet |
| `quan.tri` | Phòng Tài chính | điều hành viên nền tảng, kiểm toán viên, quản trị nhân sự |

Theo mặc định, `ENABLED_CAPABILITIES` trong `.env` có `cap-ai`, vì vậy năm tài
khoản nghiệp vụ cũng nhận vai trò Personal Library (`role_library_user`).
Thư viện và Trợ lý chỉ hoạt động sau khi bạn khởi động dịch vụ tri thức bằng
`make ai-up` và kết nối model AI. `make ai-up` khởi động dự án Compose mới với
Keycloak rỗng, vì vậy hãy tạo dữ liệu demo lại sau đó; xem phần
*Service đang chạy* trong [Cài đặt](installation.md).

## Chạy quy trình phê duyệt {#run-the-approval-flow}

Chạy một đề nghị qua toàn bộ chuỗi phê duyệt:

```bash
scripts/seed-demo.py flow
```

Script thực hiện các bước sau:

1. Tạo đề nghị mua màn hình 27 inch (**Màn hình 27 inch**) với tư cách
   `an.nguyen`, tải báo giá lên cap-process và để ClamAV quét. Script chờ kết
   quả quét tối đa 180 giây (`SCAN_WAIT_SECONDS`).
2. Cho thấy quản lý không thể thao tác trên bản nháp (`404`).
3. Gửi đề nghị bằng command có version, rồi hiển thị work item duyệt (tác vụ
   trong hàng đợi của người dùng) mà workflow trong Kestra mở ra.
4. Cho thấy các trường hợp bị từ chối: quản lý phòng ban khác (`404`) và người
   gửi đề nghị thử phê duyệt (`403`).
5. Phê duyệt đề nghị với tư cách quản lý phòng ban, chuyển trạng thái sang
   `BUDGET_REVIEW`, rồi phê duyệt với tư cách bộ phận tài chính, chuyển sang
   `APPROVED`.
6. Cho thấy quản lý không thể phê duyệt đề nghị của chính mình (`403`).
7. Với đề nghị khác, thử từ chối mà không có lý do (`400`), từ chối kèm lý do,
   rồi cho thấy người gửi đọc được lý do.

Kết quả mong đợi: script in bảng có các cột `Step`, `Who`, `Acting as` và
`Result`. Dòng đầu tiên hiển thị đề nghị mới ở trạng thái `DRAFT`; mọi dòng
sau kết thúc bằng `[ok]`. Dòng có `UNEXPECTED` là bước kiểm tra thất bại. Dòng
cuối, `Audit trail of the first request:`, liệt kê từng thao tác trên đề nghị
đầu tiên cùng vai trò đã thực hiện.

`404` nghĩa là bản ghi nằm ngoài phạm vi của người gọi, chẳng hạn bản nháp của
người khác hoặc đề nghị thuộc phòng ban khác; bản ghi bị ẩn thay vì bị từ chối.
`403` nghĩa là người gọi xem được bản ghi nhưng vai trò của họ không được chạy
command đó.

Nếu có lỗi:

- `Keycloak admin sign-in failed`: stack chưa chạy hoặc mật khẩu quản trị
  Keycloak trong `.env` đã thay đổi sau lần khởi động đầu tiên.
- `roles not registered yet`: Operator chưa cài ứng dụng. Chờ lần reconcile
  tiếp theo (30 giây) hoặc kiểm tra `docker compose logs operator`.
- `the quote was not scanned in time`: ClamAV có thể vẫn đang tải cơ sở dữ liệu
  virus. Kiểm tra `docker compose logs clamav cap-process`, rồi chạy lại `flow`.
- Dòng có `UNEXPECTED`: chạy lại `flow`; nếu vẫn lặp lại, xem
  [Khắc phục sự cố](../tasks/operate/troubleshooting.md).

Để thử các kịch bản demo khác, chạy:

```bash
scripts/seed-demo.py scopes   # dữ liệu mỗi người nhìn thấy qua gateway
scripts/seed-demo.py admin    # cấp và thu hồi vai trò
scripts/seed-demo.py org      # thêm phòng ban và chuyển người dùng
scripts/seed-demo.py lines    # danh sách nhà cung cấp và dòng hàng của đề nghị
```

## Kiểm tra kết quả {#inspect-the-result}

1. Mở Workspace UI tại <http://localhost:5173> (hoặc cổng
   `WORKSPACE_UI_PORT` bạn đã đặt trong `.env`), chọn **Đăng nhập** rồi đăng
   nhập bằng `an.nguyen`.
2. Trong sidebar, bên dưới **Ứng dụng**, mở **Mua sắm vật tư**, rồi
   **Yêu cầu mua sắm**. Chọn **Mở** trên **Màn hình 27 inch**. Trạng thái của
   đề nghị là **Đã duyệt**; **Lịch sử** liệt kê **Tạo hồ sơ**, **Gửi duyệt**,
   **Duyệt** và **Duyệt ngân sách**, cùng người thực hiện và vai trò của họ.
3. Chọn **Đăng xuất** trên thanh trên cùng và đăng nhập bằng `cuong.le`. Mở
   **Mua sắm vật tư**. Vì `cuong.le` có một số vai trò trong ứng dụng procurement,
   điều khiển **Vai trò đang dùng** xuất hiện. Chuyển giữa vai trò người gửi
   và quản lý (vai trò thứ ba, quản lý tri thức, chỉ duy trì thư viện tri thức
   của ứng dụng): với vai trò quản lý, danh sách có cả đề nghị của người khác
   trong phòng ban, như **Màn hình 27 inch**, nhưng không hiển thị bản nháp của
   họ.
4. Truy vấn các dòng trong PostgreSQL:

    ```bash
    docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
      -c "SELECT status, version FROM domain.procurement_requests"'
    ```

    Truy vấn trả về `status` và `version` của mỗi đề nghị mua sắm.

## Tùy chọn: tự gửi và phê duyệt đề nghị {#optional-submit-and-approve-a-request-yourself}

Phần này thực hiện cùng chuỗi phê duyệt trong UI. Không thể gửi đề nghị cho đến
khi báo giá được quét và xác nhận an toàn, vì vậy hãy chuẩn bị file PDF, PNG
hoặc JPEG tối đa 20 MiB để dùng làm báo giá. Trang
[Đề nghị](../tasks/use/requests.md) mô tả chi tiết từng bước.

1. Đăng nhập bằng `an.nguyen`, mở **Mua sắm vật tư**, rồi **Yêu cầu mua sắm**.
   Chọn **Tạo mới**, điền **Tên nhà cung cấp**, **Mô tả hàng hoá** và **Số
   tiền báo giá**, chọn file tại **Tệp báo giá của nhà cung cấp**, rồi chọn
   **Lưu hồ sơ**.

    Kết quả mong đợi: đề nghị ở trạng thái **Nháp**.

2. Mở đề nghị. Quá trình quét có thể mất một hoặc hai phút; mở lại đề nghị cho
   đến khi báo giá hiển thị **Tệp đã quét xong và an toàn.**. Sau đó chọn
   **Gửi duyệt**, rồi **Xác nhận Gửi duyệt**.

    Kết quả mong đợi: trạng thái chuyển thành **Chờ quản lý duyệt**.

3. Đăng xuất rồi đăng nhập bằng `cuong.le`. Mở **Việc của tôi** trong sidebar.
   Trong **Chờ tôi xử lý**, mở đề nghị; đề nghị sẽ được mở bằng vai trò quản lý.
   Chọn **Duyệt**, rồi **Xác nhận Duyệt**.

    Kết quả mong đợi: trạng thái chuyển thành **Chờ duyệt ngân sách**.

4. Đăng xuất rồi đăng nhập bằng `giang.vo`. Trong **Việc của tôi**, ở mục
   **Chờ tôi xử lý**, mở đề nghị. Chọn **Duyệt ngân sách**, rồi
   **Xác nhận Duyệt ngân sách**.

    Kết quả mong đợi: trạng thái chuyển thành **Đã duyệt** và **Lịch sử** liệt
    kê cả bốn bước.

## Những gì bạn đã dùng {#what-you-used}

| Bước | Hợp đồng |
| --- | --- |
| Đăng nhập và vai trò đang dùng | [Danh tính, vai trò và phạm vi](../reference/data-contracts/identity-and-roles.md) |
| Ghi bản ghi và version | [Ghi dữ liệu, version và audit](../reference/data-contracts/writes-and-versions.md) |
| Command và chuyển trạng thái | [Lược đồ manifest](../reference/manifest/schema.md) |
| Sự kiện workflow | [Triển khai workflow và sự kiện](../reference/api/events.md) |
| Cách ly file | [File, OT và BI](../reference/data-contracts/files-ot-bi.md) |

Tiếp tục với [các hướng dẫn](../tutorials/index.md) để thêm ứng dụng, hoặc
đọc [khái niệm](../concepts/index.md) để hiểu các tầng.
