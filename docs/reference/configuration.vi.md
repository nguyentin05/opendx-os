---
title: Cấu hình
description: Các biến môi trường và thiết lập cấu hình một bản cài đặt.
diataxis: reference
status: active
last_reviewed: 2026-12-07
source_reviewed: 2026-12-07
---

# Cấu hình

Một bản cài đặt được cấu hình bằng các biến môi trường. Với Compose, các
giá trị này lấy từ `.env` tại thư mục gốc của kho (bắt đầu từ `.env.example`,
hoặc tạo bằng `scripts/init-env.sh`); `compose.yaml` và overlay AI
`compose.rag.yaml` truyền chúng tới các dịch vụ. Với Kubernetes, các giá trị
tương tự lấy từ ConfigMap `dxos-public` và các Secret mà `deploy/k8s/apply.sh`
tạo ra. Thiết lập mô hình cho `scripts/seed-models.py` nằm trong tệp riêng
`.env.models`, mà không dịch vụ nào đọc tệp này.

Cách đọc các bảng:

- **Default** là giá trị được áp dụng khi biến không được đặt: giá trị dự phòng
  trong `compose.yaml` hoặc `compose.rag.yaml`, hoặc mặc định của chính dịch
  vụ. “Placeholder” nghĩa là giá trị phát triển trong `.env.example` phải được
  thay trước khi toàn bộ ngăn xếp có thể truy cập qua mạng.
- **Read by** nêu tên dịch vụ hoặc script. “Init” nghĩa là các script khởi tạo
  PostgreSQL, chạy một lần khi ổ đĩa dữ liệu còn trống.
- **Secret** đánh dấu các giá trị cần giữ ngoài Git, nhật ký và phiếu công việc.

Sau khi thay đổi một biến, hãy tạo lại các dịch vụ đọc biến đó
(`docker compose up -d <service>`). Các giá trị chỉ được đọc tại lúc khởi tạo
cơ sở dữ liệu (mật khẩu của các tài khoản đăng nhập runtime,
`ENABLED_CAPABILITIES`) cần một ổ đĩa mới hoặc thay đổi trực tiếp trong
PostgreSQL.

## Ngăn xếp và cổng {#stack-and-ports}

| Variable | Default | Read by | Secret |
| --- | --- | --- | --- |
| `BIND_ADDRESS` | `127.0.0.1` | Compose: địa chỉ mà mọi cổng được công bố đều lắng nghe. Giữ mặc định cho đến khi mọi secret được thay thế | No |
| `COMPOSE_PROJECT_NAME` | `opendx-os` | Tên dự án Compose; đồng thời gắn thẻ cho các ảnh `postgres` và AI được build tại máy | No |
| `POSTGRES_IMAGE` | `<project>-postgres:dev`, được build từ `platform/postgres/image` | Compose `postgres` | No |
| `POSTGRES_DB` | `dxos_db` | postgres, mọi database URL, init | No |
| `POSTGRES_USER` | `dxos_admin` | postgres, operator (`DATABASE_URL`), ai-migrate. Chỉ dành cho quản trị schema và Operator | No |
| `POSTGRES_PORT` | `5432` | Cổng PostgreSQL được công bố | No |
| `HASURA_PORT` | `8080` | Cổng Hasura được công bố | No |
| `KEYCLOAK_PORT` | `8085` | Cổng Keycloak được công bố; origin mặc định của `OIDC_ISSUER_URL`, `KEYCLOAK_HOSTNAME` và `DXOS_OIDC_ORIGIN` | No |
| `KESTRA_PORT` | `8082` | Cổng Kestra được công bố | No |
| `APISIX_GATEWAY_PORT` | `9080` | Cổng gateway được công bố | No |
| `CAP_PROCESS_PORT` | `8091` | Cổng cap-process được công bố | No |
| `WORKSPACE_UI_PORT` | `5173` | Cổng Workspace UI được công bố; origin mặc định của `DXOS_APP_URL` | No |
| `ENABLED_CAPABILITIES` | `cap-process,cap-hr,cap-work,cap-data,cap-ai` | Init (`04_capabilities.sh`), ai-migrate | No |
| `OPERATOR_APPS_DIR` | `./apps` | Compose `operator`: thư mục chứa các gói ứng dụng, được gắn ở chế độ chỉ đọc | No |
| `OPERATOR_RECONCILE_INTERVAL` | `30s` | Compose `operator`: thời gian giữa các lượt reconcile | No |
| `SEAWEEDFS_S3_PORT`, `CLAMAV_PORT` | `8333`, `3310` | Có trong `.env.example` nhưng không được sử dụng: không cổng nào được công bố | No |

## Các secret do `scripts/init-env.sh` tạo {#secrets-generated-by-scriptsinit-envsh}

`scripts/init-env.sh [--force] [path]` sao chép `.env.example` thành `.env` (chế
độ `600`) và thay mỗi biến bên dưới bằng một giá trị ngẫu nhiên: 32 chữ cái và
chữ số, cùng một khóa Fernet cho `AI_MODEL_MASTER_KEY`. Khóa này cũng hỗ trợ
danh sách xoay vòng phân tách bằng dấu phẩy. Script từ chối ghi đè
tệp hiện có nếu không có `--force`. Mật khẩu của các tài khoản đăng nhập runtime
chỉ được áp dụng khi PostgreSQL khởi tạo ổ đĩa lần đầu.

| Variable | Default when unset | Read by | Secret |
| --- | --- | --- | --- |
| `POSTGRES_PASSWORD` | Placeholder | postgres, operator, ai-migrate | Yes |
| `HASURA_ADMIN_SECRET` | Placeholder | hasura, operator | Yes |
| `KEYCLOAK_ADMIN_PASSWORD` | Placeholder | keycloak, keycloak-directory, `seed-demo.py`, `ai-up.sh` | Yes |
| `KESTRA_PASSWORD` | Placeholder | kestra, operator, cap-process | Yes |
| `KESTRA_WEBHOOK_KEY` | Placeholder | cap-process; kestra dưới dạng secret `DXOS_WEBHOOK_KEY` | Yes |
| `WORKFLOW_SERVICE_TOKEN` | Placeholder; ít nhất 32 ký tự | cap-process; kestra dưới dạng secret `DXOS_WORKFLOW_TOKEN` | Yes |
| `KESTRA_DATABASE_PASSWORD` | Placeholder | postgres init, kestra | Yes |
| `HASURA_DATABASE_PASSWORD` | Placeholder | postgres init, hasura | Yes |
| `PROCESS_DATABASE_PASSWORD` | Placeholder | postgres init, cap-process | Yes |
| `AUTHZ_DATABASE_PASSWORD` | Placeholder | postgres init, authz | Yes |
| `HR_DATABASE_PASSWORD` | Placeholder | postgres init, cap-hr | Yes |
| `KEYCLOAK_DIRECTORY_SECRET` | Empty: tài khoản xuất hiện khi lần đầu đăng nhập | authz, keycloak-directory | Yes |
| `KEYCLOAK_DATABASE_PASSWORD` | Placeholder | Chỉ Kubernetes: tài khoản cơ sở dữ liệu của chính Keycloak. Compose giữ file store của Keycloak và bỏ qua biến này | Yes |
| `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | Placeholder | seaweedfs, cap-process | Yes |
| `AI_DATABASE_PASSWORD`, `AI_WORKER_DATABASE_PASSWORD`, `AI_BROKER_DATABASE_PASSWORD` | Empty; overlay AI từ chối khởi động nếu thiếu chúng | postgres, ai-migrate, cap-ai, cap-ai-worker | Yes |
| `RAG_WORKER_CLIENT_SECRET`, `RAG_FILE_CLIENT_SECRET` | Empty | cap-ai-worker, cap-process (service client của Keycloak) | Yes |
| `AI_MODEL_MASTER_KEY` | Empty | cap-ai, cap-ai-worker: danh sách Fernet phân tách bằng dấu phẩy; key đầu mã hóa, mọi key giải mã khi xoay vòng | Yes |

`scripts/ai-up.sh` điền các giá trị AI và knowledge-client ở trên (cùng các
service subject và client ID phi-secret bên dưới) khi chúng còn trống, trong
`AI_ENV_FILE` (mặc định `.env`), và không bao giờ in chúng ra.

## Định danh, Keycloak và OIDC {#identity-keycloak-and-oidc}

| Variable | Default | Read by | Secret |
| --- | --- | --- | --- |
| `OIDC_ISSUER_URL` | `http://localhost:<KEYCLOAK_PORT>/realms/dxos` | authz, cap-hr, cap-process, cap-ai; workspace-ui dưới dạng `DXOS_OIDC_ISSUER` | No |
| `OIDC_JWKS_URL` | `http://keycloak:8085/realms/dxos/protocol/openid-connect/certs` | authz, cap-hr, cap-process, cap-ai | No |
| `OIDC_AUDIENCE` | `dxos-runtime` | authz, cap-hr, cap-process, cap-ai | No |
| `OIDC_TOKEN_URL` | `http://keycloak:8085/realms/dxos/protocol/openid-connect/token` | AI overlay: cap-process, cap-ai, cap-ai-worker | No |
| `KEYCLOAK_HOSTNAME` | `http://localhost:<KEYCLOAK_PORT>` | keycloak (`KC_HOSTNAME`): origin công khai trong issuer của token; phải khớp origin của `OIDC_ISSUER_URL` | No |
| `DXOS_OIDC_ORIGIN` | `http://localhost:<KEYCLOAK_PORT>` | workspace-ui: origin Keycloak được phép trong Content-Security-Policy | No |
| `KEYCLOAK_ADMIN` | `admin` | keycloak, keycloak-directory, `seed-demo.py` | No |
| `BOOTSTRAP_OPERATOR_EMAIL` | Empty: không bootstrap | authz: tài khoản trở thành `role_operator` khi đăng nhập lần đầu trong khi chưa vai trò nào giữ vai trò đó | No |
| `ROLE_CACHE_TTL` | `5s` (`0` đến `1m`) | authz, cap-hr, cap-process: thời gian tái sử dụng quyền vai trò của người dùng. `compose.yaml` và `deploy/k8s` chỉ truyền biến này cho authz và cap-hr, nên cap-process giữ mặc định nội bộ `5s` | No |
| `KEYCLOAK_URL`, `KEYCLOAK_REALM` | `http://keycloak:8085` (cố định trong Compose), `dxos` | authz: realm Keycloak mà directory client đọc khi `KEYCLOAK_DIRECTORY_SECRET` được đặt | No |
| `ACCOUNT_SYNC_INTERVAL` | `5m` (tối thiểu `1m`) | authz: chu kỳ đồng bộ directory. `compose.yaml` không truyền biến này | No |
| `WORKFLOW_SERVICE_USER_ID` | `22222222-2222-4222-8222-000000000005` | cap-process: tài khoản dịch vụ workflow trong `core.users` | No |
| `WORKFLOW_SERVICE_ROLE` | `role_workflow` | cap-process | No |

## Gateway và Workspace UI {#gateway-and-workspace-ui}

| Variable | Default | Read by | Secret |
| --- | --- | --- | --- |
| `DXOS_APP_URL` | `http://localhost:<WORKSPACE_UI_PORT>` | apisix: origin duy nhất của trình duyệt được phép theo CORS; keycloak: redirect đăng nhập được phép tại realm import | No |
| `APISIX_TRUSTED_PROXY` | `127.0.0.1/32` | apisix: phạm vi CIDR duy nhất mà `X-Forwarded-For` được tin cậy để xác định địa chỉ client. Chỉ Kubernetes (`dxos-public`); Compose không truyền biến này nên mặc định vẫn được áp dụng | No |

Keycloak chỉ nhập realm và redirect tương ứng cho `DXOS_APP_URL` vào một ổ đĩa
`keycloak-data` còn trống. Các giới hạn và timeout của gateway được cố định trong
`platform/apisix`; xem
[Giới hạn và timeout của gateway](../tasks/operate/install-compose.md#gateway-limits-and-timeouts).

## Lưu trữ đối tượng và quét tệp {#object-storage-and-file-scanning}

| Variable | Default | Read by | Secret |
| --- | --- | --- | --- |
| `S3_ENDPOINT` | `http://seaweedfs:8333` | cap-process | No |
| `S3_BUCKET` | `dxos-attachments` | cap-process | No |
| `S3_REGION` | `us-east-1` | cap-process | No |
| `CLAMAV_ADDRESS` | `clamav:3310` | cap-process; operator trong AI overlay (quét knowledge được đóng gói) | No |
| `FILES_TIMEOUT` | `30s` (tối đa `5m`) | cap-process: timeout cho lệnh gọi lưu trữ đối tượng. `compose.yaml` không truyền biến này | No |

Cặp khóa S3 nằm trong [bảng secret](#secrets-generated-by-scriptsinit-envsh).

## Kestra và workflow {#kestra-and-workflows}

| Variable | Default | Read by | Secret |
| --- | --- | --- | --- |
| `KESTRA_USER` | `admin@dxos.local` | kestra, operator, cap-process | No |
| `KESTRA_URL` | `http://kestra:8080` (cố định trong Compose) | operator, cap-process. Nếu thiếu, Operator không can thiệp workflow | No |
| `DXOS_PROCESS_URL` | `http://cap-process:8081` (cố định trong Compose) | kestra: secret flow dùng để truy cập cap-process | No |

`KESTRA_PASSWORD`, `KESTRA_WEBHOOK_KEY`, `WORKFLOW_SERVICE_TOKEN` và
`KESTRA_DATABASE_PASSWORD` là các secret do `init-env.sh` tạo;
[triển khai workflow và sự kiện](api/events.md) mô tả cách chúng được sử dụng.

## Operator {#operator}

Dịch vụ Compose `operator` và `dxos-controller` đọc các biến này; Compose đặt
chúng từ các giá trị ở trên, còn trên Kubernetes `apply.sh` ghi chúng vào Secret
`dxos-operator-config`.

| Variable | Default | Read by | Secret |
| --- | --- | --- | --- |
| `DATABASE_URL` | Được build từ `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | operator, dxos-controller | Yes |
| `HASURA_URL` | `http://hasura:8080` | operator, dxos-controller | No |
| `HASURA_ADMIN_SECRET` | Xem phần secret | operator, dxos-controller | Yes |
| `KESTRA_URL`, `KESTRA_USER`, `KESTRA_PASSWORD` | Xem ở trên | operator, dxos-controller | Chỉ mật khẩu |

[Tài liệu tham khảo `dxos-operator`](cli/dxos-operator.md) liệt kê đầy đủ
environment và các flag của controller.

## Dịch vụ AI {#ai-services}

Các biến này áp dụng cho AI overlay (`compose.rag.yaml`, được khởi động bởi
`scripts/ai-up.sh` hoặc `make ai-up`).

| Variable | Default | Read by | Secret |
| --- | --- | --- | --- |
| `AI_EGRESS_GUARD_MODE` | `enforce` (`audit` hoặc `enforce`) | cap-ai, cap-ai-worker: socket guard chặn kết nối ngoài phạm vi ở chế độ `enforce`, ghi địa chỉ và port ở chế độ `audit` | No |
| `AI_MODEL_PROBE_MAX_AGE_SECONDS` | `2592000` (60–31.536.000) | cap-ai: tuổi tối đa của probe thành công khi liên kết model hoặc thêm fallback | No |
| `AI_MODEL_TIMEOUT_SECONDS` | `18` (lớn hơn 0, tối đa `120`) | cap-ai, cap-ai-worker: lệnh gọi mô hình tương tác (câu trả lời Assistant, embedding truy vấn và reranking, probe LLM và RERANKER) | No |
| `AI_MODEL_BACKGROUND_TIMEOUT_SECONDS` | `120` (lớn hơn 0, tối đa `180`) | cap-ai, cap-ai-worker: lệnh gọi mô hình của worker (embedding lập chỉ mục, mô tả ảnh, probe EMBEDDING và VLM) | No |
| `AI_MODEL_MASTER_KEY` | Empty | cap-ai, cap-ai-worker: danh sách Fernet phân tách bằng dấu phẩy; key đầu mã hóa, mọi key giải mã khi xoay vòng. Giữ mọi key đang dùng cùng bản sao lưu | Yes |
| `RAG_PRIVATE_UPLOAD_ENABLED` | `true` trong AI overlay; khi bỏ đặt thì tắt, và `compose.yaml` gốc không truyền biến này | cap-process: tải lên thư viện cá nhân; chỉ giá trị `true` mới bật tính năng | No |
| `RAG_APP_KNOWLEDGE_UPLOAD_ENABLED` | `false` | cap-process: tải lên knowledge của ứng dụng, từ chối với 503 trừ khi giá trị là `true`; cap-ai: chỉ báo cáo `can_upload` cho manager khi tính năng tải lên đang bật | No |
| `RAG_WORKER_SERVICE_SUBJECT` | `33333333-3333-4333-8333-000000000001` | cap-process, cap-ai; overlay yêu cầu biến này | No |
| `RAG_FILE_SERVICE_SUBJECT` | `33333333-3333-4333-8333-000000000002` | cap-process, cap-ai; overlay yêu cầu biến này | No |
| `RAG_WORKER_CLIENT_ID` | `dxos-rag-worker` | cap-ai-worker | No |
| `RAG_FILE_CLIENT_ID` | `dxos-file-service` | cap-process | No |
| `RAG_WORKER_BEARER_TOKEN`, `RAG_FILE_BEARER_TOKEN` | Empty | Token tĩnh tùy chọn cho cùng các dịch vụ; token tĩnh thắng client secret, vốn tự động gia hạn | Yes |
| `RAG_INTERNAL_BEARER_TOKEN` | `RAG_FILE_BEARER_TOKEN` | cap-process | Yes |
| `AI_ENV_FILE` | `.env` | `scripts/ai-up.sh`: nơi ghi các AI secret được tạo | No |

Overlay cũng cố định các địa chỉ nội bộ `RAG_INTERNAL_AI_URL`,
`RAG_INTERNAL_FILE_URL`, `RAG_INTERNAL_LISTEN` và `AI_BROKER_URL`. Xem
[Mô hình và provider AI](../tasks/administer/ai-models.md#slow-providers) để biết
thời điểm cần tăng timeout.

## Quan sát {#observability}

Tất cả đều tắt hoặc trống theo mặc định;
[Quan sát](../tasks/operate/observability.md#environment-variables) mô tả từng
giá trị.

| Variable | Default | Read by | Secret |
| --- | --- | --- | --- |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | Empty: exporter tắt | authz, cap-hr, cap-process, kestra | No |
| `OTEL_SERVICE_NAME` | Đặt theo từng dịch vụ (`dxos-authz`, `cap-hr`, `cap-process`) | authz, cap-hr, cap-process | No |
| `OTEL_RESOURCE_ATTRIBUTES` | Empty | authz, cap-hr, cap-process | No |
| `OTEL_TRACES_EXPORTER` | `otlp` | kestra | No |
| `OTEL_EXPORTER_OTLP_PROTOCOL` | `http/protobuf` trong `.env.example` | None: `compose.yaml` không truyền biến này | No |
| `OTEL_APISIX_SAMPLER` | `always_off` | apisix | No |
| `OTEL_COLLECTOR_ADDRESS` | `127.0.0.1:4318` | apisix | No |
| `KESTRA_OTEL_ENABLED`, `KESTRA_TRACES_ROOT`, `KESTRA_OTLP_METRICS_ENABLED`, `KESTRA_OTEL_ENDPOINT` | `false`, `DISABLED`, `false`, empty | kestra | No |
| `KC_FEATURES` | `opentelemetry` | keycloak | No |
| `KC_TRACING_ENABLED`, `KC_TRACING_ENDPOINT`, `KC_TRACING_PROTOCOL` | `false`, empty, `http/protobuf` | keycloak | No |
| `KC_METRICS_ENABLED`, `KC_LOG_CONSOLE_OUTPUT` | `false`, `default` | keycloak | No |

## Thiết lập mô hình: `.env.models` {#model-setup-envmodels}

`scripts/seed-models.py` đọc `.env.models` (sao chép `.env.models.example`; Git
bỏ qua tệp này) hoặc tệp được truyền bằng `--env-file`; các biến `AI_*` được
xuất trong shell sẽ ghi đè tệp. Script đăng ký provider và mô hình qua AI
Management API, rồi gắn mỗi slot sau khi probe thành công; `--dry-run` không thay
đổi gì. Mỗi slot là `LLM`, `EMBEDDING`, `VLM` hoặc `RERANKER`; một slot không có
`AI_<SLOT>_MODEL` sẽ bị bỏ qua. Xem
[Thiết lập mô hình từ environment](../tasks/administer/ai-models.md#set-up-models-from-the-environment).

| Variable | Default | Meaning | Secret |
| --- | --- | --- | --- |
| `AI_<SLOT>_MODEL` | Empty: bỏ qua slot | Tên mô hình do provider phục vụ | No |
| `AI_<SLOT>_ENDPOINT` | None; bắt buộc với mô hình | Base URL của provider; `HOSTED` cần `https` | No |
| `AI_<SLOT>_EXECUTION` | None; bắt buộc với mô hình | `HOSTED` hoặc `LOCAL` | No |
| `AI_<SLOT>_PROTOCOL` | None; bắt buộc với mô hình | Protocol trong registry hiện tại có thể phục vụ mục đích của slot | No |
| `AI_<SLOT>_API_KEY` | Empty | Khóa provider; không bao giờ được in ra | Yes |
| `AI_<SLOT>_DIMENSION` | None | Độ dài vector; bắt buộc cho `EMBEDDING` | No |
| `AI_<SLOT>_INPUT_CHARS` | `24000` (mặc định API) | Giới hạn đầu vào | No |
| `AI_<SLOT>_OUTPUT_TOKENS` | `1024` (mặc định API) | Giới hạn đầu ra | No |
| `AI_ALLOW_HOSTED_PERSONAL`, `AI_ALLOW_HOSTED_APPLICATION` | Không thay đổi khi bỏ đặt | `true` hoặc `false`: knowledge cá nhân và knowledge ứng dụng có được gửi tới hosted model hay không | No |
| `AI_SEED_ADMIN` | `quan.tri` | Tài khoản operator nền tảng (`role_operator`) mà script đăng nhập bằng mật khẩu `DEMO_PASSWORD` | No |

Các slot có cùng endpoint, execution và protocol chia sẻ một provider. Cổng
của ngăn xếp và mật khẩu quản trị Keycloak vẫn lấy từ `.env`.

## Script demo {#demo-script}

| Variable | Default | Read by | Secret |
| --- | --- | --- | --- |
| `DEMO_PASSWORD` | Mặc định demo đã công bố | `scripts/seed-demo.py`: mật khẩu của tài khoản demo; `scripts/seed-models.py` cũng dùng nó để đăng nhập dưới `AI_SEED_ADMIN`. Hãy đặt mật khẩu riêng trên mọi bản cài đặt có thể truy cập | Yes |
| `SCAN_WAIT_SECONDS` | `180` | `scripts/seed-demo.py`: thời gian chờ quét virus của báo giá | No |
| `DXOS_PSQL` | `docker compose exec -T postgres` | `scripts/seed-demo.py`: cách chạy `psql` | No |

## Kubernetes {#kubernetes}

`deploy/k8s/apply.sh <overlay directory> <env file>` chỉ đọc các khóa bên dưới
từ env file (không thực thi tệp), tạo các namespace `dxos` và
`dxos-operator-system` cùng các Secret, sau đó áp dụng overlay bằng server-side
apply. Mỗi khóa bắt buộc phải có ít nhất 16 chữ cái hoặc chữ số; các giá trị
placeholder phát triển bị từ chối. Giữ env file ngoài Git và sao lưu tệp:
đây là bản sao duy nhất. Pod đọc các secret của nó khi khởi động, vì vậy hãy
khởi động lại mọi thành phần đọc secret đã thay đổi
([Triển khai trên Kubernetes](../tasks/operate/deploy-kubernetes.md#secrets)).

| Object | Namespace | Keys | Source |
| --- | --- | --- | --- |
| Secret `dxos-secrets` | `dxos` | `POSTGRES_PASSWORD`, `HASURA_ADMIN_SECRET`, `KEYCLOAK_ADMIN_PASSWORD`, `KESTRA_PASSWORD`, `KESTRA_WEBHOOK_KEY`, `WORKFLOW_SERVICE_TOKEN`, `KESTRA_DATABASE_PASSWORD`, `HASURA_DATABASE_PASSWORD`, `PROCESS_DATABASE_PASSWORD`, `AUTHZ_DATABASE_PASSWORD`, `HR_DATABASE_PASSWORD`, `KEYCLOAK_DIRECTORY_SECRET`, `KEYCLOAK_DATABASE_PASSWORD`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` (tất cả bắt buộc) | Env file |
| Secret `seaweedfs-s3` | `dxos` | `s3.json`: định danh S3 được điền bằng cặp khóa | `platform/seaweedfs/s3.json` và env file |
| Secret `dxos-operator-config` | `dxos-operator-system` | `DATABASE_URL`, `HASURA_URL`, `HASURA_ADMIN_SECRET`, `KESTRA_URL`, `KESTRA_USER`, `KESTRA_PASSWORD` | Được build bởi `apply.sh` |
| Secret `dxos-keda` | `dxos` | `KEDA_DATABASE_PASSWORD` (tùy chọn; chỉ dùng với component `components/keda`) | Env file |
| ConfigMap `dxos-public` | `dxos` | Xem bên dưới | `deploy/k8s/base/kustomization.yaml`, thay thế bởi overlay |
| ConfigMap `dxos-otel` | `dxos` | `OTEL_EXPORTER_OTLP_ENDPOINT`, `KESTRA_OTEL_ENDPOINT`, `OTEL_COLLECTOR_ADDRESS` | `components/otel`, opt-in |

`dxos-public` giữ các thiết lập công khai, không-secret. Các giá trị cơ sở khớp
với Compose trên localhost; một overlay đặt các origin riêng của bản triển khai.

| Key | Base value | Read by |
| --- | --- | --- |
| `KEYCLOAK_HOSTNAME` | `http://localhost:8085` | keycloak |
| `OIDC_ISSUER_URL` | `http://localhost:8085/realms/dxos` | authz, cap-hr, cap-process, workspace-ui |
| `DXOS_OIDC_ORIGIN` | `http://localhost:8085` | workspace-ui |
| `DXOS_APP_URL` | `http://localhost:5173` | apisix, keycloak |
| `APISIX_TRUSTED_PROXY` | `127.0.0.1/32` (overlay `eks` đặt `192.168.0.0/16`) | apisix |
| `KESTRA_USER` | `admin@dxos.local` | kestra, cap-process |
| `BOOTSTRAP_OPERATOR_EMAIL` | Empty | authz |

Chính `apply.sh` đọc `KUBECTL` (mặc định `kubectl`). [Tài liệu tham khảo
`dxos-operator`](cli/dxos-operator.md#dxos-controller-flags) liệt kê các flag
của controller (`--requeue-interval`, `--reconciliation-timeout` và các flag
khác).

## Liên quan {#related}

- [Cài đặt bằng Compose](../tasks/operate/install-compose.md)
- [Triển khai trên Kubernetes](../tasks/operate/deploy-kubernetes.md)
- [Danh sách kiểm tra production](../tasks/operate/production-checklist.md)
