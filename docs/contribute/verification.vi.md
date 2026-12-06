---
title: Xác minh
description: Các runner có sẵn, bằng chứng và từ vựng trạng thái.
diataxis: how-to
status: active
last_reviewed: 2026-12-05
source_reviewed: 2026-12-05
---

# Xác minh và bằng chứng

Chọn các kiểm tra phù hợp với kết quả mong muốn và hành vi bị ảnh hưởng. Trước
khi sửa, hãy xác định hợp đồng cùng producer và consumer của nó. Sau khi sửa,
hãy kiểm tra phạm vi, tính nhất quán, cú pháp, liên kết và
[quản lý mã nguồn](source-hygiene.md). Với thay đổi code, dùng các kiểm tra hành
vi tập trung thay vì test lặp lại chính text triển khai.

| Công việc | Bằng chứng cần có |
| --- | --- |
| Thiết kế hoặc tài liệu | Hợp đồng và ví dụ nhất quán, tác động tới consumer, liên kết, kiểm tra parser/định dạng liên quan, kịch bản chấp nhận và các quyết định triển khai còn mở |
| Triển khai | Kiểm tra build/static liên quan, test hành vi, các [S01–S08](../reference/security/acceptance.md#eight-mandatory-acceptance-groups) bị ảnh hưởng và các kiểm tra tích hợp cần thiết |
| Phát hành | Kiểm tra triển khai, toàn bộ nhóm S01–S08, kiểm tra artifact và cài đặt từ archive ở revision phát hành |

Thay đổi tài liệu không yêu cầu build các dịch vụ trong tương lai. Một kiểm tra
triển khai bắt buộc nhưng không được chạy là một khoảng trống bằng chứng; việc
thiếu một kiểm tra phát hành bắt buộc sẽ ngăn kết luận đã sẵn sàng.

## Các runner có sẵn {#available-runners}

Chạy lệnh từ thư mục gốc của kho trừ khi có working directory cụ thể. Trước hết,
hãy kiểm tra `Makefile`, manifest của module và các điều kiện tiên quyết hiện tại.

| Check | Working directory | Command | Prerequisites and limits |
| --- | --- | --- | --- |
| Quản lý kho | Root | `make check-hygiene` | Python 3; metadata bắt buộc, header SPDX và encoding văn bản |
| Ranh giới Tier | Root | `make check-architecture` | Python 3; kiểm tra static rằng code runtime Tier 1 và Tier 2 không nêu tên ứng dụng Tier 3 |
| Hợp đồng static | Root | `python3 -m unittest discover -s tests -v` | Python 3 và PyYAML; kiểm tra source/fixture, không kiểm tra authorization trên cơ sở dữ liệu trực tiếp |
| Unit test Operator | `operator/` | `go test ./...` | Phiên bản/dependency Go từ `go.mod` |
| Unit test Capability | `capabilities/` | `go test ./...` | Phiên bản/dependency Go từ `go.mod` |
| Tích hợp Operator | `operator/` | `make test-integration` | `TEST_DATABASE_URL` trỏ tới cơ sở dữ liệu PostgreSQL 17 test dùng một lần; Hasura là fake chạy tại máy |
| Schema CRD của Operator | `operator/` | `make test-envtest` | Tải binary envtest (kube-apiserver, etcd) vào `operator/bin/` |
| Vòng đời controller của Operator | `operator/` | `make test-controller` | envtest và `TEST_DATABASE_URL`; Hasura là fake mô phỏng `export_metadata` |
| Operator trên cluster thực | Root | `scripts/k8s/dev-cluster.sh up` rồi `demo` | Docker, kubectl, kind; PostgreSQL và Hasura thực trong cluster kind dùng một lần; không có Keycloak, Kestra hoặc capability |
| Conformance Keycloak | Root | `python3 scripts/integration/keycloak_conformance.py` | Keycloak dùng một lần phục vụ `platform/keycloak/realm-export.json`; workflow khởi động bằng `docker run` |
| UI test và build | `workspace-ui/` | `npm test` rồi `npm run build` | Node/npm và dependency đã cài từ `package.json`/lockfile |
| Bộ suite khả dụng tổng hợp | Root | `make test` | Chạy các nhóm mà checkout hỗ trợ; bỏ qua UI khi thiếu `workspace-ui/node_modules/`, và thất bại thay vì bỏ qua khi `CI=true` |

`.github/workflows/k8s-integration.yml` chạy các kiểm tra envtest và kind ở trên:
`make -C operator test-envtest`, `test-controller` với PostgreSQL và
`scripts/k8s/dev-cluster.sh up`/`demo` trên một cluster kind dùng một lần.

Hãy kiểm tra test trước khi quy gán độ bao phủ S01–S08. Không có kết quả
`make test` hoặc assertion DDL static nào chứng minh hành vi PostgreSQL/Hasura trực
tiếp, concurrency, truyền sự kiện hoặc độ bao phủ chấp nhận đầy đủ. Xác minh tích
hợp phải nêu test, environment và hành vi quan sát được cho từng nhóm bị ảnh
hưởng. Bộ suite Python AI chạy riêng với module capability Go.

## Script test ngăn xếp {#stack-test-scripts}

Các script này kiểm tra một ngăn xếp Compose đang chạy (lớp platform stack của kế
hoạch test phát hành). Sau `docker compose up -d`, chạy chúng từ thư mục nơi bạn
đã khởi động ngăn xếp: checkout hoặc thư mục đã cài đặt. Chúng tìm ngăn xếp như
`docker compose` (`COMPOSE_PROJECT_NAME` và các cổng trong `.env`), đồng thời
biến được export trong shell có ưu tiên hơn `.env`; vì vậy hãy bỏ các export lỗi
thời như `POSTGRES_PORT` trước. Mỗi script cũng có thể kiểm tra bản cài đặt khác
qua các biến ở cột cuối.

`scripts/test-rag.sh source` cần một ngăn xếp được tạo riêng cho nó, vì script ghi
các fixture row và từ chối cơ sở dữ liệu có tên không chứa `test`. Khởi động trên
project Compose và volume mới:

```sh
scripts/init-env.sh
sed -i 's/^POSTGRES_DB=.*/POSTGRES_DB=dxos_test/' .env  # before the first start
echo COMPOSE_PROJECT_NAME=dxos-rag-test >> .env
sed -i 's/^RAG_APP_KNOWLEDGE_UPLOAD_ENABLED=.*/RAG_APP_KNOWLEDGE_UPLOAD_ENABLED=true/' .env
make ai-up
scripts/seed-demo.py seed
# Apply the procurement policy from the application knowledge guide.
scripts/test-rag.sh source
```

Đối với fixture ứng dụng, áp dụng
[chính sách knowledge ứng dụng mua sắm](../tasks/administer/application-knowledge.md)
với dependency `cap-ai` trước khi probe. Dùng fixture model hoặc để các slot mô
hình trống. Cổng source không yêu cầu lệnh gọi mô hình.

Nếu không có `TEST_DATABASE_URL`, script đăng nhập bằng `an.nguyen`, `binh.tran`
và `quan.tri` qua client tạm thời mà `seed-demo.py` dùng, cấp cho họ library role
và chạy probe trong một container trên network của ngăn xếp; container này cài
Python và `websocket-client` từ Alpine package mirror.

| Script | What it checks | Inputs for the Compose stack | Inputs for another installation |
| --- | --- | --- | --- |
| `scripts/test-compose.sh` | Dịch vụ healthy, runtime role login, ứng dụng Ready, HTTP entry point | `.env`; `WAIT_SECONDS` (mặc định 300) | Chỉ Compose |
| `scripts/test-identity.sh` | OIDC discovery; gateway từ chối spoofed identity header | `KEYCLOAK_PORT` (hoặc `OIDC_ISSUER_URL`) và `APISIX_GATEWAY_PORT` từ `.env` | `OIDC_ISSUER_URL`, `APISIX_URL` |
| `scripts/test-platform.sh` | Assertion schema nền tảng và SQL contract trên cơ sở dữ liệu trống | None: script tạo một scratch database `contract_test_<pid>` trong PostgreSQL của ngăn xếp rồi xóa khi thoát | `TEST_DATABASE_URL`, một cơ sở dữ liệu PostgreSQL 17 trống dùng một lần mà login có thể tạo schema; cần `psql` |
| `scripts/test-supporting-services.sh` | S3 phản hồi `AccessDenied`, Kestra API `401`, ClamAV `PONG` | None: probe từ container trên network của ngăn xếp (S3 và ClamAV không được công bố), container cài Python từ Alpine package mirror | `S3_ENDPOINT`, `CLAMAV_ADDRESS` (`host:port`) và `KESTRA_URL` (Kestra API URL); Python 3 |
| `scripts/test-rag.sh source` | Bản gốc cá nhân và của ứng dụng, cô lập attachment và metadata, grant và subscription bị thu hồi, private storage, scanner | Ngăn xếp được chuẩn bị ở trên. Để `TEST_DATABASE_URL` trống | `TEST_DATABASE_URL` (tên chứa `test`) và các biến `RAG_TEST_*` trong [acceptance](../reference/security/acceptance.md#native-private-source-qualification); Python 3 có `websocket-client`, `psql` 17 |

## Tích hợp liên tục {#continuous-integration}

`.github/workflows/ci.yml` chạy trên pull request và push lên `main`. Mỗi tên job
bên dưới là tên check cần yêu cầu trong branch protection. Workflow không có
filter `paths`: một required check bị filter vẫn ở trạng thái pending và chặn
pull request. Các Go job đọc phiên bản Go từ `go.mod` của từng module.

| Job | What it runs | Services | Reproduce locally |
| --- | --- | --- | --- |
| `hygiene` | `make check-hygiene` | none | `make check-hygiene` |
| `architecture` | `make check-architecture` | none | `make check-architecture` |
| `backend (operator)`, `backend (capabilities)` | `go vet ./...`, `go test -race -count=1 -covermode=atomic ./...` với coverage ghi vào `$RUNNER_TEMP`, rồi `CGO_ENABLED=0 go build ./...` | none | `cd <module> && go vet ./... && go test -race -count=1 ./... && CGO_ENABLED=0 go build ./...` |
| `lint (operator)`, `lint (capabilities)` | golangci-lint v2.15.0 với `.golangci.yml` ở root (errcheck, govet, ineffassign, staticcheck, unused) trên toàn module | none | `cd <module> && golangci-lint run --config ../.golangci.yml` |
| `unit-test` | `python3 -m unittest discover -s tests -p 'test_*.py' -v` | none | `python3 -m pip install pyyaml && python3 -m unittest discover -s tests -p 'test_*.py' -v` |
| `ui` | `npm ci`, `npm test`, `npm run build` trong `workspace-ui/` | none | `cd workspace-ui && npm ci && npm test && npm run build` |
| `integration` | `scripts/test-platform.sh`; `TestBackupRestoreDatabase` với PostgreSQL 17 client từ PostgreSQL apt repository, thất bại nếu bị bỏ qua; `go test -tags=integration -p 1 -count=1 ./...` trong cả hai module, rồi chạy lại cùng cặp trên một server | `pgvector/pgvector:pg17`, superuser login, tên database chứa `test`, passwordless host auth cho test role | xem bên dưới |
| `ai` | Locked Python dependency, Ruff và bộ suite AI tập trung | PostgreSQL dùng một lần với PGMQ và pgvector, Docling và Tesseract | `make test-ai` |

Các Go job công bố tổng coverage trong job summary. Mọi job chạy một suite cũng
chạy `.github/actions/assert-clean-tree`, job này thất bại nếu suite sửa tệp
tracked hoặc untracked.

Các workflow khác bao phủ dịch vụ ngoài và quét bảo mật:

| Workflow | What it verifies |
| --- | --- |
| `keycloak-conformance.yml` | Nhập realm được phân phối vào Keycloak dùng một lần và kiểm tra discovery, JWKS, audience mapper `dxos-runtime`, token claim từ `dxos-portal` và từ chối sai mật khẩu |
| `ai-live.yml` | Chạy Model Gateway thật (LiteLLM client thật, destination guard và ledger PostgreSQL) tới một mô hình Ollama thật, với proxy chèn 500/503, timeout và reset, rồi kiểm tra số lần retry trên đường truyền và trạng thái ledger |
| `release-gate.yml` | Test phủ định cho archive gate, sau đó đóng gói archive thật, xác minh archive và kiểm tra checksum cùng script cài đặt |
| `security.yml` | Quét `fs` và `config` bằng Trivy, thất bại khi có HIGH hoặc CRITICAL (các finding được chấp nhận được liệt kê kèm lý do trong `.trivyignore.yaml`), gitleaks và govulncheck cho cả hai Go module, thất bại khi có lỗ hổng reachable |
| `images.yml` | Quét Trivy mọi image được build trước khi push ([images and release](#images-and-release)) |
| `codeql.yml` | Phân tích CodeQL cho code Go, JavaScript/TypeScript và Python |

Các integration test tạo và xóa một database cho mỗi test, nên login phải là
superuser, URL phải đặt tên database chứa `test` (harness từ chối tên khác) và
package phải chạy với `-p 1` vì các role PostgreSQL là cluster-global. Các test
knowledge và model đăng nhập bằng runtime role do test tạo, các role này không
có mật khẩu, nên server dùng một lần chấp nhận kết nối host không mật khẩu.
Tái tạo job bằng server dùng một lần:

```sh
docker run -d --name ci-pg -e POSTGRES_USER=postgres \
  -e POSTGRES_PASSWORD=ci-local -e POSTGRES_DB=postgres_test \
  -e POSTGRES_HOST_AUTH_METHOD=trust \
  -p 5432:5432 pgvector/pgvector:pg17
export TEST_DATABASE_URL='postgres://postgres:ci-local@localhost:5432/postgres_test?sslmode=disable'
# The job's provisioning step: platform schemas, then the cluster runtime roles.
scripts/ci/provision-test-db.sh
(cd operator && go test -tags=integration -p 1 -count=1 ./...)
(cd capabilities && go test -tags=integration -p 1 -count=1 ./...)
# Needs pg_dump, pg_restore and psql 17 first on PATH.
python3 -m unittest tests.operations.test_installation.TestBackupRestoreDatabase -v
```

Chạy `actionlint .github/workflows/*.yml` sau khi sửa workflow; lệnh kiểm tra cú
pháp, expression và quyền được khai báo. Một `make test` tại máy không phải bằng
chứng CI: các job `backend` bổ sung race detector, còn các job `integration` và
`ai` cần environment riêng.

## Image và phát hành {#images-and-release}

`.github/workflows/images.yml` build nine image target trong
[phát hành](releasing.md#4-review-the-generated-assets). Mỗi image được quét bằng
Trivy trước khi có bất kỳ push nào, và job thất bại khi gặp một finding HIGH hoặc
CRITICAL có phiên bản đã vá (`.trivyignore.yaml` được áp dụng). Pull request build
và quét nhưng không push; push lên `main` và tag `v*` công bố lên
`ghcr.io/nguyentin05/<image>` và attest digest của image.
`.github/workflows/release.yml` chỉ chạy khi một tag `v*` được push. Workflow từ
chối tag không phải tổ tiên của `main`, cảnh báo khi tag là lightweight, đóng
gói source tree, chạy archive gate, tạo CycloneDX SBOM và `SHA256SUMS`, attest cả
hai và đính kèm asset vào một release. Workflow không bao giờ công bố release.

Tái tạo các phần tại máy:

```sh
actionlint .github/workflows/*.yml
scripts/package_release.sh 0.2.0-local
scripts/release/verify-archive.sh dist/dxos-open-core-0.2.0-local.tar.gz
scripts/release/test-verify-archive.sh
docker buildx build --platform linux/amd64 -f capabilities/ai/Dockerfile \
  --build-context legal=. -t opendx-cap-ai:local capabilities/ai
docker buildx build --platform linux/amd64 -f workspace-ui/Dockerfile \
  --build-context legal=. -t opendx-workspace-ui:local workspace-ui
```

Dispatch workflow image, push tag cho workflow phát hành và xác minh một artifact
đã tải xuống:

```sh
gh workflow run images.yml
gh attestation verify dxos-open-core-X.Y.Z.tar.gz --repo nguyentin05/opendx-os
gh attestation verify oci://ghcr.io/nguyentin05/opendx-operator:X.Y.Z --repo nguyentin05/opendx-os
```

Một image build tại máy chỉ chứng minh Dockerfile target có thể resolve; nó không
chứng minh registry push, attestation, SBOM hoặc release upload. Hãy rà asset của
bản draft release trước khi công bố.

## Rà soát kiến trúc {#architecture-review}

Một lần rà soát kiến trúc kiểm tra ranh giới Tier trong
[Kiến trúc](../concepts/architecture/index.md) đối chiếu với hệ thống đang chạy:

- Thêm một ứng dụng ngoài ba ứng dụng mẫu mà không sửa Core.
- Giữ runtime phục vụ khi Operator dừng.
- Tắt một capability và xác nhận chỉ tính năng của nó dừng.
- Reconcile các ứng dụng dùng chung tài nguyên.
- Tìm dependency vòng và domain logic trong code dùng chung.

Mỗi finding được báo cáo kèm vị trí, kịch bản thất bại, tác động và hướng sửa,
như mô tả tại [Ghi lại kết quả](#recording-results).

## Ghi lại kết quả {#recording-results}

Ghi phạm vi, lệnh hoặc hành động rà soát, working directory, revision/artifact
và kết quả. Dùng các trạng thái sau:

- **PASS:** đã thực thi và có bằng chứng thành công.
- **FAIL:** đã thực thi với một lỗi quan sát được; ghi kèm thông tin lỗi.
- **NOT_RUN:** áp dụng được nhưng chưa thực thi; ghi lý do hoặc điều kiện tiên quyết.
- **NOT_APPLICABLE:** ngoài phạm vi; giải thích lý do.

Sau một thay đổi liên quan, chạy lại các kiểm tra bị ảnh hưởng. Giữ rõ ràng sự
khác biệt giữa bằng chứng static và hành vi runtime. Một hand-off hoặc PR mô tả
thay đổi và lý do, các consumer bị ảnh hưởng, kết quả, khoảng trống còn lại và
các quyết định còn mở. Finding trong quá trình rà soát gồm vị trí, kịch bản
thất bại, tác động và hướng sửa; phân biệt lỗi hợp đồng và yêu cầu chưa được
triển khai.

Bộ suite Python AI dùng `make test-ai` với PostgreSQL dùng một lần, PGMQ,
Docling và fake model provider. Chạy synthetic provider probe cho mỗi protocol
đã triển khai mà bạn cần. Cổng source của Core vẫn là
`scripts/test-rag.sh source`; xem [script test ngăn xếp](#stack-test-scripts).
