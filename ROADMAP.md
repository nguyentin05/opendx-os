# Lộ trình

Lộ trình này liệt kê những gì mỗi bản phát hành OpenDX-OS mang lại và những gì
được lên kế hoạch tiếp theo. Thay đổi của từng bản phát hành được ghi trong
[CHANGELOG.md](CHANGELOG.md), còn các việc đang mở được theo dõi trong
[GitHub Issues](https://github.com/nguyentin05/opendx-os/issues). Các hạng mục
và mốc thời gian dự kiến có thể thay đổi.

## v0.1.0: Nền tảng lõi, Operator và năng lực quy trình

Phát hành ngày 2026-11-09.

- [x] Ranh giới ba tầng (`platform/`, `operator/`, `capabilities/`, `workspace-ui/`, `apps/`), các hợp đồng dữ liệu và kịch bản nghiệm thu `S01`–`S08`.
- [x] Metadata mã nguồn mở, header SPDX và kiểm tra ranh giới giữa các tầng.
- [x] Lược đồ lõi PostgreSQL, Hasura, Keycloak, APISIX, SeaweedFS và ClamAV.
- [x] `dxos-operator` với các lệnh `validate`, `plan`, `apply` và `reconcile`.
- [x] `cap-process`: lệnh có kiểm tra phiên bản, biên nhận idempotency và vòng đời cách ly tệp.
- [x] Bộ cài đặt ngoài cây mã nguồn, script sao lưu và khôi phục, và workflow CI đầu tiên.

## v0.2.0: Mô hình tổ chức, controller Kubernetes và tri thức

Phát hành ngày 2026-11-16.

- [x] Mỗi bản cài đặt phục vụ một tổ chức, dữ liệu phân theo ứng dụng và phòng ban ([ADR 0005](docs/adr/0005-department-and-application-data-model.md)).
- [x] Keycloak xác thực, nền tảng phân quyền ([ADR 0007](docs/adr/0007-keycloak-authenticates-platform-authorizes.md)); từ v1.1.0, Keycloak giữ cả tài khoản và phân công vai trò, Hasura tự xác minh token, còn dịch vụ `dxos-identity` quản trị tài khoản và vai trò ([ADR 0017](docs/adr/0017-keycloak-holds-roles.md)).
- [x] Manifest nhiều bảng, payload cho lệnh và triển khai workflow Kestra ([ADR 0006](docs/adr/0006-where-application-business-logic-lives.md), [ADR 0008](docs/adr/0008-an-application-declares-several-tables.md)).
- [x] CRD `DXApplication` và controller có khôi phục sai lệch cấu hình Hasura ([ADR 0004](docs/adr/0004-kubernetes-crd-operator.md)).
- [x] `cap-hr`, và nạp tri thức gốc trong `cap-ai` với truy xuất theo phạm vi ([ADR 0009](docs/adr/0009-native-rag-identity-and-source-boundaries.md)).
- [x] Ứng dụng mua sắm liên phòng ban và tổ chức mẫu.
- [x] Trang tài liệu song ngữ.

## v0.3.0: Workspace UI và quy trình phát hành

Phát hành ngày 2026-11-23.

- [x] Workspace UI: khám phá ứng dụng, danh sách và biểu mẫu sinh từ lược đồ, thao tác trên hồ sơ, tệp đính kèm và Việc của tôi (#104).
- [x] Trợ lý trong Workspace trên tri thức ứng dụng và tri thức cá nhân (#103).
- [x] Lịch sử hồ sơ (#41), work item theo phòng ban, và hộp việc cần xử lý suy ra từ trạng thái hồ sơ (#42).
- [x] Làm mới access token trong bộ nhớ mà không tải lại các màn hình đang mở (#38).
- [x] Giao diện Workspace UI và nhãn ứng dụng mẫu bằng tiếng Việt (#45).
- [x] Tách controller thành binary và image `dxos-controller` riêng (#106).
- [x] Kiểm tra CI bắt buộc, quét bảo mật, build image và workflow phát hành có chứng thực, chỉ chạy khi push tag (#84, #87, #101, #137).
- [x] Danh mục và văn bản giấy phép bên thứ ba, Hasura bản community, và tệp giấy phép trong mọi image (#48).

## v0.4.0: Triển khai Kubernetes, runtime AI và gia cố

Dự kiến ngày 2026-11-30.

- [x] Triển khai Kubernetes cho mọi cụm, đã kiểm chứng trên Amazon EKS, với Keycloak ở chế độ production và các tác vụ vận hành hằng ngày (#173, #196, #197).
- [x] Tuỳ chọn giảm về 0 cho các dịch vụ tầng 2 và ClamAV bằng KEDA (#192).
- [x] Runtime AI viết bằng Python cho `cap-ai`, quản lý nhà cung cấp và mô hình trong Workspace UI, bắt buộc embedding, và thao tác mô hình bền vững (#199, #213, #212, #136).
- [x] Bộ nhớ hội thoại và giới hạn ngữ cảnh cho Trợ lý, cùng engine truy xuất thế hệ thứ hai (#255, #259).
- [x] Tuỳ chọn chạy mô hình cục bộ với Ollama và Infinity, và cấu hình mô hình từ tệp (#215, #258).
- [x] Quản trị người dùng và vai trò, màn hình tổ chức, và đồng bộ tài khoản Keycloak (#191, #194).
- [x] Cập nhật trực tiếp danh sách và hồ sơ qua GraphQL subscription (#200, #164).
- [x] Trace, metric và log theo OpenTelemetry (#204).
- [x] Gia cố sau đợt kiểm thử trước phát hành: sao lưu và khôi phục, giới hạn ở gateway, sinh khoá bí mật, gửi lại sự kiện workflow, và khôi phục sai lệch theo cả hai chiều (#230–#243, #252).
- [x] `dxos-operator version` báo đúng phiên bản build (#138), và làm mới bộ công cụ build tài liệu và giao diện (#139).

## v1.0.0: Bản phát hành ổn định đầu tiên

- [x] Phần bắt đầu nhanh và ảnh chụp màn hình trong README (#47).
- [x] Trang tài liệu được tổ chức lại, kèm bản dịch tiếng Việt (#263).
- [ ] Đợt kiểm thử nghiệm thu trên Compose và Kubernetes, kèm công bố kết quả.

## v1.1.0: Định danh, AI trên Kubernetes và trích dẫn nguồn

Phát hành ngày 2026-12-09.

- [x] Keycloak giữ tài khoản và phân công vai trò, Hasura tự xác minh token, dịch vụ `dxos-identity` quản trị tài khoản ([ADR 0017](docs/adr/0017-keycloak-holds-roles.md)).
- [x] Chạy AI trên Kubernetes, và tệp Compose production dùng các image đã phát hành trên GHCR.
- [x] Một model phục vụ qua nhiều deployment, chia tải theo trọng số và tự chuyển khi một deployment lỗi tạm thời (#303).
- [x] Trích dẫn đánh số trong câu trả lời, mở tệp PDF hoặc Markdown gốc đúng vị trí được trích (#306, #307).

## v1.2.0: Năng lực dữ liệu

- [ ] Dịch vụ `cap-data` trong Compose: nạp dữ liệu OT (`S02`), xuất Parquet (`S07`) và truy vết nguồn gốc BI (`S08`). Các handler vẫn ghi vào các bảng `core` đã ngừng dùng và cần được chuyển sang lược đồ `cap_data` trước (#111).

## Về sau

- [ ] Dịch vụ `cap-work` và bảng Kanban (#27, #44).
- [ ] Quyền sở hữu khái niệm ngữ nghĩa theo [ADR 0002](docs/adr/0002-semantic-schema-governance-and-cross-app-data-sync.md).
- [ ] Ví dụ GitOps với Argo CD (#28).
- [ ] Neo các checkpoint của chuỗi băm kiểm toán ra ngoài cơ sở dữ liệu.
