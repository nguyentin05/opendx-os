---
title: Xác minh
description: Các runner hiện có, bằng chứng xác minh và quy ước về trạng thái.
diataxis: how-to
audience: [platform-developer]
status: active
owner: platform
last_reviewed: 2026-11-23
---

# Xác minh và bằng chứng

Lựa chọn các bước kiểm tra phù hợp với đầu ra được yêu cầu và hành vi chịu ảnh hưởng. Xác định đặc tả hợp đồng cùng các thành phần tạo ra và sử dụng hợp đồng đó trước khi chỉnh sửa; sau khi chỉnh sửa, kiểm tra phạm vi, tính nhất quán, cú pháp, liên kết và [chất lượng mã nguồn](source-hygiene.vi.md). Đối với các thay đổi mã nguồn, hãy sử dụng những bước kiểm tra hành vi tập trung thay vì các bài kiểm thử chỉ lặp lại nội dung triển khai.

| Công việc | Bằng chứng cần có |
| --- | --- |
| Thiết kế hoặc tài liệu | Đặc tả hợp đồng và ví dụ nhất quán, tác động đến các thành phần sử dụng, liên kết, các bước kiểm tra parser/định dạng có liên quan, kịch bản nghiệm thu và các quyết định triển khai còn bỏ ngỏ |
| Triển khai | Các bước kiểm tra build/tĩnh có liên quan, kiểm thử hành vi, các nhóm [S01–S08](../reference/security/acceptance.vi.md#tám-nhóm-kịch-bản-nghiệm-thu-bắt-buộc) chịu ảnh hưởng và các bước kiểm tra tích hợp cần thiết |
| Phát hành | Các bước kiểm tra triển khai, đầy đủ các nhóm S01–S08, kiểm tra artifact và cài đặt từ archive tại revision phát hành |

Một thay đổi tài liệu không yêu cầu build các dịch vụ chưa được triển khai. Một bước kiểm tra triển khai bắt buộc nhưng chưa được chạy là một thiếu sót về bằng chứng; việc thiếu một bước kiểm tra phát hành bắt buộc sẽ khiến không thể kết luận về mức độ sẵn sàng.

## Các runner hiện có

Chạy lệnh từ thư mục gốc của repository, trừ khi có chỉ định thư mục làm việc khác. Trước tiên, hãy kiểm tra `Makefile` hiện tại, các manifest của module và những điều kiện tiên quyết.

| Kiểm tra | Thư mục làm việc | Lệnh | Điều kiện tiên quyết và giới hạn |
| --- | --- | --- | --- |
| Chất lượng mã nguồn của repository | Root | `make check-hygiene` | Python 3; kiểm tra các tệp metadata bắt buộc, SPDX header và mã hóa văn bản |
| Ranh giới giữa các tầng | Root | `make check-architecture` | Python 3; kiểm tra tĩnh để bảo đảm mã runtime của Tier 1 và Tier 2 không tham chiếu đến các ứng dụng Tier 3 |
| Đặc tả hợp đồng tĩnh | Root | `python3 -m unittest discover -s tests -v` | Python 3 và PyYAML; kiểm tra source/fixture, không kiểm tra phân quyền trên cơ sở dữ liệu đang hoạt động |
| Kiểm thử đơn vị Operator | `operator/` | `go test ./...` | Phiên bản Go và các dependency được khai báo trong `go.mod` |
| Kiểm thử đơn vị Capability | `capabilities/` | `go test ./...` | Phiên bản Go và các dependency được khai báo trong `go.mod` |
| Kiểm thử tích hợp Operator | `operator/` | `make test-integration` | `TEST_DATABASE_URL` trỏ đến một cơ sở dữ liệu kiểm thử PostgreSQL 17 có thể hủy bỏ; Hasura được thay bằng một fake cục bộ |
| Kiểm tra schema CRD của Operator | `operator/` | `make test-envtest` | Tải các binary envtest (`kube-apiserver`, `etcd`) vào `operator/bin/` |
| Vòng đời controller của Operator | `operator/` | `make test-controller` | Cần envtest và `TEST_DATABASE_URL`; Hasura được thay bằng fake mô phỏng `export_metadata` |
| Operator trên cluster thực | Root | `scripts/k8s/dev-cluster.sh up` rồi `demo` | Docker, kubectl, kind; PostgreSQL và Hasura thực trong một kind cluster có thể hủy bỏ; không bao gồm Keycloak, Kestra hoặc các capability |
| Kiểm tra tính tuân thủ của Keycloak | Root | `python3 scripts/integration/keycloak_conformance.py` | Một Keycloak có thể hủy bỏ, phục vụ `platform/keycloak/realm-export.json`; workflow khởi chạy dịch vụ này bằng `docker run` |
| Kiểm thử và build UI | `workspace-ui/` | `npm test` rồi `npm run build` | Node/npm và các dependency được cài đặt theo `package.json`/lockfile |
| Các bộ kiểm thử hiện có kết hợp | Root | `make test` | Chạy các nhóm được hỗ trợ bởi checkout hiện tại; bỏ qua UI khi thiếu `workspace-ui/node_modules/`, nhưng sẽ báo lỗi nếu `CI=true` |

`.github/workflows/k8s-integration.yml` chạy các bước kiểm tra envtest và kind nêu trên: `make -C operator test-envtest`, `test-controller` với PostgreSQL và `scripts/k8s/dev-cluster.sh up`/`demo` trên một kind cluster có thể hủy bỏ.

Kiểm tra các bài test trước khi xác định phạm vi bao phủ S01–S08. Kết quả `make test` cũng như các assertion DDL tĩnh đều không chứng minh được hành vi thực tế của PostgreSQL/Hasura, tính đồng thời, việc phân phối sự kiện hoặc mức độ bao phủ nghiệm thu đầy đủ. Việc xác minh tích hợp phải xác định bài kiểm thử, môi trường và hành vi quan sát được đối với từng nhóm chịu ảnh hưởng. Bộ kiểm thử Python AI được chạy riêng, không thuộc module Go capability.

## Tích hợp liên tục

`.github/workflows/ci.yml` chạy trên các pull request và các lần push lên `main`. Tên của từng job bên dưới chính là tên check cần thiết lập trong branch protection. Workflow không có bộ lọc `paths`: một check bắt buộc nhưng bị lọc sẽ luôn ở trạng thái pending và chặn pull request. Các job Go đọc phiên bản từ `go.mod` và thiết lập `GOTOOLCHAIN=local`, vì vậy việc nâng cấp toolchain sẽ gây lỗi thay vì âm thầm tải xuống một bản Go khác.

| Job | Nội dung thực thi | Dịch vụ | Cách chạy lại cục bộ |
| --- | --- | --- | --- |
| `hygiene` | `make check-hygiene` | Không có | `make check-hygiene` |
| `architecture` | `make check-architecture` | Không có | `make check-architecture` |
| `backend (operator)`, `backend (capabilities)` | `go vet ./...`, `go test -race -count=1 -covermode=atomic ./...` với coverage được ghi vào `$RUNNER_TEMP`, sau đó chạy `CGO_ENABLED=0 go build ./...` | Không có | `cd <module> && go vet ./... && go test -race -count=1 ./... && CGO_ENABLED=0 go build ./...` |
| `lint (operator)`, `lint (capabilities)` | golangci-lint v2.15.0 với cấu hình `.golangci.yml` ở root (errcheck, govet, ineffassign, staticcheck, unused) trên toàn bộ module | Không có | `cd <module> && golangci-lint run --config ../.golangci.yml` |
| `unit-test` | `python3 -m unittest discover -s tests -p 'test_*.py' -v` | Không có | `python3 -m pip install pyyaml && python3 -m unittest discover -s tests -p 'test_*.py' -v` |
| `ui` | `npm ci`, `npm test`, `npm run build` trong `workspace-ui/` | Không có | `cd workspace-ui && npm ci && npm test && npm run build` |
| `integration` | `go test -tags=integration -p 1 -count=1 ./...` trong cả hai module, sau đó chạy lại cùng cặp lệnh trên với một server duy nhất | `pgvector/pgvector:pg17`, tài khoản superuser, tên cơ sở dữ liệu có chứa `test`, xác thực không cần mật khẩu từ host dành cho các test role | Xem bên dưới |
| `ai` | Các dependency Python được khóa phiên bản, Ruff và bộ kiểm thử AI tập trung | PostgreSQL có thể hủy bỏ, tích hợp PGMQ và pgvector, Docling và Tesseract | `make test-ai` |

Các job Go công bố tổng coverage trong phần tóm tắt của job. Mỗi job chạy một bộ kiểm thử cũng thực thi `.github/actions/assert-clean-tree`, bước này sẽ báo lỗi nếu bộ kiểm thử làm thay đổi các tệp được theo dõi hoặc chưa được theo dõi.

Các workflow khác kiểm tra những dịch vụ bên ngoài và thực hiện quét bảo mật:

| Workflow | Nội dung xác minh |
| --- | --- |
| `keycloak-conformance.yml` | Import realm được cung cấp vào một Keycloak có thể hủy bỏ và kiểm tra discovery, JWKS, audience mapper `dxos-runtime`, các token claim từ `dxos-portal` và việc từ chối mật khẩu không chính xác |
| `release-gate.yml` | Kiểm thử âm tính đối với archive gate, sau đó đóng gói một archive thực, xác minh archive, kiểm tra checksum và install script |
| `security.yml` | Quét Trivy `fs` và `config`, báo lỗi khi phát hiện vấn đề mức HIGH hoặc CRITICAL (các phát hiện được chấp nhận được liệt kê kèm lý do trong `.trivyignore.yaml`), gitleaks và govulncheck cho cả hai Go module; govulncheck báo lỗi khi có lỗ hổng có thể bị khai thác |
| `images.yml` | Quét Trivy đối với mọi image được build trước khi push ([images và phát hành](#images-và-phát-hành)) |
| `codeql.yml` | Phân tích CodeQL đối với mã Go, JavaScript/TypeScript và Python |

Các bài kiểm thử tích hợp tạo và xóa một cơ sở dữ liệu cho mỗi bài kiểm thử, vì vậy tài khoản đăng nhập phải là superuser, URL phải chỉ đến một cơ sở dữ liệu có tên chứa `test` (test harness sẽ từ chối các tên khác), và các package phải chạy với `-p 1` vì PostgreSQL quản lý role ở phạm vi toàn cluster. Các bài kiểm thử Knowledge và model đăng nhập bằng những runtime role mà chúng tạo ra; các role này không có mật khẩu, vì vậy server có thể hủy bỏ phải chấp nhận kết nối từ host không cần mật khẩu. Có thể chạy lại job bằng một server có thể hủy bỏ:

```sh
docker run -d --name ci-pg -e POSTGRES_USER=postgres \
  -e POSTGRES_PASSWORD=ci-local -e POSTGRES_DB=postgres_test \
  -e POSTGRES_HOST_AUTH_METHOD=trust \
  -p 5432:5432 pgvector/pgvector:pg17
export TEST_DATABASE_URL='postgres://postgres:ci-local@localhost:5432/postgres_test?sslmode=disable'
# Bước cấp phát cấu hình của job: các schema của platform, sau đó là các runtime role ở cấp cluster.
scripts/ci/provision-test-db.sh
(cd operator && go test -tags=integration -p 1 -count=1 ./...)
(cd capabilities && go test -tags=integration -p 1 -count=1 ./...)
```

Chạy `actionlint .github/workflows/*.yml` sau khi chỉnh sửa workflow; công cụ này kiểm tra cú pháp, biểu thức và các quyền đã khai báo. Kết quả `make test` cục bộ không phải là bằng chứng CI: job `go` bổ sung race detector, còn các job `integration` và `parser` cần môi trường riêng.

## Images và phát hành

`.github/workflows/images.yml` build chín image target trong [phát hành](releasing.vi.md#3-tạo-tag-và-chạy-workflow-phát-hành). Mỗi image được quét bằng Trivy trước khi có bất kỳ thao tác push nào; job sẽ báo lỗi nếu phát hiện vấn đề mức HIGH hoặc CRITICAL đã có phiên bản khắc phục (các ngoại lệ trong `.trivyignore.yaml` được áp dụng). Pull request sẽ build và quét mà không push; các lần push lên `main` và các tag `v*` sẽ publish lên `ghcr.io/nguyentin05/<image>` và tạo attestation cho image digest.

`.github/workflows/release.yml` chỉ chạy khi có tag `v*` được push. Workflow từ chối tag không phải là tổ tiên của `main`, cảnh báo khi tag là lightweight, đóng gói source tree, chạy archive gate, tạo SBOM theo định dạng CycloneDX và `SHA256SUMS`, tạo attestation cho cả hai, rồi đính kèm các artifact vào một bản phát hành. Workflow không bao giờ tự publish bản phát hành.

Chạy lại các bước cục bộ:

```sh
actionlint .github/workflows/*.yml
scripts/package_release.sh 0.2.0-local
scripts/release/verify-archive.sh dist/dxos-open-core-0.2.0-local.tar.gz
scripts/release/test-verify-archive.sh
docker buildx build --platform linux/amd64 -f capabilities/Dockerfile \
  --build-context legal=. --build-arg SERVICE=cap-ai -t opendx-cap-ai:local capabilities
docker buildx build --platform linux/amd64 -f workspace-ui/Dockerfile \
  --build-context legal=. -t opendx-workspace-ui:local workspace-ui
```

Kích hoạt image workflow, push một tag để chạy release workflow và xác minh artifact đã tải xuống:

```sh
gh workflow run images.yml
gh attestation verify dxos-open-core-X.Y.Z.tar.gz --repo nguyentin05/opendx-os
gh attestation verify oci://ghcr.io/nguyentin05/opendx-operator:X.Y.Z --repo nguyentin05/opendx-os
```

Build image cục bộ chứng minh Dockerfile target có thể được phân giải; điều đó không chứng minh thao tác push lên registry, attestation, SBOM hoặc tải artifact lên bản phát hành đã thành công. Hãy xem xét các artifact của bản phát hành ở trạng thái draft trước khi publish.

## Ghi nhận kết quả

Ghi lại phạm vi, lệnh hoặc thao tác review, thư mục làm việc, revision/artifact và kết quả. Sử dụng các trạng thái sau:

- **PASS:** Đã thực thi và có bằng chứng thành công.
- **FAIL:** Đã thực thi và ghi nhận lỗi; cần nêu rõ lỗi.
- **NOT_RUN:** Bước kiểm tra có áp dụng nhưng chưa được thực thi; cần nêu lý do hoặc điều kiện tiên quyết còn thiếu.
- **NOT_APPLICABLE:** Không thuộc phạm vi; cần giải thích lý do.

Sau một thay đổi có liên quan, hãy chạy lại các bước kiểm tra chịu ảnh hưởng. Duy trì sự phân biệt giữa bằng chứng tĩnh và hành vi runtime. Nội dung bàn giao hoặc PR cần mô tả thay đổi và lý do, các thành phần sử dụng chịu ảnh hưởng, kết quả, những thiếu sót còn tồn tại và các quyết định chưa được đưa ra. Các phát hiện trong quá trình review cần nêu vị trí, kịch bản gây lỗi, tác động và hướng khắc phục; đồng thời phân biệt lỗi trong đặc tả hợp đồng với các yêu cầu chưa được triển khai.

Bộ kiểm thử Python AI sử dụng `make test-ai` cùng PostgreSQL có thể hủy bỏ, PGMQ, Docling và một model provider giả lập. Hãy chạy một probe với provider tổng hợp cho từng protocol được triển khai cần kiểm tra. Source gate của Core vẫn là `scripts/test-rag.sh source` với các điều kiện tiên quyết yêu cầu môi trường thực.
