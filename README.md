<div align="center">

<img src="assets/logo.png" alt="OpenDX-OS" width="400">

**Nền tảng mã nguồn mở cho các ứng dụng nội bộ của tổ chức**

[![License](https://img.shields.io/badge/license-Apache--2.0-2f6fdf?style=flat)](LICENSE)
[![CI](https://github.com/nguyentin05/opendx-os/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/nguyentin05/opendx-os/actions/workflows/ci.yml)
[![Release](https://badgen.net/github/release/nguyentin05/opendx-os?color=2fb998)](https://github.com/nguyentin05/opendx-os/releases)
[![Docs](https://img.shields.io/badge/t%C3%A0i_li%E1%BB%87u-tr%E1%BB%B1c_tuy%E1%BA%BFn-2fb998?style=flat)](https://nguyentin05.github.io/opendx-os/docs/)

**Tiếng Việt** | [English](README.en.md)

</div>

## Tổng quan

OpenDX-OS là nền tảng mã nguồn mở để xây dựng, triển khai và vận hành các ứng dụng nghiệp vụ nội bộ trên một hạ tầng thống nhất. Mỗi quy trình, chẳng hạn mua sắm, bảo trì thiết bị hay chấm công, được mô tả bằng một gói ứng dụng khai báo. Nền tảng đảm nhận phần định danh, phân quyền, dữ liệu, lưu trữ tệp, workflow và giao diện.

Dự án do đội Devora, Trường Đại học Mở TP.HCM, phát triển cho OLP Phần mềm nguồn mở 2026.

## Bài toán của tổ chức

Khi mỗi phòng ban vận hành một phần mềm riêng, tổ chức thường gặp các vấn đề sau:

- Dữ liệu phân tán, khó tổng hợp và đối chiếu giữa các hệ thống.
- Quy trình và cách phân quyền không nhất quán.
- Chi phí tích hợp, bảo trì và cấp phép tăng theo số lượng ứng dụng.

## Giá trị mang lại

- **Một nền tảng cho nhiều ứng dụng:** các ứng dụng dùng chung định danh, dữ liệu, lưu trữ và workflow, giúp giảm chi phí tích hợp.
- **Đưa ứng dụng mới vào vận hành nhanh hơn:** ứng dụng được mô tả bằng manifest và tài nguyên đi kèm, không phải phát triển lại từ đầu.
- **Quản trị truy cập tập trung:** đăng nhập một lần qua Keycloak; quyền truy cập được thực thi ở backend theo vai trò.
- **Vận hành tự động:** Operator kiểm tra, triển khai, nâng cấp ứng dụng và định kỳ khắc phục sai lệch cấu hình.
- **Chủ động về hạ tầng và dữ liệu:** tự triển khai trên Docker Compose hoặc Kubernetes; mã nguồn mở theo Apache License 2.0.
- **AI có kiểm soát:** trợ lý AI chỉ tìm trong tài liệu người dùng được phép đọc và trả lời kèm trích dẫn nguồn. Quản trị viên quyết định có cho gửi tài liệu tới nhà cung cấp model bên ngoài hay không, và mọi lời gọi model đều được ghi nhận.

## Năng lực chính

| Năng lực | Mô tả |
| --- | --- |
| Ứng dụng khai báo | Mô tả ứng dụng bằng manifest, workflow và tài nguyên tri thức. |
| Giao diện động (App Shell) | Dựng giao diện ứng dụng từ cấu hình đã được công bố. |
| Quản lý vòng đời ứng dụng | Operator kiểm tra, lập kế hoạch, áp dụng và định kỳ đối soát trạng thái ứng dụng. |
| Định danh và phân quyền | Đăng nhập tập trung qua Keycloak; kiểm soát truy cập theo vai trò. |
| Tự động hóa quy trình | Thực thi workflow nghiệp vụ trên Kestra. |
| Dữ liệu và tệp | PostgreSQL lưu dữ liệu nghiệp vụ; SeaweedFS lưu tệp, ClamAV quét mã độc trước khi tệp được sử dụng. |
| Tri thức và trợ lý AI | `cap-ai` cung cấp tìm kiếm tri thức và trợ lý AI, có kiểm soát quyền truy cập theo từng tài liệu. |

> Mức độ sẵn sàng của từng năng lực có thể khác nhau theo môi trường triển khai. Xem tài liệu và [Roadmap](ROADMAP.md) để phân biệt chức năng đã hoàn thiện với phần đang phát triển.

## Kiến trúc hệ thống

OpenDX-OS gồm ba tầng và một **Control Plane** quản lý vòng đời ứng dụng:

- **Tầng 1 Nền tảng lõi (Headless Open-Core Platform):** hạ tầng dùng chung cho định danh, dữ liệu, API gateway, workflow và lưu trữ.
- **Tầng 2 Năng lực dùng chung (Reusable Capabilities):** các năng lực H-P-D-I và App Shell phục vụ nhiều ứng dụng.
- **Tầng 3 Ứng dụng khai báo (Declarative Applications):** các ứng dụng nghiệp vụ được đóng gói bằng manifest và tài nguyên liên quan.
- **Control Plane:** Operator tiếp nhận gói ứng dụng, kiểm tra, lập kế hoạch, triển khai và đối soát cấu hình. Thành phần này không nằm trên đường xử lý request của người dùng.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/architecture/system-dark.png">
  <img src="assets/architecture/system-light.png#gh-light-mode-only" alt="Kiến trúc tổng thể OpenDX-OS" width="100%">
  <img src="assets/architecture/system-dark.png#gh-dark-mode-only" alt="Kiến trúc tổng thể OpenDX-OS" width="100%">
</picture>

## Công nghệ

| Hạng mục | Công nghệ |
| --- | --- |
| Định danh | Keycloak |
| API Gateway | Apache APISIX |
| Dữ liệu và GraphQL | PostgreSQL, Hasura |
| Workflow | Kestra |
| Lưu trữ đối tượng | SeaweedFS |
| An toàn tệp | ClamAV |
| AI Runtime | Python, FastAPI, LangGraph |
| Model Gateway | LiteLLM |
| Giao diện | React |
| Operator | Go |

## Bắt đầu nhanh với Docker Compose

### Yêu cầu

- Docker Engine và Docker Compose v2 trở lên.
- Git.
- Python 3.12 trở lên.

### Khởi chạy

```bash
git clone https://github.com/nguyentin05/opendx-os.git
cd opendx-os

# Khởi tạo biến môi trường và mật khẩu ngẫu nhiên
scripts/init-env.sh

# Khởi chạy các dịch vụ
docker compose -f deploy/compose/compose.yaml up -d --build

# Chờ các dịch vụ sẵn sàng
scripts/test-compose.sh

# Tạo dữ liệu demo
scripts/seed-demo.py seed

# Chạy thử một quy trình đề nghị mua sắm
scripts/seed-demo.py flow
```

Truy cập Workspace UI tại [http://localhost:5173](http://localhost:5173). Các tài khoản demo gồm `an.nguyen`, `cuong.le` và `giang.vo`; mật khẩu được script `seed-demo.py` in ra khi tạo dữ liệu.

Để cấu hình trợ lý AI, xem [hướng dẫn cài đặt](https://nguyentin05.github.io/opendx-os/docs/get-started/installation/). Để triển khai cho môi trường vận hành, xem hướng dẫn [Kubernetes](https://nguyentin05.github.io/opendx-os/docs/tasks/operate/deploy-kubernetes/).

## Dành cho nhà phát triển

Để xây dựng ứng dụng nghiệp vụ trên OpenDX-OS:

1. Tìm hiểu [kiến trúc nền tảng](https://nguyentin05.github.io/opendx-os/docs/concepts/architecture/).
2. Làm theo hướng dẫn [tạo ứng dụng đầu tiên](https://nguyentin05.github.io/opendx-os/docs/tutorials/first-application/).
3. Tra cứu [Manifest Reference](https://nguyentin05.github.io/opendx-os/docs/reference/manifest/).
4. Tham khảo [Data Contracts](https://nguyentin05.github.io/opendx-os/docs/reference/data-contracts/).

## Tài liệu

- [Tài liệu tiếng Việt](https://nguyentin05.github.io/opendx-os/docs/)
- [Tài liệu tiếng Anh](https://nguyentin05.github.io/opendx-os/docs/en/)
- [Bắt đầu nhanh](https://nguyentin05.github.io/opendx-os/docs/get-started/quickstart/)
- [Cài đặt](https://nguyentin05.github.io/opendx-os/docs/get-started/installation/)
- [Triển khai với Docker Compose](https://nguyentin05.github.io/opendx-os/docs/tasks/operate/install-compose/)
- [Triển khai với Kubernetes](https://nguyentin05.github.io/opendx-os/docs/tasks/operate/deploy-kubernetes/)
- [Roadmap](ROADMAP.md)

## Cộng đồng và hỗ trợ

- Trao đổi với nhóm phát triển trên [Discord](https://discord.gg/Mt7zskvcpU).
- Báo lỗi hoặc đề xuất tính năng qua [GitHub Issues](https://github.com/nguyentin05/opendx-os/issues).
- Đọc [CONTRIBUTING.md](CONTRIBUTING.md) trước khi gửi pull request.
- Báo cáo lỗ hổng bảo mật theo quy trình trong [SECURITY.md](SECURITY.md).

## Giấy phép

OpenDX-OS được phát hành theo [Apache License 2.0](LICENSE). Thông tin ghi công và giấy phép của thành phần bên thứ ba có trong [NOTICE](NOTICE), [COPYRIGHT.txt](COPYRIGHT.txt) và [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt).
