# Đóng góp cho OpenDX-OS

**Tiếng Việt** | [English](CONTRIBUTING.en.md)

Cảm ơn bạn đã quan tâm đến OpenDX-OS. Hướng dẫn này trình bày cách báo lỗi, đề
xuất thay đổi và đưa một pull request đến khi được merge.

Mọi người tham gia dự án đều cần tuân theo
[bộ quy tắc ứng xử](CODE_OF_CONDUCT.md).

## Các cách đóng góp

- Báo lỗi hoặc đề xuất tính năng tại
  [GitHub Issues](https://github.com/nguyentin05/opendx-os/issues), dùng các mẫu
  issue có sẵn.
- Cải thiện tài liệu, bao gồm bản dịch tiếng Việt.
- Sửa lỗi hoặc hiện thực một tính năng đã có issue.
- Viết gói ứng dụng mẫu cho một quy trình nghiệp vụ mới.

Lỗ hổng bảo mật cần được báo cáo riêng tư theo
[chính sách bảo mật](SECURITY.md). Không mở issue công khai cho các lỗ hổng này.

## Trước khi bắt đầu

Với thay đổi lớn hơn một bản sửa nhỏ, hãy mở issue hoặc bình luận vào issue sẵn
có trước, để thống nhất hướng làm trước khi viết mã. Thay đổi một hợp đồng dùng
chung, như lược đồ manifest, hợp đồng dữ liệu hay API, bắt buộc phải qua bước
thảo luận này, vì nó ảnh hưởng đến mọi ứng dụng và năng lực.

Đọc các phần tài liệu liên quan đến thay đổi của bạn:

- [Kiến trúc](https://nguyentin05.github.io/opendx-os/architecture/) và
  [các quyết định kiến trúc](https://nguyentin05.github.io/opendx-os/adr/)
- [Hợp đồng dữ liệu](https://nguyentin05.github.io/opendx-os/reference/data-contracts/)
- [Tiêu chí bảo mật và nghiệm thu](https://nguyentin05.github.io/opendx-os/reference/security/)
- [Thêm một ứng dụng](https://nguyentin05.github.io/opendx-os/guides/adding-an-app/)

Thay đổi đi ngược một quyết định đã được chấp nhận cần một ADR mới thay thế
quyết định đó.

## Chuẩn bị môi trường phát triển

Bạn cần Docker kèm Docker Compose v2, Git, Go (phiên bản trong
`operator/go.mod`), Node.js kèm npm, và Python 3.12 kèm PyYAML. Khởi động hệ
thống theo [hướng dẫn bắt đầu](https://nguyentin05.github.io/opendx-os/get-started/).

Trước khi mở pull request, chạy các kiểm tra liên quan đến thay đổi:

```bash
make check                                  # kiểm tra mã nguồn và ranh giới kiến trúc
python3 -m unittest discover -s tests -v    # kiểm thử Python
make test                                   # kiểm thử Go, kiểm thử và build giao diện
```

[Hướng dẫn kiểm chứng](https://nguyentin05.github.io/opendx-os/contribute/verification/)
liệt kê các kiểm tra cho từng module, gồm cả các kiểm thử cần hệ thống đang
chạy.

## Thực hiện thay đổi

- Mỗi pull request chỉ giải quyết một chủ đề. Không trộn refactor hay định dạng
  lại mã với thay đổi hành vi.
- Thêm hoặc cập nhật kiểm thử cho mọi thay đổi hành vi.
- Không đưa logic nghiệp vụ vào mã dùng chung: mã tầng 1 và tầng 2 không được
  phụ thuộc vào một ứng dụng cụ thể. `make check-architecture` kiểm tra điều
  này.
- Cập nhật tài liệu và `.env.example` trong cùng pull request khi thay đổi hành
  vi, cấu hình hoặc câu lệnh.

### Commit message và tiêu đề pull request

Dùng [Conventional Commits](https://www.conventionalcommits.org/). Pull request
được squash-merge, nên tiêu đề trở thành commit message và dòng ghi chú phát
hành:

```text
<type>(<scope>): <tóm tắt bằng tiếng Anh>
```

| Type | Dùng cho |
| :--- | :--- |
| `feat` | Tính năng mới |
| `fix` | Sửa lỗi |
| `docs` | Chỉ thay đổi tài liệu |
| `refactor`, `test`, `perf` | Thay đổi mã không làm đổi hành vi |
| `build`, `ci`, `chore` | Build, thư viện phụ thuộc và công cụ |

Scope là phần bị ảnh hưởng, như `operator`, `ui`, `ai`, `process` hoặc
`deploy`. Đánh dấu thay đổi không tương thích bằng `!` sau scope, ví dụ
`feat(operator)!: ...`, và mô tả cách chuyển đổi trong pull request.

## Pull request

1. Fork kho mã và tạo nhánh từ `main`.
2. Thực hiện thay đổi và chạy các kiểm tra ở trên.
3. Mở pull request và điền đủ mẫu: thay đổi gì, vì sao, đã kiểm chứng thế nào
   và phần nào chưa kiểm chứng.
4. Mọi kiểm tra CI bắt buộc phải đạt. Maintainer sẽ review và có thể yêu cầu
   chỉnh sửa.

## Tài liệu và bản dịch

Tài liệu dự án được viết bằng tiếng Anh, và bản tiếng Anh là bản gốc. Bản dịch
tiếng Việt của một trang (`page.vi.md`) không được thêm yêu cầu mới, và trang
tiếng Anh được ưu tiên khi hai bản khác nhau.

Các tệp cộng đồng ở thư mục gốc, `README`, `CONTRIBUTING`, `CODE_OF_CONDUCT`,
`SECURITY` và `ROADMAP`, có hai phiên bản: `X.en.md` là bản gốc tiếng Anh và
`X.md` là bản dịch tiếng Việt, được GitHub hiển thị mặc định. Thay đổi cả hai
trong cùng một pull request.

## Giấy phép

OpenDX-OS được cấp phép theo [Apache License 2.0](LICENSE). Khi gửi đóng góp,
bạn đồng ý rằng đóng góp đó được cấp phép theo cùng điều khoản, như mục 5 của
giấy phép quy định. Tệp mã nguồn mới cần có header giấy phép SPDX; xem
[vệ sinh mã nguồn](https://nguyentin05.github.io/opendx-os/contribute/source-hygiene/)
để biết header bắt buộc và quy tắc với mã của bên thứ ba.
