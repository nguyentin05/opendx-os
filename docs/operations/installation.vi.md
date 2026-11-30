---
title: Cài đặt
description: Cài đặt OpenDX-OS trên môi trường cục bộ hoặc cụm phát triển.
diataxis: how-to
audience: [operator]
status: active
owner: platform
last_reviewed: 2026-11-29
---

# Hướng dẫn cài đặt OpenDX-OS

Trang này hướng dẫn cài đặt OpenDX-OS bằng Docker Compose, từ gói lưu trữ bản phát hành hoặc mã nguồn đã checkout, cũng như trên một cụm Kubernetes dùng cho phát triển. Hệ thống cục bộ có thể được tạo và hủy tùy ý: PostgreSQL thiết lập các vai trò runtime bị giới hạn quyền trước khi Hasura và các dịch vụ capability khởi chạy, còn Kestra chờ cho đến khi cơ sở dữ liệu riêng của nó được tạo. Ghi lại bằng chứng xác minh theo hướng dẫn [Xác minh](../contribute/verification.vi.md).

Các tệp Compose:

| Tệp | Thành phần được bổ sung |
| --- | --- |
| `compose.yaml` | PostgreSQL, Hasura, `dxos-authz`, Keycloak, SeaweedFS, ClamAV, Kestra, operator, cap-process, cap-hr, APISIX và Workspace UI |
| `compose.rag.yaml` | AI API và worker chạy bằng Python, Alembic chạy một lần, PostgreSQL tích hợp pgvector và PGMQ, cùng với publication dispatcher viết bằng Go. Bắt đầu bằng [các bước cài đặt AI](../guides/knowledge/models.vi.md#cài-đặt-bằng-compose). |
| `compose.integration.yaml` | Chỉ bổ sung các fixture dành cho bộ kiểm thử tích hợp |

## Điều kiện tiên quyết

- Docker Engine và Docker Compose v2
- Go 1.24+ (với `GOTOOLCHAIN=auto` khi build module Go 1.27.4)
- Node.js 22+ và npm (để build `workspace-ui`)
- Python 3.12+ với `PyYAML` (để xác minh hợp đồng và khởi tạo dữ liệu demo)
- `postgresql-client` phiên bản 17 (`psql`, `pg_dump`) để thao tác với cơ sở dữ liệu; [sao lưu và khôi phục](backup-restore.vi.md#phiên-bản-client) sẽ dừng nếu phiên bản client cũ hơn

## Cài đặt từ gói lưu trữ bên ngoài cây mã nguồn

1. Tạo gói lưu trữ bản phát hành:

   ```bash
   ./scripts/package_release.sh 0.3.0
   (cd dist && sha256sum -c dxos-open-core-0.3.0.tar.gz.sha256)
   ```

2. Giải nén gói lưu trữ bên ngoài Git repository và chạy trình cài đặt:

   ```bash
   tar -xzf dist/dxos-open-core-0.3.0.tar.gz -C /tmp
   /tmp/dxos-open-core-0.3.0/scripts/install.sh /opt/opendx-os
   ```

3. Cấu hình các biến môi trường và khởi chạy dịch vụ:

   ```bash
   cd /opt/opendx-os
   scripts/init-env.sh      # .env với các secret ngẫu nhiên
   docker compose up -d
   scripts/test-compose.sh
   ```

   Trong lần khởi chạy đầu tiên, PostgreSQL tải các capability được liệt kê trong `ENABLED_CAPABILITIES` (mặc định là `cap-process,cap-hr,cap-work,cap-data,cap-ai`, các capability mà những ứng dụng mẫu cần), thiết lập mật khẩu cho các vai trò runtime (`HASURA_DATABASE_PASSWORD`, `AUTHZ_DATABASE_PASSWORD`, `PROCESS_DATABASE_PASSWORD`, `HR_DATABASE_PASSWORD` và các biến `AI_*` dành cho cap-ai), đồng thời tạo cơ sở dữ liệu riêng `dxos_kestra` của Kestra (`KESTRA_DATABASE_PASSWORD`), tất cả được thực hiện trong `platform/postgres/init/08_runtime_passwords.sh`. Quá trình này chỉ diễn ra một lần cho mỗi data volume: sau khi thay đổi các giá trị này, hãy tạo lại volume bằng lệnh `docker compose down -v`.

   `scripts/test-compose.sh` chờ tất cả dịch vụ sẵn sàng, đăng nhập từ một container khác bằng từng vai trò runtime và kiểm tra từng HTTP entry point. Script yêu cầu mọi package trong `apps/` đều ở trạng thái `Ready`, ngoại trừ package khai báo một capability mà `ENABLED_CAPABILITIES` không bật; operator sẽ từ chối cài đặt package đó.

   `scripts/init-env.sh` cũng tạo cặp khóa S3 cho SeaweedFS (`S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`). SeaweedFS tạo identity từ cặp khóa này khi khởi động (`platform/seaweedfs/start.sh` điền dữ liệu vào template `platform/seaweedfs/s3.json`), và cap-process sử dụng cặp khóa đó để ký. Nếu không có `.env`, Compose sẽ sử dụng các giá trị phát triển dự phòng `change-me-local-*` trong `compose.yaml`; các giá trị này chỉ phù hợp với máy cục bộ. Để thay đổi cặp khóa, hãy cập nhật `.env` rồi chạy `docker compose up -d seaweedfs cap-process`; các object đã lưu vẫn được giữ nguyên.

   Đối với AI, hãy bắt đầu bằng lệnh `make ai-up` trên một Compose project mới có tên riêng. Lệnh này tạo thông tin xác thực dịch vụ trong `.env` (đặt `AI_ENV_FILE` thành một đường dẫn khác nếu muốn lưu chúng trong tệp riêng), khởi tạo PostgreSQL và bật Personal Library sau khi ứng dụng tương ứng đạt trạng thái `Ready`. Cấu hình LLM trong Workspace AI Management để bật tính năng tạo câu trả lời.

   [Cài đặt và thiết lập AI](../guides/knowledge/models.vi.md).

   Các model không nằm trong stack này: tổ chức phải tự cung cấp model. Để thử nghiệm cục bộ, `deploy/examples/model-serving/` là ví dụ chạy Ollama cho LLM, EMBEDDING và VLM, cùng Infinity Python/v2 cho RERANKER. Xem [Ví dụ: chạy model cục bộ](../guides/knowledge/models.vi.md#ví-dụ-chạy-mô-hình-cục-bộ).

   Đăng nhập sử dụng Keycloak (realm `dxos`, client `dxos-portal`, browser flow với PKCE). Tạo tài khoản trong trang quản trị Keycloak (`http://localhost:8085/admin`, `KEYCLOAK_ADMIN`/`KEYCLOAK_ADMIN_PASSWORD`) hoặc trong directory mà Keycloak liên kết xác thực. Người dùng sẽ xuất hiện trong `core.users` khi thực hiện request đầu tiên; nếu đã thiết lập `KEYCLOAK_DIRECTORY_SECRET` (`scripts/init-env.sh` sẽ thiết lập biến này), người dùng sẽ xuất hiện ngay khi operator liệt kê các tài khoản. Nhờ đó, có thể cấp vai trò và chỉ định phòng ban cho người dùng trước lần đăng nhập đầu tiên. Tài khoản bị vô hiệu hóa hoặc xóa trong Keycloak sẽ bị từ chối trong vòng vài phút (`ACCOUNT_SYNC_INTERVAL`, mặc định `5m`).

   Cơ sở dữ liệu hiện có cần migration Core 0008 để hỗ trợ chức năng này:

   `scripts/migrate-core.sh --database-url-env <VAR> --through 0008`

   Trong đó, `<VAR>` là tên biến chứa URL kết nối của quản trị viên.

   Service chạy một lần `keycloak-directory` thiết lập client Keycloak `dxos-directory` cho mục đích này; client chỉ được phép đọc người dùng trong realm `dxos`. Đặt `BOOTSTRAP_OPERATOR_EMAIL` thành email của tài khoản sẽ quản trị bản cài đặt, đồng thời đánh dấu email đó đã được xác minh trong Keycloak: lần đăng nhập đầu tiên của tài khoản sẽ cấp vai trò operator của nền tảng (`role_operator`), chỉ thực hiện một lần khi chưa có ai giữ vai trò này.

   Người dùng không thể tự thay đổi email hoặc tên của mình, và realm sẽ khóa tài khoản trong một khoảng thời gian sau năm lần nhập sai mật khẩu. Keycloak chỉ import `realm-export.json` vào volume `keycloak-data` mới, vì vậy bản cài đặt hiện có phải áp dụng các thiết lập realm này trong trang quản trị.

   Sau đó, operator cấp và thu hồi vai trò thông qua `/api/auth/users/{id}/roles/{role}` ([tích hợp giao diện người dùng](../guides/integrating-the-ui.vi.md#8-quản-trị)), còn người dùng có `role_hr_admin` sẽ quản lý phòng ban và nhân sự thông qua `/api/cap/hr`. Các thay đổi vai trò có hiệu lực trong khoảng thời gian `ROLE_CACHE_TTL` (mặc định `5s`), không cần cấp token mới ([ADR 0007](../adr/0007-keycloak-authenticates-platform-authorizes.vi.md)).

   Workspace UI gửi một `Content-Security-Policy`, chỉ cho phép trình duyệt gọi đến origin của chính nó và origin Keycloak được chỉ định trong `DXOS_OIDC_ORIGIN` (mặc định `http://localhost:8085`). Giao diện đăng nhập bằng realm được khai báo trong `OIDC_ISSUER_URL`, giá trị này được đọc từ `/config.js` khi khởi động.

   Để cung cấp nền tảng trên các địa chỉ khác, hãy thiết lập những biến này trong môi trường của `docker compose` (hoặc dưới dạng biến môi trường của container khi chạy image ở nơi khác), ví dụ:

   ```bash
   KEYCLOAK_HOSTNAME=https://id.example.org
   OIDC_ISSUER_URL=https://id.example.org/realms/dxos
   DXOS_OIDC_ORIGIN=https://id.example.org
   DXOS_APP_URL=https://app.example.org
   ```

   `DXOS_APP_URL` là địa chỉ Workspace UI mà cấu hình import realm chấp nhận làm địa chỉ chuyển hướng sau khi đăng nhập; giống các thiết lập realm khác, biến này chỉ áp dụng cho volume `keycloak-data` mới. Trình duyệt chỉ đăng nhập trên HTTPS hoặc `localhost`. Đây cũng là origin duy nhất của trình duyệt mà gateway phản hồi các request cross-origin (CORS; mặc định là `http://localhost:<WORKSPACE_UI_PORT>`), và Hasura không tự gửi các header CORS. Xem [các giới hạn của gateway](#giới-hạn-và-thời-gian-chờ-của-gateway).

   Để tạo dữ liệu cho một tổ chức demo, chạy `scripts/seed-demo.py seed`. Lệnh này tạo ba phòng ban và sáu tài khoản Keycloak (mật khẩu `DEMO_PASSWORD`, mặc định `Demo@2026`) với các vai trò mua sắm, bảo trì và chấm công (cùng vai trò personal library khi `cap-ai` được bật), đồng thời có thể chạy lại an toàn.

   Tiếp theo, `scripts/seed-demo.py scopes` tạo các yêu cầu mua hàng mẫu (mỗi yêu cầu có một báo giá được tải lên cap-process và quét bằng ClamAV), rồi hiển thị dữ liệu mà từng người có thể xem thông qua gateway.

   `scripts/seed-demo.py flow` đưa một yêu cầu đi qua các bước gửi yêu cầu, phê duyệt của phòng ban và phê duyệt ngân sách bằng các command của cap-process, bao gồm cả những trường hợp bị từ chối trong quá trình xử lý.

   `scripts/seed-demo.py admin` cho phép operator cấp và thu hồi một vai trò, đồng thời hiển thị những thao tác người dùng được phép thực hiện trước và sau khi thay đổi.

   `scripts/seed-demo.py org` cho phép quản trị viên nhân sự thêm một phòng ban và chuyển một người vào phòng ban đó.

   `scripts/seed-demo.py lines` tạo một yêu cầu có nhà cung cấp lấy từ danh sách nhà cung cấp của ứng dụng và các dòng chi tiết mặt hàng, đồng thời hiển thị những người có quyền đọc và chỉnh sửa các dữ liệu này trước và sau khi yêu cầu được gửi đi.

   Chỉ sử dụng các script này trên stack cục bộ.

4. Service `operator` cài đặt chính xác các application package trong `OPERATOR_APPS_DIR` (mặc định `./apps`, được mount ở chế độ chỉ đọc), và kiểm tra theo mỗi chu kỳ `OPERATOR_RECONCILE_INTERVAL` (mặc định `30s`). Service chạy lệnh `dxos-operator reconcile --dir /apps --interval 30s`, sử dụng cùng planner và mã apply với Kubernetes controller.

   Không cần tạo lại container:

   - Sao chép một thư mục package vào để cài đặt; chỉnh sửa package để nâng cấp.
   - Xóa package để gỡ cài đặt: bản ghi `core.apps` chuyển sang trạng thái `Removed`, các quyền Hasura và workflow của package bị gỡ bỏ, dữ liệu tri thức được đóng gói cùng package sẽ ngừng được sử dụng, còn các bảng miền nghiệp vụ, dữ liệu và vai trò vẫn được giữ lại.
   - Metadata Hasura được chỉnh sửa thủ công sẽ được khôi phục ở chu kỳ tiếp theo.

   Operator cũng triển khai workflow của từng ứng dụng lên Kestra và duy trì chúng tại đó: nếu một flow bị xóa hoặc chỉnh sửa trong Kestra, flow sẽ được khôi phục ở chu kỳ tiếp theo; cap-process bắt đầu gửi các sự kiện của ứng dụng đến flow ngay khi flow được triển khai. Không cần tải lên thủ công ([triển khai workflow](../reference/api/events.vi.md#triển-khai-workflow)).

   Mỗi package mới hoặc được thay đổi sẽ được cài đặt riêng, do đó một package bị từ chối (ví dụ: package yêu cầu một capability chưa được bật) sẽ không ngăn cản các package khác. Package đó sẽ được thử cài đặt lại khi nội dung package thay đổi hoặc sau mười phút.

   Khi bất kỳ package nào không hợp lệ (ví dụ: đang được sao chép dở), sẽ không có package nào bị gỡ cài đặt. Theo dõi quá trình này bằng lệnh `docker compose logs -f operator`.

   Nếu không sử dụng Compose, hãy build các binary (`make -C operator build` tạo `operator/bin/dxos-operator` và `operator/bin/dxos-controller`). Quá trình build gắn phiên bản operator lấy từ `git describe --tags --always --dirty` (nếu không lấy được thì dùng `dev`), do đó `operator/bin/dxos-operator version` sẽ hiển thị revision đã build.

   Sau đó, xác thực và áp dụng các manifest ứng dụng bằng các giá trị `.env` riêng:

   ```bash
   operator/bin/dxos-operator validate apps/procurement/manifest.yaml
   HASURA_URL=http://localhost:8080 HASURA_ADMIN_SECRET=<HASURA_ADMIN_SECRET> \
   DATABASE_URL='postgres://<POSTGRES_USER>:<POSTGRES_PASSWORD>@localhost:5432/<POSTGRES_DB>?sslmode=disable' \
   operator/bin/dxos-operator apply apps/procurement/manifest.yaml
   ```

## Giới hạn và thời gian chờ của gateway

APISIX (`platform/apisix`, sử dụng cùng các tệp cấu hình trên Kubernetes) áp dụng các giới hạn sau cho mọi bản cài đặt. Giới hạn tốc độ đếm số request theo địa chỉ client và từng route trong một cửa sổ cố định 60 giây, đồng thời trả về `429` khi vượt quá giới hạn:

| Route | Số request mỗi phút trên mỗi địa chỉ client |
| --- | --- |
| `/v1/graphql` | 1,200 |
| `/api/cap/process/*`, `/api/cap/hr/*`, `/api/cap/ai/*` | 600 cho mỗi route |
| `/api/auth/*` | 300 |
| `/realms/dxos/*` (discovery, tokens, keys) | 120 |

Bản demo, Workspace UI và các script kiểm thử đều hoạt động thấp hơn đáng kể so với những giới hạn này.

Địa chỉ client là địa chỉ kết nối hoặc, khi đó là địa chỉ private hay loopback (ví dụ: UI proxy hoặc load balancer), là địa chỉ cuối cùng trong `X-Forwarded-For` không thuộc nhóm địa chỉ đó. Vì vậy, mọi trình duyệt trên cùng một máy trạm và các script chạy trên máy đó sẽ dùng chung một hạn mức. Client trong mạng private có thể tự khai báo địa chỉ của mình, do đó các giới hạn này nhằm bảo vệ hệ thống trước những client gửi request quá mức, chứ không phải để thực thi quota.

Một request GraphQL có thể chiếm tối đa 256 KiB và chứa 100 selection set (mỗi `{ ... }` nằm ngoài chuỗi và đối số được tính một lần); request có body dạng JSON array (batch) sẽ bị từ chối. Cả hai trường hợp đều trả về `400`.

Hasura CE 2.45 không có giới hạn depth hoặc node riêng: Hasura chấp nhận `set_api_limits` nhưng không áp dụng thiết lập này. Các GraphQL subscription qua WebSocket không được tính vào giới hạn. Số lượng bản ghi trả về được giới hạn bởi đối số `limit` do client gửi, không phải bởi giới hạn tối đa theo từng vai trò.

Gateway ngừng chờ một dịch vụ nếu không thể kết nối trong vòng 2 giây, do đó dịch vụ đã dừng sẽ nhanh chóng trả về `502`, `503` hoặc `504`; gateway không thử gửi lại request.

Thời gian phản hồi có thể lên đến 20 giây đối với `/v1/graphql`, 10 giây đối với `/api/auth/*`, 60 giây đối với `/api/cap/hr/*`, 120 giây đối với `/api/cap/process/*` (tải tệp lên và command) và 480 giây đối với `/api/cap/ai/*` (Assistant).

Chỉ realm `dxos` được chuyển tiếp: các realm khác, bao gồm cả `master`, và trang quản trị đều trả về `404` khi truy cập qua gateway.

Các phản hồi trên `/api/*` và `/v1/graphql` có các header `X-Content-Type-Options: nosniff` và `Cache-Control: no-store`.

Job khởi động Keycloak cũng bật cơ chế khóa tài khoản sau năm lần nhập sai mật khẩu cho realm `master`, áp dụng cho cả bản cài đặt mới và hiện có.

## Xây dựng lại bản cài đặt model hiện có

Lệnh triển khai Alembic kiểm tra migration ledger và schema AI cũ trước khi tạo bất kỳ đối tượng AI nào. Nếu phát hiện cơ sở dữ liệu AI được tạo bởi phiên bản Go, lệnh sẽ từ chối với thông báo lỗi rõ ràng.

Giữ nguyên bản cài đặt gốc và bản sao lưu phục hồi trong suốt quá trình chuyển đổi.

1. Xác định cơ sở dữ liệu, Compose project, bucket lưu trữ object riêng tư và các identity của bản triển khai. Phối hợp với chủ sở hữu bản cài đặt trước khi thực hiện bất kỳ thao tác xây dựng lại nào.

2. Tạo một target mới có tên riêng. Giữ nguyên schema Core và migration ledger, quyền hạn của ứng dụng, metadata tệp riêng tư và các byte dữ liệu gốc của object bằng quy trình khôi phục đã được xem xét và phê duyệt của bản cài đặt.

3. Chạy quá trình triển khai AI trên target mới. Nếu xây dựng lại tại chỗ, hãy chuẩn bị một quy trình riêng đã được DBA xem xét để chỉ loại bỏ schema `cap_ai` cũ và các mục `cap-ai` tương ứng trong ledger sau khi đã tạo bản sao lưu được xác minh.

   Không có lệnh khởi động hoặc cài đặt nào tự động xóa các thành phần này.

4. Công bố lại các application package và đăng ký lại các tệp gốc riêng tư theo chủ sở hữu hiện tại. Cấp lại quyền truy cập tài liệu và, nếu prompt hosted có thể được gửi đi, chủ động bật các tùy chọn hosted knowledge cần thiết cho những model hosted đã liên kết.

   Các UUID AI, trích dẫn và cuộc hội thoại cũ sẽ không còn được phân giải. Các tệp gốc được Core bảo vệ vẫn nằm trong vùng lưu trữ hiện tại.

5. Kiểm tra tình trạng hoạt động, quá trình nhập dữ liệu, quyền truy cập theo vai trò hiện tại và chính sách cho phép sử dụng model trước khi chuyển lưu lượng người dùng sang target mới.

[Hướng dẫn triển khai AI](../guides/knowledge/models.vi.md) liệt kê các thông tin đầu vào cần thiết để khởi tạo.

[ADR 0011](../adr/0011-python-intelligence-runtime.vi.md) ghi lại trách nhiệm trong quá trình chuyển đổi và giới hạn triển khai parser.

## Kubernetes Operator (cụm phát triển)

Binary `dxos-controller` (`operator/cmd/dxos-controller`) chạy operator dưới dạng Kubernetes controller cho tài nguyên `DXApplication` có phạm vi toàn cụm ([ADR 0004](../adr/0004-kubernetes-crd-operator.vi.md)). CLI `dxos-operator` ở trên vẫn hoạt động mà không cần cụm Kubernetes.

1. Tạo một cụm kind dùng tạm thời với PostgreSQL, Hasura và operator:

   ```bash
   GOBIN=$PWD/operator/bin go install sigs.k8s.io/kind@v0.33.0
   make -C operator kustomize
   scripts/k8s/dev-cluster.sh up
   ```

   Thông tin xác thực được tạo thành các Secret (`dxos-platform-credentials`, `dxos-operator-config`); dữ liệu được lưu trong `emptyDir` và sẽ mất khi pod bị xóa.

2. Công bố một application package dưới dạng resource và chờ cho đến khi resource sẵn sàng:

   ```bash
   go -C operator run ./cmd/dxos-operator export-crd ../apps/procurement \
     | kubectl --context kind-dxos-dev apply -f -
   kubectl --context kind-dxos-dev wait dxapplication/procurement --for=condition=Ready
   kubectl --context kind-dxos-dev get dxapplications
   ```

   Các capability mà package khai báo (đối với procurement: cap-process, cap-hr, cap-work) phải được bật. Lệnh `scripts/k8s/dev-cluster.sh demo` áp dụng package và minh họa khả năng tự khắc phục sai lệch cấu hình.

3. Các điều kiện trạng thái bao gồm: `Valid`, `SchemaInSync`, `PermissionsInSync`, `Published`, `Ready`, cùng với `status.activeVersion`.

   Một thay đổi schema bị chặn sẽ giữ cho phiên bản trước đó tiếp tục phục vụ. Khi xóa resource, hệ thống thu hồi các quyền được cấp và chuyển bản ghi `core.apps` sang trạng thái `Removed`; các bảng miền nghiệp vụ, dữ liệu và vai trò vẫn được giữ lại.

   Resource có thể thiết lập `spec.interval` và `spec.suspend`; annotation `dxos.io/reconcileAt` yêu cầu thực hiện đồng bộ và điều chỉnh trạng thái ngay lập tức ([mặt phẳng điều khiển](../architecture/control-plane.vi.md#mặt-phẳng-điều-khiển)).

4. Xóa cụm bằng lệnh `scripts/k8s/dev-cluster.sh down`.

Đối với một cụm khác, hãy tạo Secret `dxos-operator-config` (các key `DATABASE_URL`, `HASURA_URL`, `HASURA_ADMIN_SECRET`) trong namespace `dxos-operator-system`, sau đó chạy:

`make -C operator docker-build deploy IMG=<registry>/dxos-controller:<tag>`

(`docker-build` build image `dxos-controller` từ `Dockerfile.controller`).

Operator cần một kết nối cơ sở dữ liệu có quyền của operator; tuyệt đối không sử dụng lại thông tin xác thực của các dịch vụ runtime.