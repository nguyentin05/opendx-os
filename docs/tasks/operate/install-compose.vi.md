---
title: Cài bằng Compose
description: Cài từ release archive trên một host hoặc trên cụm Kubernetes phát triển.
diataxis: how-to
status: active
last_reviewed: 2026-12-02
source_reviewed: 2026-12-02
---

# Cài bằng Compose

Mục tiêu: cài OpenDX-OS từ release archive trên một host hoặc trên cụm
Kubernetes phát triển.

Với lần chạy local đầu tiên, tutorial ngắn hơn [Cài đặt](../../get-started/installation.md)
đã đủ. Trang này trình bày release archive, triển khai Compose production,
các giới hạn của gateway và cụm Kubernetes phát triển.

Local stack có thể được bỏ đi: PostgreSQL cấp trước các runtime role bị giới
hạn trước khi Hasura và các capability service khởi động, còn Kestra chờ đến
khi database của riêng nó tồn tại. Ghi lại bằng chứng bằng
[Xác minh](../../contribute/verification.md). Với mọi environment variable và
giá trị mặc định, xem [cấu hình](../../reference/configuration.md).

Stack dùng các Compose file sau:

| File | Bổ sung |
| --- | --- |
| `compose.yaml` | PostgreSQL, Hasura, `dxos-authz`, Keycloak, SeaweedFS, ClamAV, Kestra, Operator, cap-process, cap-hr, APISIX và Workspace UI |
| `compose.rag.yaml` | Python AI API và worker, Alembic one-shot và PostgreSQL với pgvector và PGMQ. Bắt đầu bằng [các bước cài AI](../administer/ai-models.md#compose-installation). |
| `compose.integration.yaml` | Fixture chỉ dành cho integration test suite |

## Trước khi bắt đầu {#before-you-begin}

- Docker Engine và Docker Compose v2
- Go 1.24+ (với `GOTOOLCHAIN=auto` cho các Go 1.27.4 module build)
- Node.js 22+ và npm (để build `workspace-ui`)
- Python 3.12+ với `PyYAML` (để xác minh contract và seed dữ liệu demo)
- `postgresql-client` phiên bản 17 (`psql`, `pg_dump`) cho các thao tác cơ sở dữ
  liệu; [sao lưu và khôi phục](backup-restore.md#client-version) dừng lại khi
  client cũ hơn
- Kết nối mạng từ host: lần khởi động đầu tiên tải image từ public registry
  và build Operator, các capability service và Workspace UI từ mã nguồn, đồng
  thời tải các Go và npm module

Chưa công bố kích thước host nào cho Compose. Với các đo lường đã thực hiện,
xem [hiệu năng](../../reference/performance.md). Với những gì một host duy nhất
có thể và không thể cung cấp, xem
[tính sẵn sàng và khả năng mở rộng](production-checklist.md#availability-and-scaling).

## Cài release archive ngoài repository {#out-of-tree-archive-installation}

1. Lấy mã nguồn tại release tag, rồi build release archive và xác minh checksum:

    ```bash
    git clone https://github.com/nguyentin05/opendx-os.git
    cd opendx-os
    VERSION=1.0.0                # bản phát hành cần cài, không kèm "v"
    git checkout "v$VERSION"
    ./scripts/package_release.sh "$VERSION"
    (cd dist && sha256sum -c "dxos-open-core-$VERSION.tar.gz.sha256")
    ```

    Kết quả mong đợi: script in
    `[package-release] Created
    <path>/dist/dxos-open-core-<version>.tar.gz and <path>.sha256`, và
    `sha256sum` in
    `dxos-open-core-<version>.tar.gz: OK`.

2. Giải nén archive ra ngoài Git repository rồi chạy installer. Installer cần
   Go vì nó build `bin/dxos-operator` và `bin/cap-process` trong thư mục đích.
   Chỉ root mới ghi được `/opt`, nên hãy tạo trước thư mục đích cho người dùng
   của bạn:

    ```bash
    sudo install -d -o "$USER" /opt/opendx-os
    tar -xzf "dist/dxos-open-core-$VERSION.tar.gz" -C /tmp
    "/tmp/dxos-open-core-$VERSION/scripts/install.sh" /opt/opendx-os
    ```

    Kết quả mong đợi: installer kết thúc bằng
    `==> OpenDX-OS (DX-OS Open-Core)
    installation completed successfully at: /opt/opendx-os`. Nó sao chép
    `platform`, `apps`, `contracts`, `operator`, `capabilities`,
    `workspace-ui`, `scripts`, Compose file, `.env.example`, `Makefile` và
    các license file. Nó không sao chép `deploy/` hoặc `tests/`; các thư mục
    đó giữ lại trong archive đã giải nén.

    Để kiểm thử archive, chạy
    `/tmp/dxos-open-core-<version>/scripts/test-installation.sh` từ archive đã
    giải nén. Script đóng gói và cài lại source tree trong thư mục tạm, nên
    cần Go và thư mục `tests/` của archive, thứ mà `install.sh` không sao
    chép. Trong thư mục đã cài, script dừng với `NOT_RUN`.

3. Cấu hình environment variable và khởi động service:

    ```bash
    cd /opt/opendx-os
    scripts/init-env.sh      # .env với secret ngẫu nhiên
    docker compose up -d
    scripts/test-compose.sh
    ```

    `scripts/init-env.sh` từ chối ghi đè `.env` đã tồn tại. Tùy chọn `--force`
    thay file bằng secret mới, secret này không còn khớp với data volume đã tồn
    tại.

    Kết quả mong đợi: `scripts/test-compose.sh` chờ tối đa 300 giây
    (`WAIT_SECONDS`) cho mọi service, đăng nhập với từng runtime role từ một
    container khác và thăm dò từng HTTP entry point. Dòng cuối là
    `[test-compose] PASS`, hoặc
    `[test-compose] FAIL: <N> check(s) failed`. Script mong đợi mọi package
    trong `apps/` ở trạng thái Ready, trừ package khai báo capability mà
    `ENABLED_CAPABILITIES` đã tắt, package đó bị Operator từ chối cài. Lần
    khởi động đầu build image, và ClamAV tải signature trước khi báo healthy,
    nên lần chạy đầu mất nhiều thời gian hơn các lần sau.

    Khi lần khởi động đầu chạy, PostgreSQL tải các capability được liệt kê trong
    `ENABLED_CAPABILITIES` (mặc định
    `cap-process,cap-hr,cap-work,cap-data,cap-ai`, các capability mà sample app
    cần), đặt password của runtime role
    (`HASURA_DATABASE_PASSWORD`, `AUTHZ_DATABASE_PASSWORD`,
    `PROCESS_DATABASE_PASSWORD`, `HR_DATABASE_PASSWORD` và các biến `AI_*` cho
    cap-ai), rồi tạo database `dxos_kestra` riêng
    (`KESTRA_DATABASE_PASSWORD`) trong
    `platform/postgres/init/08_runtime_passwords.sh`. Việc này chỉ xảy ra một
    lần cho mỗi data volume: thay đổi giá trị trong `.env` sau đó không đổi
    password của role. Để thay đổi password trên bản cài đang chạy, xem
    [Thay đổi password cơ sở dữ liệu](#change-a-database-password).
    `docker compose down -v` cũng áp dụng giá trị mới, nhưng xóa mọi volume,
    và cùng với đó là mọi dữ liệu, tài khoản và file.

    `scripts/init-env.sh` cũng tạo cặp S3 key của SeaweedFS
    (`S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`). SeaweedFS xây dựng identity
    của nó từ cặp key khi khởi động
    (`platform/seaweedfs/start.sh` điền template
    `platform/seaweedfs/s3.json`) và cap-process ký bằng nó. Nếu không có
    `.env`, Compose quay lại các giá trị development
    `change-me-local-*` trong `compose.yaml`, chỉ phù hợp với máy local. Để
    thay đổi cặp key, cập nhật `.env` và chạy
    `docker compose up -d seaweedfs cap-process`; các object đã lưu được giữ lại.

4. Tùy chọn: khởi động các AI service. `make ai-up` khởi động Compose project
   riêng `opendx-os-ai`, trừ khi `COMPOSE_PROJECT_NAME` đặt tên khác, với
   volume mới, rỗng và cùng host port như stack ở bước 3. Dừng stack ở bước 3
   bằng `docker compose down` (không dùng `-v`, tùy chọn này giữ volume) hoặc
   bỏ qua `docker compose up -d` ở bước 3. Rồi chạy `make ai-up`. Lệnh này tạo
   service credential trong `.env` (đặt `AI_ENV_FILE` thành một đường dẫn khác
   để giữ credential trong file riêng), khởi tạo PostgreSQL và bật Personal
   Library sau khi application của nó ở trạng thái Ready.

    Kết quả mong đợi:
    `[ai-up] Personal Library is available. Configure the
    Assistant's LLM from Workspace AI Management.` Project mới có Keycloak
    store riêng, nên hãy tạo lại tài khoản hoặc seed chúng (bước 7).

    Mọi lệnh Compose sau này cho bản cài này cần cùng project và file:
    `docker compose -p opendx-os-ai -f compose.yaml -f compose.rag.yaml …`.
    Để dùng `docker compose` thường, thêm các dòng sau vào `.env`:

    ```bash
    COMPOSE_PROJECT_NAME=opendx-os-ai
    COMPOSE_FILE=compose.yaml:compose.rag.yaml
    ```

    Để bật generated answer, cấu hình LLM trong Workspace AI Management.
    Xem [Cài đặt và thiết lập AI](../administer/ai-models.md).

    Model không nằm trong stack này: tổ chức phải cung cấp model. Cho trial
    local, `deploy/examples/model-serving/` (trong archive hoặc Git checkout;
    `install.sh` không sao chép `deploy/`) là ví dụ chạy Ollama cho LLM,
    EMBEDDING và VLM, cùng Infinity Python/v2 cho RERANKER. Xem
    [Ví dụ: chạy model local](../administer/ai-models.md#example-run-models-locally).

5. Thiết lập đăng nhập và operator đầu tiên. Đăng nhập dùng Keycloak (realm
   `dxos`, client `dxos-portal`, browser flow với PKCE).

    - Tạo tài khoản trong Keycloak admin console
      (`http://localhost:8085/admin`,
      `KEYCLOAK_ADMIN`/`KEYCLOAK_ADMIN_PASSWORD`) hoặc trong directory mà
      Keycloak liên kết.
    - Người dùng xuất hiện trong `core.users` ở yêu cầu đầu tiên. Khi
      `KEYCLOAK_DIRECTORY_SECRET` được đặt (`scripts/init-env.sh` đặt giá trị
      này), họ xuất hiện ngay khi operator liệt kê tài khoản, nên bạn có thể
      cấp vai trò và phòng ban trước lần đăng nhập đầu tiên. Tài khoản bị vô
      hiệu hóa hoặc xóa trong Keycloak bị từ chối trong vài phút
      (`ACCOUNT_SYNC_INTERVAL` của dxos-authz mặc định `5m`, và `compose.yaml`
      không truyền giá trị này). Nếu không có giá trị này, tài khoản bị vô
      hiệu hóa vẫn hoạt động cho đến khi access token hết hạn. One-shot service
      `keycloak-directory` thiết lập client Keycloak `dxos-directory` để liệt
      kê tài khoản; client này chỉ được đọc người dùng của realm `dxos`.
    - Đặt `BOOTSTRAP_OPERATOR_EMAIL` trong `.env` thành email của tài khoản
      quản trị bản cài đặt, và đánh dấu email đó là đã xác minh trong
      Keycloak. Lần đăng nhập đầu tiên biến tài khoản thành platform operator
      (`role_operator`, một lần) khi chưa ai giữ vai trò đó. Email chưa xác
      minh bị bỏ qua. Để kiểm tra, chạy
      `docker compose logs authz | grep "now the platform operator"`. Lệnh
      này hiển thị
      `<email> is now the platform operator (first sign-in of
      BOOTSTRAP_OPERATOR_EMAIL)`.
    - Người dùng không thể tự thay đổi email hoặc name, và realm khóa tài khoản
      trong một thời gian sau năm lần nhập sai password. Keycloak chỉ nhập
      `realm-export.json` vào volume `keycloak-data` mới, nên với bản cài đã
      tồn tại, hãy áp dụng các realm setting này trong admin console.

    Cơ sở dữ liệu được tạo trước release 0.4.0 cần core migration 0008 cho
    danh sách tài khoản và kiểm tra tài khoản bị vô hiệu hóa:
    `scripts/migrate-core.sh --database-url-env <VAR> --through 0008`, trong
    đó `<VAR>` là tên biến chứa administrator connection URL. Bản cài mới đã
    có migration này.

    Platform operator sau đó cấp và thu hồi vai trò qua
    `/api/auth/users/{id}/roles/{role}`
    ([tích hợp UI](../develop/integrate-the-ui.md#8-administration)), còn
    người dùng giữ `role_hr_admin` duy trì phòng ban và nhân viên qua
    `/api/cap/hr`. Vai trò có hiệu lực trong `ROLE_CACHE_TTL` (mặc định `5s`)
    và không cần token mới
    ([ADR 0007](../../adr/0007-keycloak-authenticates-platform-authorizes.md)).

6. Nếu cung cấp platform tại các địa chỉ khác, hãy đặt browser origin.
   Workspace UI gửi `Content-Security-Policy` chỉ cho phép trình duyệt gọi
   chính origin của nó và Keycloak origin trong `DXOS_OIDC_ORIGIN` (mặc định
   `http://localhost:<KEYCLOAK_PORT>`). Nó đăng nhập bằng realm trong
   `OIDC_ISSUER_URL` (mặc định
   `http://localhost:<KEYCLOAK_PORT>/realms/dxos`), giá trị được đọc từ
   `/config.js` khi khởi động. Với các cổng khác trên `localhost`, chỉ các
   giá trị `*_PORT` thay đổi
   ([cổng khác](../../get-started/installation.md#other-ports)).

    Để cung cấp platform trên host name, đặt TLS reverse proxy trước host, với
    hai host name:

    | Host name | Proxy chuyển tiếp đến |
    | --- | --- |
    | App host, ví dụ `app.example.org` | Workspace UI trên `WORKSPACE_UI_PORT` (mặc định `5173`), thành phần này chuyển `/api/` và `/v1/graphql` đến gateway |
    | Auth host, ví dụ `id.example.org` | Keycloak trên `KEYCLOAK_PORT` (mặc định `8085`). Trả `404` cho `/admin`, `/realms/master` và `/`, như entry point Kubernetes |

    Các cổng được publish chỉ listen trên `BIND_ADDRESS` (mặc định
    `127.0.0.1`), nên proxy trên cùng host có thể truy cập nhưng mạng bên ngoài
    không truy cập. Giữ mặc định đó. Rồi đặt các giá trị sau trong `.env`
    (hoặc dưới dạng container environment variable khi chạy image ở nơi khác),
    ví dụ:

    ```bash
    KEYCLOAK_HOSTNAME=https://id.example.org
    OIDC_ISSUER_URL=https://id.example.org/realms/dxos
    DXOS_OIDC_ORIGIN=https://id.example.org
    DXOS_APP_URL=https://app.example.org
    ```

    `DXOS_APP_URL` là Workspace UI address mà realm import chấp nhận làm
    sign-in redirect. Giống các realm setting khác, giá trị chỉ áp dụng cho
    volume `keycloak-data` mới. Với bản cài đã tồn tại, thêm
    `<DXOS_APP_URL>/*` vào **Valid redirect URIs** của client `dxos-portal`
    trong realm `dxos` trong admin console. Trình duyệt chỉ đăng nhập trên
    HTTPS hoặc `localhost`. `DXOS_APP_URL` cũng là origin duy nhất mà gateway
    trả lời cross-origin request (CORS; mặc định
    `http://localhost:<WORKSPACE_UI_PORT>`), còn Hasura không tự gửi CORS
    header. Xem [giới hạn gateway](#gateway-limits-and-timeouts).

7. Tùy chọn: seed organization demo bằng
   `scripts/seed-demo.py seed`. Lệnh tạo ba phòng ban và sáu tài khoản
   Keycloak (password `DEMO_PASSWORD`, mặc định `Demo@2026`) với vai trò
   procurement, maintenance và timesheet (cùng vai trò Personal Library khi
   bật `cap-ai`) và có thể chạy lại an toàn. Các subcommand khác kiểm tra stack:

    - `scripts/seed-demo.py scopes` tạo file mẫu purchase request (mỗi request
      có quote được tải lên cap-process và quét bằng ClamAV) rồi in ra những gì
      từng người nhìn thấy qua gateway.
    - `scripts/seed-demo.py flow` đưa một request qua submit, department
      approval và budget approval bằng lệnh cap-process, gồm cả các lần từ
      chối trên đường đi.
    - `scripts/seed-demo.py admin` cho operator cấp và thu hồi một vai trò,
      đồng thời hiển thị người dùng được làm gì trước và sau thay đổi.
    - `scripts/seed-demo.py org` cho HR administrator thêm một phòng ban và
      chuyển một người vào phòng ban đó.
    - `scripts/seed-demo.py lines` tạo một request với vendor trong application
      vendor list và các line item, rồi hiển thị ai được đọc và thay đổi các
      dữ liệu đó trước và sau khi gửi.

    Chỉ dùng chúng trên local stack. Không bao giờ seed bản cài đang lưu dữ
    liệu thật hoặc tài khoản thật: mọi demo account dùng cùng một password đã
    biết.

8. Cài ứng dụng. Service `operator` cài chính xác các application package trong
   `OPERATOR_APPS_DIR` (mặc định `./apps`, được mount read-only), kiểm tra
   theo `OPERATOR_RECONCILE_INTERVAL` (mặc định `30s`). Nó chạy
   `dxos-operator reconcile --dir /apps --interval 30s`, cùng planner và
   apply code với Kubernetes controller. Không container nào cần được tạo lại:

    - Để cài một package, sao chép thư mục của nó vào. Để nâng cấp, chỉnh sửa
      package.
    - Để gỡ, xóa package. Dòng `core.apps` trở thành `Removed`, Hasura
      permission và flow của package bị xóa, packaged knowledge của package bị
      retire, còn domain table, dữ liệu và role được giữ lại.
    - Hasura metadata thay đổi thủ công được sửa ở lượt reconcile tiếp theo.

    Operator cũng triển khai workflow của từng ứng dụng đến Kestra và giữ
    workflow đó tại đó. Flow bị xóa hoặc chỉnh trong Kestra sẽ được khôi phục
    ở lượt reconcile tiếp theo, và cap-process bắt đầu gửi event của application
    đến flow ngay sau khi flow được triển khai. Không thứ gì được tải lên thủ
    công
    ([workflow deployment](../../reference/api/events.md#workflow-deployment)).

    Mỗi package mới hoặc thay đổi được cài riêng, nên package bị từ chối
    (ví dụ capability chưa được bật) không làm chậm các package khác. Package
    bị từ chối được thử lại khi thay đổi hoặc sau mười phút. Khi có package
    không hợp lệ (chẳng hạn copy dở), không package nào bị gỡ. Theo dõi
    Operator bằng `docker compose logs -f operator`, và đọc trạng thái từng
    package từ registry:

    ```bash
    docker compose exec -T postgres sh -c \
      'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT app_id, status, last_error FROM core.apps"'
    ```

    Kết quả mong đợi: mọi package đã cài hiển thị `Ready` và `last_error` rỗng.

    Trong thư mục đã cài, `install.sh` đã build `bin/dxos-operator`. Trong Git
    checkout không dùng Compose, build binary
    (`make -C operator build` ghi `operator/bin/dxos-operator` và
    `operator/bin/dxos-controller`). Bản build đóng dấu Operator version bằng
    `git describe --tags --always --dirty` (fallback là `dev`), nên
    `operator/bin/dxos-operator version` báo revision đã build. Rồi xác minh và
    áp dụng application manifest bằng chính `.env` của bạn:

    ```bash
    operator/bin/dxos-operator validate apps/procurement/manifest.yaml
    HASURA_URL=http://localhost:8080 HASURA_ADMIN_SECRET=<HASURA_ADMIN_SECRET> \
    DATABASE_URL='postgres://<POSTGRES_USER>:<POSTGRES_PASSWORD>@localhost:5432/<POSTGRES_DB>?sslmode=disable' \
    operator/bin/dxos-operator apply apps/procurement/manifest.yaml
    ```

## Thay đổi mật khẩu cơ sở dữ liệu {#change-a-database-password}

Runtime role password trong `.env` chỉ đến PostgreSQL khi data volume được tạo
lần đầu. Để thay password trên bản cài đang chạy, hãy thay đổi role và service
đăng nhập bằng role đó cùng lúc:

| Biến `.env` | Role | Service |
| --- | --- | --- |
| `HASURA_DATABASE_PASSWORD` | `dxos_hasura` | `hasura` |
| `AUTHZ_DATABASE_PASSWORD` | `dxos_authz` | `authz` |
| `PROCESS_DATABASE_PASSWORD` | `dxos_process` | `cap-process` |
| `HR_DATABASE_PASSWORD` | `dxos_hr` | `cap-hr` |
| `KESTRA_DATABASE_PASSWORD` | `dxos_kestra` | `kestra` |

1. Mở `psql` với tư cách administrator và đặt password mới cho role, ví dụ
   `dxos_process`. `\password` yêu cầu nhập giá trị, nên password không xuất
   hiện trong shell history:

    ```bash
    docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
    ```

    ```sql
    \password dxos_process
    ```

2. Đặt cùng giá trị trong `.env` (ở đây là `PROCESS_DATABASE_PASSWORD`).
3. Tạo lại service để service đọc giá trị mới:
   `docker compose up -d cap-process`.

Kết quả mong đợi: service khởi động và `scripts/test-compose.sh` pass. Các data
volume được giữ lại.

## Nâng cấp nền tảng {#upgrade-the-platform}

Compose installation chưa có in-place upgrade path đã được kiểm thử.
`install.sh` sao chép một release lên thư mục đã tồn tại mà không xóa các file
mà release mới đã bỏ, và không script nào nâng cấp data volume từ release này
sang release khác. Cho đến khi có script đó, đường được hỗ trợ là sao lưu,
cài mới và khôi phục:

1. Tạo một bản sao lưu đã xác minh trên release hiện tại
   ([Sao lưu và khôi phục](backup-restore.md)).
2. Cài release mới với cùng `.env`, trên volume rỗng.
3. Khôi phục bản sao lưu. Cơ sở dữ liệu đã khôi phục chứa schema của release
   trước, nên hãy áp dụng core migration mà release mới bổ sung bằng
   `scripts/migrate-core.sh --database-url-env <VAR> --through <version>`.
   Lệnh in `PASS: migrations applied or unchanged`.
4. Chạy `scripts/test-compose.sh` và các kiểm tra trong
   [khôi phục đã xác minh](backup-restore.md#verified-restore).

Để rollback, khôi phục cùng bản sao lưu trên release trước.

## Giới hạn và thời gian chờ của gateway {#gateway-limits-and-timeouts}

APISIX (`platform/apisix`, các file giống nhau trên Kubernetes) áp dụng các
giới hạn sau cho mọi bản cài. Rate limit đếm request theo địa chỉ client và
từng route trong fixed 60-second window, rồi trả `429` khi vượt ngưỡng:

| Route | Request mỗi phút cho mỗi địa chỉ client |
| --- | --- |
| `/v1/graphql` | 1.200 |
| `/api/cap/process/*`, `/api/cap/hr/*`, `/api/cap/ai/*` | 600 mỗi route |
| `/api/auth/*` | 300 |
| `/realms/dxos/*` (discovery, token, key) | 120 |

Demo, Workspace UI và test script đều nằm dưới các giới hạn này. Địa chỉ client
là connecting address. Chỉ khi address đó nằm trong `APISIX_TRUSTED_PROXY`
(một CIDR range), gateway mới đọc `X-Forwarded-For`, rồi lấy địa chỉ cuối cùng,
tức địa chỉ mà proxy đã thêm vào. Compose không tin cậy proxy nào và bỏ qua
header: request qua Workspace UI được tính theo address của UI container, nên
tất cả người dùng cùng chia một allowance, còn call trực tiếp đến gateway port
được tính theo address mà host client sử dụng để đến Docker network. Các giới
hạn này bảo vệ khỏi client chạy không kiểm soát thay vì áp dụng quota theo
người dùng. Trên Kubernetes, đặt range của load balancer
([Địa chỉ client của gateway](deploy-kubernetes.md#gateway-client-address)).

Một GraphQL request tối đa 256 KiB và 100 selection set (mỗi cặp `{ ... }`
bên ngoài string và argument được tính một lần), còn JSON-array (batch) body bị
từ chối; cả hai trả `400`. Text chứa ký tự NUL, trong variable hoặc dưới dạng
escape `\u0000` trong query, trả `422` với code `INVALID_CHARACTER` và `field`
(ví dụ `variables.object.item_description`): nếu không xử lý, Hasura có thể lưu
text bị cắt tại ký tự đó. Mutation gửi qua WebSocket không được kiểm tra.
Hasura CE 2.45 không có giới hạn depth hoặc node riêng: nó chấp nhận
`set_api_limits` nhưng không áp dụng. GraphQL subscription qua WebSocket không
được đếm. Số dòng bị giới hạn bởi argument `limit` mà client gửi, không phải
theo giới hạn tối đa của từng role.

Gateway bỏ cuộc khi không thể kết nối đến service trong 2 giây, nên service
đã dừng trả `502`, `503` hoặc `504` nhanh chóng và không retry request. Answer
có thể mất tối đa 20 giây trên `/v1/graphql`, 10 giây trên `/api/auth/*`, 60
giây trên `/api/cap/hr/*`, 120 giây trên `/api/cap/process/*` (upload và
command), và 480 giây trên `/api/cap/ai/*` (Assistant). Chỉ realm `dxos` được
forward: các realm khác, kể cả `master`, và admin console đều trả `404` trên
gateway. Answer trên `/api/*` và `/v1/graphql` mang
`X-Content-Type-Options: nosniff` và `Cache-Control: no-store`. Với cả bản cài
mới và bản cài đã tồn tại, startup job của Keycloak cũng bật lockout sau năm
lần nhập sai password cho realm `master`.

## Xây lại bản cài model đã tồn tại {#rebuilding-an-existing-model-installation}

Alembic deployment command kiểm tra legacy AI migration ledger và schema trước
khi tạo bất kỳ AI object nào. Nó từ chối Go AI database kèm một lỗi rõ ràng.
Hãy giữ bản cài gốc và recovery backup sẵn trong suốt quá trình chuyển đổi.

1. Xác định database, Compose project, private object bucket và deployment
   identity. Điều phối mọi rebuild với chủ bản cài.
2. Tạo một fresh named target. Giữ Core schema và migration ledger, application
   authority, private file metadata và byte của object gốc bằng quy trình
   restore đã rà soát của bản cài.
3. Chạy AI deployment trên fresh target. Với rebuild in-place, chuẩn bị quy trình
   riêng đã DBA-reviewed để chỉ retire legacy `cap_ai` schema và các
   `cap-ai` ledger entry sau khi tạo verified backup. Không startup hoặc
   installation command nào xóa chúng.
4. Xuất bản lại application package và đăng ký lại private original dưới chủ sở
   hữu hiện tại. Cấp lại document grant; nếu hosted prompt có thể được gửi,
   chủ ý bật các hosted knowledge switch cần thiết cho bound hosted model.
   UUID, citation và conversation AI cũ không còn resolve. Original được Core
   bảo vệ vẫn ở storage hiện có.
5. Kiểm tra health, ingestion, role access hiện tại và model admission trước
   khi định tuyến lưu lượng người dùng đến target.

[Hướng dẫn triển khai AI](../administer/ai-models.md) liệt kê bootstrap input.
[ADR 0011](../../adr/0011-python-intelligence-runtime.md) ghi quyền sở hữu
chuyển đổi và giới hạn triển khai parser.

## Kubernetes operator (cụm phát triển) {#kubernetes-operator-development-cluster}

Binary `dxos-controller` (`operator/cmd/dxos-controller`) chạy Operator như
Kubernetes controller cho tài nguyên `DXApplication` ở cluster scope
([ADR 0004](../../adr/0004-kubernetes-crd-operator.md)). Công cụ dòng lệnh
`dxos-operator` ở trên vẫn hoạt động mà không cần cluster.

1. Tạo cụm kind tạm thời với PostgreSQL, Hasura và Operator:

    ```bash
    GOBIN=$PWD/operator/bin go install sigs.k8s.io/kind@v0.33.0
    make -C operator kustomize
    scripts/k8s/dev-cluster.sh up
    ```

    Credential được tạo vào Secret (`dxos-platform-credentials`,
    `dxos-operator-config`). Dữ liệu nằm trong `emptyDir` và mất khi pod bị xóa.

2. Xuất bản application package thành resource và chờ đến khi sẵn sàng:

    ```bash
    go -C operator run ./cmd/dxos-operator export-crd ../apps/procurement \
      | kubectl --context kind-dxos-dev apply -f -
    kubectl --context kind-dxos-dev wait dxapplication/procurement --for=condition=Ready
    kubectl --context kind-dxos-dev get dxapplications
    ```

    Các capability package khai báo (procurement: cap-process, cap-hr, cap-work,
    cap-ai) phải được bật; `scripts/k8s/dev-cluster.sh demo` áp dụng package
    và minh họa sửa drift.

3. Đọc status condition: `Valid`, `SchemaInSync`, `PermissionsInSync`,
   `Published`, `Ready`, cùng `status.activeVersion`. Thay đổi schema bị chặn
   giữ nguyên phiên bản trước vẫn phục vụ. Khi xóa resource, grant bị thu hồi
   và dòng `core.apps` được đánh dấu `Removed`; domain table, dữ liệu và role
   được giữ lại. Resource có thể đặt `spec.interval` và `spec.suspend`, còn
   annotation `dxos.io/reconcileAt` yêu cầu reconcile ngay lập tức
   ([control plane](../../concepts/architecture/control-plane.md#kubernetes-controller)).
4. Xóa cụm bằng `scripts/k8s/dev-cluster.sh down`.

Với cụm khác, tạo Secret `dxos-operator-config` (key `DATABASE_URL`,
`HASURA_URL`, `HASURA_ADMIN_SECRET`) trong `dxos-operator-system`, rồi chạy
`make -C operator docker-build deploy IMG=<registry>/dxos-controller:<tag>`
(`docker-build` build image `dxos-controller` từ
`Dockerfile.controller`). Operator cần privileged database connection; không
bao giờ tái sử dụng runtime service credential.
