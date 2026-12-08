<div align="center">

<img src="assets/logo.png" alt="OpenDX-OS" width="320">

# OpenDX-OS

**Open-Core Digital Transformation Operating System**

Nền tảng mã nguồn mở giúp tổ chức xây dựng, triển khai và vận hành các ứng dụng nghiệp vụ trên một hệ thống thống nhất.

[![License](https://img.shields.io/badge/license-Apache--2.0-2f6fdf?style=flat-square)](LICENSE)
[![CI](https://img.shields.io/github/actions/workflow/status/nguyentin05/opendx-os/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/nguyentin05/opendx-os/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/nguyentin05/opendx-os?style=flat-square)](https://github.com/nguyentin05/opendx-os/releases)
[![Documentation](https://img.shields.io/badge/docs-online-2f6fdf?style=flat-square)](https://nguyentin05.github.io/opendx-os/docs/)

**Tiếng Việt** | [English](README.en.md)

[Documentation](https://nguyentin05.github.io/opendx-os/docs/) · [Quick Start](https://nguyentin05.github.io/opendx-os/docs/get-started/quickstart/) · [GitHub Issues](https://github.com/nguyentin05/opendx-os/issues)

</div>

---

## OpenDX-OS là gì?

OpenDX-OS là nền tảng mã nguồn mở dành cho tổ chức và doanh nghiệp muốn số hóa các quy trình nội bộ như mua sắm, bảo trì thiết bị và quản lý chấm công trên cùng một hệ thống.

Thay vì phát triển một phần mềm riêng cho từng nghiệp vụ, tổ chức mô tả ứng dụng bằng các gói khai báo. OpenDX-OS đảm nhiệm việc triển khai cấu trúc dữ liệu, phân quyền, quy trình và giao diện chạy ứng dụng.

Dự án được phát triển bởi đội **Devora – Trường Đại học Mở TP. Hồ Chí Minh**, tham gia OLP Phần mềm nguồn mở 2026.

## Vì sao OpenDX-OS?

Các ứng dụng nội bộ thường phát triển riêng lẻ, dẫn đến dữ liệu phân tán, quy trình thiếu nhất quán và chi phí tích hợp, bảo trì tăng cao.

OpenDX-OS hướng đến giải quyết những vấn đề này bằng cách:

- **Thống nhất nền tảng:** các ứng dụng nghiệp vụ sử dụng chung hạ tầng định danh, dữ liệu, lưu trữ và workflow.
- **Khai báo thay vì viết lại:** ứng dụng được mô tả bằng manifest và các tài nguyên đi kèm.
- **Tái sử dụng năng lực:** các capability dùng chung có thể phục vụ nhiều ứng dụng.
- **Quản lý vòng đời:** Operator triển khai, nâng cấp và đối soát cấu hình ứng dụng.
- **Kiểm soát truy cập:** quyền được thực thi ở backend, dựa trên danh tính và vai trò.
- **Mở rộng linh hoạt:** hỗ trợ Docker Compose và Kubernetes theo các cách triển khai hiện có.

## Tính năng chính

| Năng lực | Mô tả |
| --- | --- |
| Declarative Applications | Mô tả ứng dụng bằng manifest, workflow và knowledge resources. |
| Dynamic Application Runtime | App Shell dựng giao diện ứng dụng từ cấu hình đã được công bố. |
| Application Lifecycle Management | Operator validate, plan, apply và định kỳ reconcile trạng thái ứng dụng. |
| Identity & Access Control | Đăng nhập tập trung qua Keycloak; quyền truy cập được kiểm soát theo vai trò. |
| Workflow Automation | Tích hợp Kestra để thực thi workflow nghiệp vụ. |
| Data & File Management | PostgreSQL quản lý dữ liệu; SeaweedFS lưu trữ tệp và ClamAV quét mã độc. |
| AI & Knowledge Assistant | `cap-ai` cung cấp tìm kiếm tri thức và AI Assistant có kiểm soát quyền truy cập tài liệu. |

> Phạm vi triển khai của từng capability có thể khác nhau theo môi trường. Xem tài liệu và roadmap để phân biệt chức năng đã triển khai với phần đang được phát triển.

## Kiến trúc hệ thống

OpenDX-OS được tổ chức thành ba tầng, kết hợp với **Control Plane** quản lý vòng đời ứng dụng:

- **Tier 1 – Headless Open-Core Platform:** hạ tầng dùng chung như định danh, dữ liệu, API gateway, workflow và lưu trữ.
- **Tier 2 – Reusable Capabilities:** các năng lực H-P-D-I và App Shell dùng chung cho nhiều ứng dụng.
- **Tier 3 – Declarative Applications:** các ứng dụng nghiệp vụ được đóng gói bằng manifest và tài nguyên liên quan.
- **Control Plane:** Operator tiếp nhận gói ứng dụng, kiểm tra, lập kế hoạch, triển khai và reconcile cấu hình; không nằm trên đường xử lý request thông thường.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/architecture/system-dark.png">
  <img src="assets/architecture/system-light.png" alt="Kiến trúc tổng thể OpenDX-OS" width="100%">
</picture>

## Kiến trúc AI Agent

AI Assistant được triển khai như một năng lực dùng chung ở Tier 2 thông qua `cap-ai`. Các ứng dụng Tier 3 khai báo chính sách tri thức và cung cấp tài liệu; không cần xây dựng một AI backend riêng cho từng ứng dụng.

Luồng xử lý chính:

1. Người dùng gửi câu hỏi từ Workspace UI.
2. Assistant API xác thực request, kiểm tra quyền và quản lý lượt hội thoại.
3. Agent Runtime điều phối model và các tool.
4. Tool Registry lựa chọn tool phù hợp và kiểm tra quyền tại thời điểm thực thi.
5. RAG tìm kiếm trong phạm vi tri thức người dùng được phép truy cập; kết quả được dùng để tạo câu trả lời kèm trích dẫn.
6. Model Gateway quản lý các lời gọi model đến nhà cung cấp được cấu hình.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/architecture/ai-agent-dark.png">
  <img src="assets/architecture/ai-agent-light.png" alt="Kiến trúc AI Agent của OpenDX-OS" width="100%">
</picture>

## Công nghệ

| Khu vực | Công nghệ |
| --- | --- |
| Identity | Keycloak |
| API Gateway | Apache APISIX |
| Data & GraphQL | PostgreSQL, Hasura |
| Workflow | Kestra |
| Object Storage | SeaweedFS |
| File Security | ClamAV |
| AI Runtime | Python, FastAPI, LangGraph |
| Model Gateway | LiteLLM |
| Frontend | React |
| Operator | Go |

## Chạy thử với Docker Compose

### Yêu cầu

- Docker Engine và Docker Compose v2 trở lên.
- Git.
- Python 3.12 trở lên.

### Khởi chạy

```bash
git clone https://github.com/nguyentin05/opendx-os.git
cd opendx-os

# Khởi tạo biến môi trường và mật khẩu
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

Mở [http://localhost:5173](http://localhost:5173) để truy cập Workspace UI. Các tài khoản demo gồm `an.nguyen`, `cuong.le` và `giang.vo`; mật khẩu được script `seed-demo.py` in ra khi tạo dữ liệu.

Để cấu hình AI Assistant, xem [hướng dẫn cài đặt](https://nguyentin05.github.io/opendx-os/docs/get-started/installation/).

## Dành cho Developer

Muốn xây dựng ứng dụng nghiệp vụ trên OpenDX-OS?

1. Tìm hiểu [kiến trúc nền tảng](https://nguyentin05.github.io/opendx-os/docs/concepts/architecture/).
2. Làm theo tutorial [tạo ứng dụng đầu tiên](https://nguyentin05.github.io/opendx-os/docs/tutorials/first-application/).
3. Tham khảo [Manifest Reference](https://nguyentin05.github.io/opendx-os/docs/reference/manifest/).
4. Tìm hiểu [Data Contracts](https://nguyentin05.github.io/opendx-os/docs/reference/data-contracts/).

## Tài liệu

- [Documentation – Tiếng Việt](https://nguyentin05.github.io/opendx-os/docs/)
- [Documentation – English](https://nguyentin05.github.io/opendx-os/docs/en/)
- [Quick Start](https://nguyentin05.github.io/opendx-os/docs/get-started/quickstart/)
- [Cài đặt](https://nguyentin05.github.io/opendx-os/docs/get-started/installation/)
- [Triển khai Docker Compose](https://nguyentin05.github.io/opendx-os/docs/tasks/operate/install-compose/)
- [Triển khai Kubernetes](https://nguyentin05.github.io/opendx-os/docs/tasks/operate/deploy-kubernetes/)
- [Roadmap](ROADMAP.md)

## Cộng đồng và đóng góp

- Trao đổi trên [Discord](https://discord.gg/Mt7zskvcpU).
- Báo lỗi hoặc đề xuất tính năng qua [GitHub Issues](https://github.com/nguyentin05/opendx-os/issues).
- Đọc [CONTRIBUTING.md](CONTRIBUTING.md) trước khi gửi pull request.
- Báo cáo lỗ hổng bảo mật theo [SECURITY.md](SECURITY.md).

## License

OpenDX-OS được phát hành theo [Apache License 2.0](LICENSE). Thông tin ghi công và giấy phép bên thứ ba được lưu trong [NOTICE](NOTICE), [COPYRIGHT.txt](COPYRIGHT.txt) và [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt).
