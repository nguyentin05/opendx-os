---
title: Danh sách kiểm tra sản xuất
description: Những gì cần xác nhận trước khi để một bản cài đặt phục vụ người dùng và dữ liệu thực.
diataxis: how-to
status: active
last_reviewed: 2026-12-01
source_reviewed: 2026-12-01
---

# Danh sách kiểm tra sản xuất

Mục tiêu: xác nhận một bản cài đặt đã sẵn sàng trước khi nó phục vụ con người
thật hoặc dữ liệu thật.

Danh sách này tóm tắt các yêu cầu được các trang được liên kết trình bày đầy
đủ. Nó không thay thế các [kịch bản nghiệm thu](../../reference/security/acceptance.md).

## Mạng và danh tính {#network-and-identity}

- [ ] Stack không trực tiếp được bind vào public interface. Compose mặc định
      bind các published port vào `127.0.0.1`; hãy expose nó qua TLS reverse
      proxy và chỉ giữ các cổng 80 và 443 có thể truy cập
      ([Kiểm tra Kubernetes](deploy-kubernetes.md#check)).
- [ ] Trên Compose, `BIND_ADDRESS` giữ nguyên `127.0.0.1`. Chỉ TLS reverse proxy
      mới truy cập được Workspace UI (`WORKSPACE_UI_PORT`) và Keycloak
      (`KEYCLOAK_PORT`). PostgreSQL (`5432`), Hasura (`8080`), Kestra
      (`8082`), cap-process (`8091`) và gateway (`9080`) không bao giờ truy cập
      được từ mạng.
- [ ] Trên Compose, Keycloak chạy `start-dev` trên embedded H2 file store mà
      Keycloak không hỗ trợ cho production. Chạy triển khai Kubernetes, nơi
      Keycloak chạy `start` trên PostgreSQL database riêng, hoặc ghi nhận rõ
      giới hạn này rồi chấp nhận.
- [ ] `http://` chuyển hướng tới `https://`, và app host gửi
      `Strict-Transport-Security`.
- [ ] Bảng điều khiển quản trị Keycloak không public. Trên Kubernetes, truy cập
      bằng port-forward; gateway trả `404` cho `/admin`, `/realms/master` và mọi
      realm khác ngoài `dxos`.
- [ ] Keycloak lockout đã được bật, và realm `dxos` dùng identity provider cùng
      thiết lập SMTP đúng như dự kiến.
- [ ] `BOOTSTRAP_OPERATOR_EMAIL` trỏ tới một điều hành viên thật, và mật khẩu
      tài khoản đó không phải mật khẩu demo.
- [ ] Tài khoản được tạo trong Keycloak hoặc thư mục liên kết; nền tảng không
      tự tạo tài khoản.

## Bí mật và cấu hình {#secrets-and-configuration}

- [ ] `.env` (Compose) hoặc `~/dxos-k8s.env` (Kubernetes) được tạo bằng
      `scripts/init-env.sh` hoặc một secret source tương đương, nằm ngoài Git và
      được sao lưu. Trên Kubernetes, đây là bản sao duy nhất.
- [ ] Trên Compose, `.env` tồn tại trong thư mục cài đặt. Nếu không có, Compose
      quay về sử dụng Keycloak administrator `admin`/`admin` và các development
      secret `change-me-local-*` trong `compose.yaml`.
- [ ] Database password được đặt trên data volume lần đầu. Thay đổi mật khẩu
      sau đó đồng nghĩa phải đổi mật khẩu của từng role
      ([Thay đổi database password](install-compose.md#change-a-database-password)).
- [ ] `ENABLED_CAPABILITIES` khớp với những gì bản cài đặt sử dụng. Giá trị chỉ
      được áp dụng trong lần initialization đầu tiên.
- [ ] Runtime database login áp dụng nguyên tắc least privilege. Trong Compose,
      chỉ Operator sử dụng `POSTGRES_USER`; không có request-serving service hay
      Hasura sử dụng.
- [ ] AI model master key (`AI_MODEL_MASTER_KEY`) được lưu ngoài database và
      sao lưu riêng. Việc rotate key tuân theo
      [quy trình provider credential](../administer/ai-models.md#credentials-and-model-operation-logs).
- [ ] Không có secret, token, mật khẩu hoặc nội dung bản ghi xuất hiện trong log
      hoặc trace ([quyền riêng tư trong khả năng quan sát](observability.md#privacy)).

## Bảo vệ dữ liệu {#data-protection}

- [ ] Database metadata và object byte được sao lưu cùng nhau; một database dump
      đơn lẻ không thể khôi phục file.
- [ ] Việc restore đã được xác minh trên PostgreSQL 17 dùng một lượt, và
      `restore.sh` trả `0` sau khi kiểm tra mọi bản ghi `core.files`.
- [ ] Keycloak dump được xem là dữ liệu nhạy cảm.
- [ ] Sao lưu được thực hiện trước khi phát hành, nâng cấp hoặc demo, và lưu
      ngoài host hoặc cluster.
- [ ] Audit chain không được neo ngoài PostgreSQL, do đó database superuser có
      thể ghi lại lịch sử. Hãy xem database là một trust boundary.

## AI và tri thức {#ai-and-knowledge}

- [ ] Xử lý qua hosted processing là một quyết định có chủ ý: cả
      `allow_hosted_personal` và `allow_hosted_application` mặc định là `false`,
      và mỗi cờ được bật áp dụng cho mọi app và model revision.
- [ ] Hosted provider chỉ được đăng ký và bind sau khi destination và data class
      của nó đã được xem xét. Local provider không cần hosted switch.
- [ ] Model timeout bao phủ provider chậm nhất đang sử dụng; một timeout được
      ghi nhận là uncertain và không bao giờ được retry, còn một từ chối dứt
      khoát từ provider được retry tối đa hai lần trong giới hạn thời gian của
      cuộc gọi.
- [ ] Trust boundary của parser đã được chấp nhận. Trong lần triển khai này,
      Docling chạy trong worker mà không có sandbox, nên parser bị compromise có
      thể truy cập worker credential.
- [ ] Embedding index của mọi searchable version đã hoàn chỉnh; khi chuyển
      revision, hệ thống re-embed văn bản đã lưu.

## Kubernetes {#kubernetes}

- [ ] OpenDX-OS image được ghim theo digest trong overlay; base `:main` tag có
      thể di chuyển. Các third-party image đã được ghim trong base.
- [ ] `APISIX_TRUSTED_PROXY` chỉ định range mà load balancer kết nối từ đó,
      để gateway rate limit tính theo từng client
      ([gateway client address](deploy-kubernetes.md#gateway-client-address)).
- [ ] `deploy/k8s/apply.sh` tạo lại Secret và setup Job, đồng thời workload đọc
      secret đã thay đổi đã được restart.
- [ ] Core migration của bản phát hành đã được áp dụng cho database đang chạy.
- [ ] `kubectl get dxapplications` hiển thị mọi application ở trạng thái `Ready`.
- [ ] Volume dùng reclaim policy đúng như dự kiến; xóa namespace không âm thầm
      xóa dữ liệu mà bạn cần.

## Xác minh trước bàn giao {#verification-before-hand-off}

- [ ] Revision đã vượt qua các kiểm tra liên quan trong
      [Xác minh](../../contribute/verification.md); `NOT_RUN` không phải là đã
      vượt qua.
- [ ] Các nhóm nghiệm thu S01–S08 đã được chạy hoặc ghi rõ là chưa triển khai.
      S02, S07 và S08 cần dịch vụ cap-data (v1.1.0); S06 không có OCR path để
      kiểm tra.
- [ ] `scripts/test-compose.sh` (Compose) hoặc `scripts/test-identity.sh`
      (Kubernetes) vượt qua khi chạy bên ngoài bản cài đặt.
- [ ] Một real purchase request đã được tạo, gửi và duyệt qua gateway, gồm quét
      attachment.

## Tính sẵn sàng và mở rộng quy mô {#availability-and-scaling}

Hãy lập kế hoạch vận hành dựa trên các giới hạn sau:

- Mỗi thành phần chỉ chạy với một instance duy nhất. Trên Kubernetes, mọi
  workload trong `deploy/k8s/base` có `replicas: 1`, kể cả PostgreSQL (một
  replica StatefulSet). Trên Compose, mỗi service là một container trên một host
  và Keycloak chạy `start-dev` trên embedded H2 file store.
- Không có failover hoặc replication: không có PostgreSQL replica, không có
  Keycloak thứ hai và không có object store thứ hai. Khi mất một node, volume
  hoặc host, bạn phải khôi phục từ backup gần nhất
  ([Sao lưu và khôi phục](backup-restore.md),
  [Sao lưu Kubernetes](deploy-kubernetes.md#back-up)), và mọi dữ liệu được ghi
  sau thời điểm đó sẽ mất.
- Cách scaling tự động duy nhất là thành phần KEDA tùy chọn trên Kubernetes.
  Thành phần này scale cap-hr và ClamAV từ zero lên một replica, và cap-process
  từ zero lên ba. Không thành phần nào khác scale.
- Chưa công bố sizing ngoài các phép đo trong
  [hiệu năng](../../reference/performance.md).
- Trên Compose, mọi Workspace UI user đều tính vào địa chỉ của UI container tại
  gateway, nên tất cả user dùng chung một allowance: tổng cộng 1.200 GraphQL
  request mỗi phút
  ([gateway limits](install-compose.md#gateway-limits-and-timeouts)).

## Các khoảng trống đã biết {#known-gaps}

Hãy nêu rõ các khoảng trống thay vì ngụ ý rằng chúng đã hoàn tất:

- Nền tảng không có high availability
  ([tính sẵn sàng và mở rộng quy mô](#availability-and-scaling)).
- Compose chưa có bản nâng cấp nền tảng in-place nào đã được kiểm thử
  ([Nâng cấp nền tảng](install-compose.md#upgrade-the-platform)).

- OT/BI và dịch vụ cap-data được kế hoạch cho v1.1.0.
- Neo audit checkpoint ngoài PostgreSQL chưa được triển khai.
- Các view Kanban, Calendar và OT/BI chưa được triển khai trong App Shell.
- OCR chỉ hỗ trợ tiếng Anh, và parser chưa được sandbox.
- Nền tảng không cung cấp model serving; bundled example không phải thành phần
  được hỗ trợ.
