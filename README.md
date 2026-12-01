<div align="center">

<img src="assets/logo.png" alt="OpenDX-OS" width="400">

**Nền tảng mã nguồn mở cho các ứng dụng nội bộ của tổ chức**

[![License](https://img.shields.io/badge/license-Apache--2.0-2fb998?style=flat-square)](LICENSE)
[![CI](https://img.shields.io/github/actions/workflow/status/nguyentin05/opendx-os/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/nguyentin05/opendx-os/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/nguyentin05/opendx-os?style=flat-square&color=2fb998)](https://github.com/nguyentin05/opendx-os/releases)
[![Docs](https://img.shields.io/badge/t%C3%A0i_li%E1%BB%87u-tr%E1%BB%B1c_tuy%E1%BA%BFn-2fb998?style=flat-square)](https://nguyentin05.github.io/opendx-os/get-started/)

**Tiếng Việt** | [English](README.en.md)

</div>

OpenDX-OS đưa các quy trình nội bộ của một tổ chức, như mua sắm, bảo trì thiết
bị và chấm công, về chung một nền tảng tự vận hành. Mỗi quy trình được mô tả
thành một gói ứng dụng khai báo: dữ liệu cần lưu, các vai trò tham gia, các
trạng thái mà hồ sơ đi qua, và mỗi vai trò được xem, được làm gì. Nền tảng
dựng gói đó thành một ứng dụng hoàn chỉnh, gồm bảng dữ liệu, phân quyền, luồng
phê duyệt và giao diện, rồi cài đặt ngay khi hệ thống vẫn đang chạy.

Đăng nhập, phân quyền, nhật ký kiểm toán, lưu trữ tệp có quét virus và Trợ lý
AI là một phần của nền tảng, nên mọi ứng dụng đều có sẵn mà không cần viết thêm
mã backend. Cùng một cấu hình chạy được bằng Docker Compose trên một máy hoặc
trên Kubernetes.

OpenDX-OS do đội Devora (Trường Đại học Mở Thành phố Hồ Chí Minh) phát triển
cho cuộc thi OLP Phần mềm nguồn mở 2026.

## Tính năng

**Ứng dụng là bản khai báo**

- Cài ứng dụng khi nền tảng đang chạy: chép gói vào `apps/` (Compose) hoặc
  apply một tài nguyên `DXApplication` (Kubernetes). Ứng dụng sẵn sàng sau một
  chu kỳ reconcile, khoảng 30 giây, không cần build hay triển khai lại.
- Mỗi lệnh khai báo trạng thái nguồn, trạng thái đích, các vai trò được phép và
  bộ lọc hồ sơ. Ví dụ, trưởng phòng không thể tự duyệt đề nghị của chính mình.
- Operator so sánh cấu hình đang chạy với từng gói và khôi phục những quyền
  hoặc metadata bị sửa tay.

**Bảo mật và quản trị**

- Keycloak xác thực người dùng một lần cho mọi ứng dụng; nền tảng phân quyền
  từng yêu cầu theo vai trò và phòng ban, và vai trò bị thu hồi hết hiệu lực
  trong vài giây.
- Mỗi lệnh được kiểm tra theo phiên bản của hồ sơ, nên thay đổi dựa trên dữ
  liệu cũ bị từ chối thay vì ghi đè lên công việc mới hơn. Mỗi bước ghi lại ai
  thực hiện, lúc nào và với vai trò gì.
- Tệp tải lên được cách ly và quét bằng ClamAV trước khi bất kỳ ai tải về được.

**Năng lực dùng chung**

- Nhân sự: phòng ban và nhân viên, làm cơ sở để quyết định ai thấy hồ sơ nào.
- Quy trình: lệnh có kiểm tra phiên bản, tệp đính kèm, lịch sử hồ sơ và danh
  sách Việc của tôi cho từng người.
- Trí tuệ: Trợ lý AI trả lời từ tài liệu của tổ chức kèm trích dẫn, chỉ dùng
  những tài liệu người hỏi được phép đọc, cùng thư viện tài liệu cá nhân.
- Dữ liệu: dữ liệu thiết bị, xuất dữ liệu và phân tích kinh doanh đang được lên
  kế hoạch; xem [lộ trình](ROADMAP.md).

**Vận hành**

- Chạy trên một máy chủ bằng Docker Compose, hoặc trên Kubernetes (Amazon EKS,
  Google GKE, Azure AKS hay cụm tự quản lý) với cùng một cấu hình.
- Trên Kubernetes, các dịch vụ năng lực và ClamAV có thể giảm về 0 khi không có
  việc và khởi động lại khi có yêu cầu.
- Nhật ký, chỉ số và vết xử lý dùng OpenTelemetry.
- Khoá bí mật được sinh riêng cho mỗi lần cài đặt. Mọi thay đổi đều được quét
  bằng gitleaks, Trivy và CodeQL, và các tệp phát hành có chứng thực nguồn gốc
  build.

## Ảnh chụp màn hình

| Danh sách theo vai trò | Hồ sơ và lịch sử |
| :---: | :---: |
| <img src="docs/assets/landing/list.webp" alt="Danh sách đề nghị mua sắm" width="420"> | <img src="docs/assets/landing/detail.webp" alt="Hồ sơ đề nghị và lịch sử" width="420"> |
| **Việc của tôi** | **Người dùng và vai trò** |
| <img src="docs/assets/landing/work.webp" alt="Việc của tôi" width="420"> | <img src="docs/assets/landing/people.webp" alt="Người dùng và vai trò" width="420"> |

## Kiến trúc

| Tầng | Mục đích | Thành phần |
| :--- | :--- | :--- |
| 3. Ứng dụng | Mỗi quy trình nghiệp vụ là một gói, thêm hoặc gỡ khi nền tảng đang chạy | Mua sắm, bảo trì thiết bị, chấm công |
| 2. Năng lực | Các dịch vụ xây một lần, dùng chung cho mọi ứng dụng | Nhân sự (`cap-hr`), Quy trình (`cap-process`), Trí tuệ (`cap-ai`), Workspace UI |
| 1. Nền tảng | Định danh, phân quyền, lưu trữ, luồng công việc và API gateway | PostgreSQL, Keycloak, Hasura, APISIX, Kestra, SeaweedFS, ClamAV |

Xem [tổng quan kiến trúc](https://nguyentin05.github.io/opendx-os/architecture/)
và [các quyết định kiến trúc](https://nguyentin05.github.io/opendx-os/adr/).

## Bắt đầu

Yêu cầu: Docker kèm Docker Compose v2, Git và Python 3.12 trở lên.

```bash
git clone https://github.com/nguyentin05/opendx-os.git
cd opendx-os
scripts/init-env.sh             # tạo .env với khoá bí mật ngẫu nhiên
docker compose up -d --build
scripts/test-compose.sh         # chờ hệ thống sẵn sàng và kiểm tra từng dịch vụ

scripts/seed-demo.py seed       # tài khoản, phòng ban và vai trò mẫu
scripts/seed-demo.py flow       # chạy một đề nghị mua sắm qua luồng phê duyệt
```

Mở <http://localhost:5173> và đăng nhập bằng `an.nguyen` (người đề nghị),
`cuong.le` (trưởng phòng) hoặc `giang.vo` (tài chính). Mật khẩu mẫu được
`seed-demo.py` in ra.

[Hướng dẫn bắt đầu](https://nguyentin05.github.io/opendx-os/get-started/) đi qua
lượt phê duyệt đầu tiên. Đọc
[hướng dẫn cài đặt](https://nguyentin05.github.io/opendx-os/operations/installation/)
trước khi mở hệ thống cho người khác truy cập, và
[hướng dẫn Kubernetes](https://nguyentin05.github.io/opendx-os/operations/kubernetes/)
để triển khai lên cụm.

## Phát triển

Build từ mã nguồn cần Go (phiên bản trong `operator/go.mod`), Node.js kèm npm
cho `workspace-ui/`, và Python 3.12 kèm PyYAML.

```bash
make check                                  # kiểm tra kho mã và ranh giới kiến trúc
python3 -m unittest discover -s tests -v    # kiểm thử Python
make test                                   # kiểm thử Go, kiểm thử và build giao diện
```

| Thư mục | Nội dung |
| :--- | :--- |
| `platform/` | Cấu hình tầng 1: cơ sở dữ liệu, định danh, gateway và luồng công việc |
| `operator/` | `dxos-operator` và controller Kubernetes |
| `capabilities/` | Các dịch vụ tầng 2 |
| `workspace-ui/` | Workspace UI viết bằng React và TypeScript |
| `apps/` | Các gói ứng dụng mẫu |
| `deploy/` | Manifest và overlay Kubernetes |

Để viết ứng dụng của riêng bạn, bắt đầu từ
[thêm một ứng dụng](https://nguyentin05.github.io/opendx-os/guides/adding-an-app/).

## Tài liệu

Tài liệu được xuất bản tại <https://nguyentin05.github.io/opendx-os/>. Bản tiếng
Anh là bản gốc; trang nào chưa được dịch sẽ hiển thị tiếng Anh.

- [Bắt đầu](https://nguyentin05.github.io/opendx-os/get-started/)
- [Kiến trúc](https://nguyentin05.github.io/opendx-os/architecture/)
- [Thêm một ứng dụng](https://nguyentin05.github.io/opendx-os/guides/adding-an-app/)
- [Hợp đồng dữ liệu](https://nguyentin05.github.io/opendx-os/reference/data-contracts/)
- [Vận hành](https://nguyentin05.github.io/opendx-os/operations/)
- [Tiêu chí bảo mật và nghiệm thu](https://nguyentin05.github.io/opendx-os/reference/security/)

## Cộng đồng

- Đặt câu hỏi và thảo luận trên [Discord](https://discord.gg/Mt7zskvcpU).
- Báo lỗi và đề xuất tính năng tại
  [GitHub Issues](https://github.com/nguyentin05/opendx-os/issues).
- Đọc [hướng dẫn đóng góp](CONTRIBUTING.md) trước khi mở pull request. Mọi
  người tham gia đều cần tuân theo [bộ quy tắc ứng xử](CODE_OF_CONDUCT.md).
- Báo cáo lỗ hổng bảo mật một cách riêng tư theo
  [chính sách bảo mật](SECURITY.md).

## Giấy phép

OpenDX-OS được cấp phép theo [Apache License 2.0](LICENSE). Xem
[NOTICE](NOTICE), [COPYRIGHT.txt](COPYRIGHT.txt) và
[THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt) về ghi công và giấy phép
của bên thứ ba.
