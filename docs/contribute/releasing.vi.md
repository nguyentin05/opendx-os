---
title: Phát hành
description: Cổng phát hành, artifact, container image và bằng chứng chấp nhận.
diataxis: how-to
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Chuẩn bị một bản phát hành

Chọn version, revision, target environment và các quy tắc PoF chính thức áp dụng.
Các kiểm tra hygiene của dự án hỗ trợ xác minh phát hành; chúng không chứng minh
điểm số thi đấu.

## 1. Chuẩn bị revision {#1-prepare-the-revision}

1. Chạy [xác minh](verification.md) cho revision phát hành, gồm toàn bộ
   [nhóm S01–S08](../reference/security/acceptance.md#eight-mandatory-acceptance-groups).
   Một kiểm tra bắt buộc được đánh dấu `NOT_RUN` sẽ ngăn kết luận sẵn sàng.
   Release workflow không lặp lại các kiểm tra này trên tag, vì vậy chỉ tạo tag
   cho revision đã ghi bằng chứng.
2. Hoàn tất `LICENSE`, `NOTICE`, `COPYRIGHT.txt`, `README.md`, `CHANGELOG.md`,
   `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, `Makefile`,
   `.env.example` và hướng dẫn cài đặt.
3. Kiểm tra inventory của bên thứ ba. Chạy
   `python3 scripts/third_party_notices.py --check`
   khi đã có Go module cache, `workspace-ui/node_modules` và môi trường Linux
   x86-64 CPython 3.12 AI runtime. Chuẩn bị môi trường bằng
   `(cd capabilities/ai && uv sync --locked --no-dev --no-editable --python 3.12)`.
   Công cụ tạo dùng runtime export của `uv.lock` và metadata wheel đã cài, còn
   `--check` so sánh các byte được tạo.
    - Nếu inventory lỗi thời, chạy lại không có `--check` và cập nhật các
      attribution trong `COPYRIGHT.txt` và `NOTICE` khi cần.
    - Rà từng mục `UNVERIFIED` trước khi phân phối artifact bị ảnh hưởng.
      Các mục đánh dấu `REVIEW NOTE (optional)` ghi lại kiểm tra phân loại hoặc
      attribution nhưng không phát hiện nghĩa vụ còn thiếu.

    Inventory dependency, attribution và tương thích license phải khớp với manifest,
    lockfile, Dockerfile và Compose files thực tế. Release workflow tạo CycloneDX
    SBOM ([bước 3](#3-tag-and-run-the-release-workflow)); kho không lưu trữ SBOM.

4. Xác nhận license. Code gốc của dự án dùng Apache-2.0; metadata của bên thứ ba
   tuân theo [quản lý mã nguồn](source-hygiene.md). Xác minh nội dung đầy đủ của
   Apache-2.0 trong `LICENSE`, mục đích cấp phép và attribution trong `NOTICE`,
   cùng inventory bên thứ ba có license được OSI chấp thuận trong
   `COPYRIGHT.txt`. Báo cáo mọi dependency có license chưa được xác minh.

### Rà soát license của image Python AI {#python-ai-image-license-review}

Công cụ tạo lưu bằng chứng rà soát phiên bản chính xác trong hằng số `REVIEWED`:
license, liên kết source distribution đã ghim (hoặc upstream tag), và, nếu wheel
không kèm text, URL upstream đã ghim cùng SHA-256 của byte được tái tạo trong
`THIRD_PARTY_LICENSES.txt`. Công cụ tải các text đó khi tạo vào cache ngoài Git,
từ chối khi hash không khớp và nhúng chúng, nên không license text nào được commit
ngoài `THIRD_PARTY_LICENSES.txt`. Rà lại bằng chứng này khi phiên bản thay đổi.

[Danh sách OSI](https://opensource.org/licenses) xác nhận MIT, BSD-2-Clause,
BSD-3-Clause, ISC, Apache-2.0, MPL-2.0 và LGPL-3.0 — các license của package đã
rà — đều được chấp thuận. Các điều khoản permissive cho phép phân phối cùng
OpenDX-OS dưới Apache-2.0 khi yêu cầu notice và attribution được đáp ứng.
MPL-2.0 vẫn chi phối các tệp được bao phủ, gồm bundle certificate certifi, và yêu
cầu người nhận nhận hoặc được nói cách lấy source được bao phủ. LGPL-3.0 vẫn
chi phối Psycopg. Một wheel có thể mang code và dữ liệu bổ sung theo các điều
khoản riêng biệt. Xem inventory theo từng phiên bản để biết phạm vi của mỗi kết
luận và mục chưa giải quyết.

`opendx-cap-ai` được công bố và attest giống mọi image khác. Hồ sơ theo từng
component ghi nghĩa vụ LGPL của thư viện native, phiên bản corresponding-source
chính xác và công thức build được giữ bên dưới và trong `COPYRIGHT.txt` (mục 6).
Đây là hồ sơ tuân thủ kỹ thuật, không phải ý kiến pháp lý.

| Component | Version and source | Shipped as |
| --- | --- | --- |
| Psycopg 3.3.9, Psycopg Binary 3.3.9, Psycopg Pool 3.3.3 | LGPL-3.0-only. libpq 18.6 từ https://ftp.postgresql.org/pub/source/v18.6/postgresql-18.6.tar.bz2 (sha256 555610c24d53e4316da5b7d3fc25c279d96856d5e0e23ee308c328c5fa881d9f) và OpenSSL 3.5.9 từ https://github.com/openssl/openssl/releases/download/openssl-3.5.9/openssl-3.5.9.tar.gz (sha256 603f5602e2eef00d77fbd429d34dcd5822bb301757a1bc9cdb24c670f1eb859a), được build theo [công thức upstream](https://github.com/psycopg/psycopg/blob/bced8a8993064a378d5ca852215d99f73f4c6cae/.github/workflows/packages-bin.yml) | Shared object riêng trong `psycopg_binary.libs/` (libpq, libssl, libcrypto), được tìm qua extension RPATH `$ORIGIN/../psycopg_binary.libs`; text GPL-3.0 và LGPL-3.0 đi kèm image |
| FFmpeg 9.0.2 trong OpenCV 5.1.0.95 | LGPL-2.1-or-later. Tag `n9.0.2` = commit 946fcce07b6dcd0331c8cc609192aeff5e1924f8, https://github.com/FFmpeg/FFmpeg/archive/refs/tags/n9.0.2.tar.gz (sha256 6e374ed621e48faa40639307dff48ba6fe574a509977956d2cce9669b7cc27e9); công thức build là `docker/manylinux_2_28/Dockerfile_x86_64` trong sdist OpenCV | Shared object riêng (libavcodec, libavformat, libavutil, libswscale, libswresample) trong `opencv_python_headless.libs/`, resolve qua `$ORIGIN` |
| GNU libiconv 1.18 trong lxml 6.1.3 | LGPL-2.1-or-later. https://ftp.gnu.org/gnu/libiconv/libiconv-1.18.tar.gz (sha256 3b08f5f4f9b4eb82f151a7040bfd6fe6c6fb922efe4b1659c66ea933276965e8), được liên kết tĩnh vào `etree.so` không có distribution patch bởi công thức wheel của lxml | Liên kết tĩnh vào `etree.so` (`_libiconv_version` hiện diện, không có object riêng). Người nhận có thể build lại `etree.so` từ các source này theo mục 6(a) của LGPL-2.1 |
| Runtime GCC 8.5.0 trong SciPy 1.18.1 và OpenCV 5.1.0.95 | libquadmath LGPL-2.1-or-later, libgfortran GPL-3.0-or-later WITH GCC-exception-3.1. Source RPM AlmaLinux 8.10 vault gcc-8.5.0-28.el8_10.alma.1 (sha256 c94dbbd2cd6d5d01a5a6822ea18f8ce34942c25a80e17b4682d547d5e652dbd0, SciPy) và gcc-8.5.0-30.el8_10.alma.1 (sha256 8b476b1cbfd2acb8096c39baa49f336065bbef0a4f2dbb7e5b0390705ac52f51, OpenCV), khớp SBOM của từng wheel | Shared object riêng trong `scipy.libs/` và `opencv_python_headless.libs/`, resolve qua `$ORIGIN`; một bản copy thay thế của object đó đã được `scipy.linalg` và `scipy.special` trong image build chấp nhận |

Mục 6 của `COPYRIGHT.txt` ghi lời đề nghị bằng văn bản cung cấp
corresponding source cho các thư viện này ít nhất ba năm.

## 2. Thảo release notes {#2-draft-the-release-notes}

`.github/workflows/release-drafter.yml` chạy trên mỗi push lên `main` và giữ một
draft release cho phiên bản semantic tiếp theo. `.github/release-drafter.yml`
tự gắn nhãn pull request dựa trên tiền tố conventional-commit title và gom chúng
thành các mục Added, Fixed, Security, Docs, Maintenance và Breaking. Một breaking
change dưới 1.0 tăng minor version; một feature tăng minor version; mọi thay đổi
còn lại tăng patch version.

Xác nhận draft chứa các thay đổi cho revision mà bạn đã xác minh. Draft tag là
`vX.Y.Z` sẽ dùng ở bước tiếp theo. Công cụ tự gắn nhãn đọc các label kho
`feature`, `fix`, `docs`, `maintenance`, `breaking` và `security`; trong fork
thiếu chúng, hãy tạo trước.

Giữ `CHANGELOG.md` khớp draft trước khi tạo tag: chuyển các mục dưới
`[Unreleased]` sang mục `## [X.Y.Z] - YYYY-MM-DD` mới, gom chúng theo các tiêu
đề Keep a Changelog (Added, Changed, Deprecated, Removed, Fixed, Security) và
cập nhật liên kết so sánh ở cuối tệp. GitHub release notes có thể chứa thêm chi
tiết; changelog là bản tóm tắt ở cấp kho.

## 3. Tạo tag và chạy release workflow {#3-tag-and-run-the-release-workflow}

Tạo annotated tag trên commit `main` đã xác minh và push:

```sh
git switch main
git pull --ff-only
git tag -a vX.Y.Z -m "vX.Y.Z"
git push origin vX.Y.Z
```

Chỉ owner của kho mới được tạo, di chuyển hoặc xóa tag: ruleset repository
“protect tags” bao phủ mọi ref `refs/tags/*` và chỉ cho phép tài khoản đó bypass.
Release workflow chỉ chạy khi tag push; workflow không có manual dispatch.
Workflow cũng từ chối run do tài khoản khác khởi chạy hoặc rerun.

`.github/workflows/release.yml` sau đó:

1. xác minh tag tồn tại, khớp `vX.Y.Z` và là ancestor của `main` (lightweight
   tag chỉ tạo cảnh báo);
2. đóng gói `dist/dxos-open-core-X.Y.Z.tar.gz` bằng `scripts/package_release.sh`,
   chạy `scripts/release/verify-archive.sh` để từ chối archive mang tài liệu
   chỉ dùng tại máy hoặc thiếu component mà installer cần, và ghi
   `dist/SHA256SUMS`; archive root cũng mang tệp `VERSION`, mà
   `scripts/install.sh` dùng để ghi stamp cho `dxos-operator` được build;
3. tạo `dist/opendx-os-X.Y.Z.cdx.json` bằng `anchore/sbom-action`;
4. attest tarball và SBOM bằng `actions/attest-build-provenance`;
5. tải asset lên draft release hiện có, hoặc tạo draft bằng `--generate-notes`
   khi chưa có release cho tag. Workflow không bao giờ công bố release.

Khi run thất bại, rerun từ trang Actions hoặc bằng
`gh run rerun <run-id> --failed`; rerun dùng lại cùng tag. Để phát hành bản sửa
lỗi, hãy tạo tag mới thay vì di chuyển tag hiện có.

## 4. Rà asset được tạo {#4-review-the-generated-assets}

Draft release phải chứa tarball, `SHA256SUMS`, CycloneDX SBOM và tệp
`.tar.gz.sha256` của packager. Xác minh checksum và build provenance trước khi
công bố:

```sh
gh release download vX.Y.Z --pattern 'dxos-open-core-*.tar.gz' \
  --pattern 'opendx-os-*.cdx.json' --pattern 'SHA256SUMS'
sha256sum -c SHA256SUMS
gh attestation verify dxos-open-core-X.Y.Z.tar.gz --repo nguyentin05/opendx-os
gh attestation verify opendx-os-X.Y.Z.cdx.json --repo nguyentin05/opendx-os
```

Workflow Images công bố `ghcr.io/nguyentin05/<image>` cho mỗi image được hỗ trợ
khi push `main` hoặc tag `v*`:

| Image | Build context | Dockerfile | Build argument |
| --- | --- | --- | --- |
| `opendx-operator` | `operator` | `operator/Dockerfile` | |
| `opendx-dxos-controller` | `operator` | `operator/Dockerfile.controller` | |
| `opendx-dxos-authz` | `capabilities` | `capabilities/Dockerfile` | `SERVICE=dxos-authz` |
| `opendx-cap-process` | `capabilities` | `capabilities/Dockerfile` | `SERVICE=cap-process` |
| `opendx-cap-hr` | `capabilities` | `capabilities/Dockerfile` | `SERVICE=cap-hr` |
| `opendx-cap-data` | `capabilities` | `capabilities/Dockerfile` | `SERVICE=cap-data` |
| `opendx-cap-ai` | `capabilities/ai` | `capabilities/ai/Dockerfile` | API, worker và Alembic dùng chung image này |
| `opendx-postgres` | `platform/postgres/image` | `platform/postgres/image/Dockerfile` | PostgreSQL 17 Alpine với pgvector và PGMQ; dịch vụ `postgres` mặc định |
| `opendx-workspace-ui` | `workspace-ui` | `workspace-ui/Dockerfile` | |

Tag push công bố tag `X.Y.Z` và `X.Y`; push `main` công bố tag `main` và
`sha-*`. Pull request build mọi image nhưng không bao giờ push. Xác minh provenance
của image bằng
`gh attestation verify oci://ghcr.io/nguyentin05/opendx-operator:X.Y.Z --repo nguyentin05/opendx-os`.

## 5. Kiểm tra và cài archive {#5-inspect-and-install-the-archive}

Giải nén archive vào một thư mục tạm mới, sau đó chạy
`scripts/install.sh <target-dir>` đã giải nén vào một target riêng. Không dựa vào
checkout gốc, hãy xác minh runtime và cấu hình mà target yêu cầu. Installer sao
chép một source scaffold và thử build; nó không chứng minh một production
deployment đã cấu hình đầy đủ. Ghi lại các giới hạn đó. Lưu bằng chứng trước,
rồi chỉ xóa các thư mục tạm mà lần chạy này tạo ra.

Giữ hợp đồng dự án, kiến trúc và tài liệu phát triển, gồm thiết kế dùng chung
và handoff tích hợp, trong bản phân phối. Từ một checkout, packager chỉ lấy các
tệp được Git theo dõi, nên secret tại máy như `.env`, virtualenv và build output
sẽ không được phân phối; `scripts/release/verify-archive.sh` từ chối mọi tệp
`.env` khác `.env.example`. Packager cũng loại trừ tài liệu tại máy của người dùng
(`.scratch/`, `.claude/`), hướng dẫn agent (`.agents/`, `AGENTS.md`,
`AGENTS.local.md`, `CLAUDE.md`) và workspace riêng `docs/superpowers/`. Không loại
bỏ một thư mục tài liệu chỉ vì tên của nó nghe như thiết kế hoặc tài liệu handoff.
Một mục `.gitattributes` `export-ignore` không chứng minh loại trừ khi dùng
packager khác, nên hãy kiểm tra archive do packager thực tế tạo ra. Sau khi thay
đổi artifact, đóng gói lại và xác minh checksum một lần nữa.

Kiểm tra nội dung archive và bản cài đặt, không chỉ source tree. Ghi rõ các quy
tắc còn thiếu, dependency chưa xác minh và kiểm tra không khả dụng; danh sách các
tệp dự kiến không phải bằng chứng tuân thủ.

## 6. Công bố {#6-publish}

Rà draft, notes, asset, checksum và attestation, rồi công bố trong GitHub UI hoặc
bằng `gh release edit vX.Y.Z --draft=false`. Xác nhận `CHANGELOG.md` đã có mục
phiên bản tương ứng. Công bố là một hành động riêng trong phạm vi được giao, trên
revision đã xác minh chính xác. Bàn giao artifact, checksum, provenance và bằng
chứng cùng bản phát hành.
