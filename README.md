<div align="center">

<img src="assets/logo.png" alt="OpenDX-OS" width="400">

**Nền tảng mã nguồn mở cho các ứng dụng nội bộ của tổ chức**

[![License](https://img.shields.io/badge/license-Apache--2.0-2fb998?style=flat-square)](LICENSE)
[![CI](https://img.shields.io/github/actions/workflow/status/nguyentin05/opendx-os/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/nguyentin05/opendx-os/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/nguyentin05/opendx-os?style=flat-square&color=2fb998)](https://github.com/nguyentin05/opendx-os/releases)
[![Docs](https://img.shields.io/badge/t%C3%A0i_li%E1%BB%87u-tr%E1%BB%B1c_tuy%E1%BA%BFn-2fb998?style=flat-square)](https://nguyentin05.github.io/opendx-os/docs/)

**Tiếng Việt** | [English](README.en.md)

</div>

## OpenDX-OS là gì?

OpenDX-OS là nền tảng mã nguồn mở giúp tổ chức và doanh nghiệp số hóa các quy trình nội bộ như mua sắm, bảo trì thiết bị hay chấm công lên cùng một hệ thống. Thay vì mua hoặc viết một phần mềm riêng cho từng việc, tổ chức mô tả mỗi quy trình bằng một gói khai báo, và nền tảng lo phần còn lại.

Dự án do đội Devora, Trường Đại học Mở TP.HCM, phát triển cho OLP Phần mềm
nguồn mở 2026.

## Tính năng cốt lõi

- **Ứng dụng sinh từ bản khai báo.** Lược đồ dữ liệu, phân quyền, luồng phê
  duyệt và giao diện được sinh tự động từ một bản khai báo duy nhất. Ứng dụng
  được cài đặt, nâng cấp hoặc gỡ bỏ trong khi hệ thống vẫn vận hành.
- **Đối soát cấu hình liên tục.** Operator định kỳ đối chiếu hệ thống với bản
  khai báo, khôi phục các thay đổi thực hiện ngoài quy trình và từ chối những
  thay đổi có nguy cơ làm mất dữ liệu.
- **Quy tắc nghiệp vụ được khai báo.** Thẩm quyền phê duyệt, thứ tự các bước và
  nguyên tắc tách biệt trách nhiệm (người lập không tự phê duyệt) được định
  nghĩa trong bản khai báo và được thực thi ở từng yêu cầu.
- **Kiểm soát đồng thời và truy vết.** Mỗi lần chuyển trạng thái được kiểm tra
  theo phiên bản hồ sơ để tránh ghi đè, đồng thời lưu vết người thực hiện, thời
  điểm và vai trò.
- **Phân quyền tập trung.** Người dùng xác thực một lần qua Keycloak. Quyền
  truy cập được xác định theo vai trò và phòng ban, và việc thu hồi vai trò có
  hiệu lực trong vài giây.
- **Không gian làm việc thống nhất.** Các ứng dụng dùng chung giao diện, danh
  sách công việc cá nhân, tệp đính kèm được quét mã độc và dữ liệu cập nhật theo
  thời gian thực.
- **Trợ lý AI tuân thủ phân quyền.** Trợ lý trả lời dựa trên tài liệu nội bộ,
  chỉ trong phạm vi tài liệu người hỏi được phép truy cập. Đây là thành phần tùy
  chọn, hiện được hỗ trợ trên Docker Compose.
- **Triển khai linh hoạt.** Docker Compose cho môi trường một máy chủ,
  Kubernetes cho môi trường cụm, với cùng các gói ứng dụng.

| Danh sách theo vai trò | Hồ sơ và lịch sử |
| :---: | :---: |
| <img src="docs/assets/landing/list.webp" alt="Danh sách đề nghị mua sắm" width="420"> | <img src="docs/assets/landing/detail.webp" alt="Hồ sơ đề nghị và lịch sử" width="420"> |
| **Việc của tôi** | **Người dùng và vai trò** |
| <img src="docs/assets/landing/work.webp" alt="Việc của tôi" width="420"> | <img src="docs/assets/landing/people.webp" alt="Người dùng và vai trò" width="420"> |

## Tương thích Kubernetes

OpenDX-OS mở rộng Kubernetes API bằng custom resource `DXApplication` và quản lý
ứng dụng theo mô hình operator. Mỗi ứng dụng nghiệp vụ là một resource;
`dxos-controller` chạy trong cụm, liên tục đối soát trạng thái thực tế với trạng
thái đã khai báo và chỉ áp dụng phần chênh lệch lên cơ sở dữ liệu, phân quyền và
luồng công việc.

- **Vòng đời chuẩn Kubernetes.** Cài đặt, nâng cấp và gỡ bỏ bằng `kubectl`. Tiến trình được báo cáo qua status của resource và event của Kubernetes.
- **An toàn khi thay đổi.** Cấu hình mới chỉ được công bố khi đã áp dụng hoàn
  tất, và một lần nâng cấp thất bại giữ nguyên phiên bản đang chạy. Khi gỡ bỏ,
  finalizer thu hồi quyền và luồng công việc, còn dữ liệu được giữ lại.
- **Quản lý như hạ tầng.** Bản khai báo được lưu trong Git, xét duyệt qua pull
  request, và quyền áp dụng được giới hạn bằng RBAC.
- **Tách khỏi đường xử lý yêu cầu.** Controller không tham gia phục vụ người
  dùng, nên ứng dụng tiếp tục hoạt động khi controller tạm dừng.

Với Docker Compose, cùng cơ chế đối soát chạy định kỳ trên thư mục apps/.

## Kiến trúc

| Tầng | Vai trò | Thành phần |
| :--- | :--- | :--- |
| 3. Ứng dụng | Quy trình nghiệp vụ, mỗi quy trình một gói khai báo | Mua sắm, bảo trì thiết bị, chấm công |
| 2. Năng lực | Dịch vụ dùng chung cho mọi ứng dụng | cap-hr, cap-process, cap-ai |
| 1. Nền tảng | Định danh, phân quyền, dữ liệu, luồng và gateway | PostgreSQL, Keycloak, dxos-identity, Hasura, APISIX, Kestra, SeaweedFS, ClamAV |

## Bắt đầu nhanh

### Yêu cầu

- Docker Compose v2 trở lên.
- Git.
- Python 3.12 trở lên.

### Chạy bằng Docker Compose

```bash
git clone https://github.com/nguyentin05/opendx-os.git
cd opendx-os
scripts/init-env.sh          # sinh deploy/compose/.env với mật khẩu ngẫu nhiên
docker compose -f deploy/compose/compose.yaml up -d --build
scripts/test-compose.sh      # chờ các dịch vụ sẵn sàng
scripts/seed-demo.py seed    # tài khoản và phòng ban mẫu
scripts/seed-demo.py flow    # chạy thử một đề nghị mua sắm
```

Mở <http://localhost:5173> và đăng nhập bằng `an.nguyen` (người đề nghị),
`cuong.le` (trưởng phòng) hoặc `giang.vo` (tài chính). Mật khẩu do
`seed-demo.py` in ra. Để bật Trợ lý AI, xem
[Cài đặt](https://nguyentin05.github.io/opendx-os/docs/get-started/installation/).

## Tài liệu

Tài liệu song ngữ: [tiếng Việt](https://nguyentin05.github.io/opendx-os/docs/) và
[tiếng Anh](https://nguyentin05.github.io/opendx-os/docs/en/).

- [Bắt đầu nhanh](https://nguyentin05.github.io/opendx-os/docs/get-started/quickstart/)
- [Viết ứng dụng đầu tiên](https://nguyentin05.github.io/opendx-os/docs/tutorials/first-application/)
- [Cài bằng Docker Compose](https://nguyentin05.github.io/opendx-os/docs/tasks/operate/install-compose/)
- [Triển khai lên Kubernetes](https://nguyentin05.github.io/opendx-os/docs/tasks/operate/deploy-kubernetes/)
- [Hiệu năng](https://nguyentin05.github.io/opendx-os/docs/reference/performance/)

## Cộng đồng và giấy phép

Hỏi đáp trên [Discord](https://discord.gg/Mt7zskvcpU), báo lỗi và đề xuất tại
[GitHub Issues](https://github.com/nguyentin05/opendx-os/issues). Trước khi gửi
pull request, hãy đọc [hướng dẫn đóng góp](CONTRIBUTING.md) và
[bộ quy tắc ứng xử](CODE_OF_CONDUCT.md). Lỗ hổng bảo mật xin báo riêng theo
[chính sách bảo mật](SECURITY.md). Hướng phát triển tiếp theo nằm trong
[lộ trình](ROADMAP.md).

OpenDX-OS được phát hành theo [Apache License 2.0](LICENSE). Ghi công và giấy
phép bên thứ ba nằm trong [NOTICE](NOTICE), [COPYRIGHT.txt](COPYRIGHT.txt) và
[THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt).
