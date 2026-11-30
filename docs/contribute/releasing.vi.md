---
title: Phát hành
description: Các điều kiện phát hành, artifact, container image và bằng chứng nghiệm thu.
diataxis: how-to
audience: [platform-developer]
status: active
owner: platform
last_reviewed: 2026-11-23
---

# Chuẩn bị phát hành

Chọn phiên bản, revision, môi trường đích và các quy tắc PoF chính thức áp dụng. Các bước kiểm tra chất lượng mã nguồn của dự án hỗ trợ việc xác minh trước khi phát hành; chúng không xác định điểm số của cuộc thi.

## 1. Chuẩn bị revision

1. Chạy [xác minh](verification.vi.md) cho revision dự kiến phát hành, bao gồm tất cả [các nhóm S01–S08](../reference/security/acceptance.vi.md#tám-nhóm-kịch-bản-nghiệm-thu-bắt-buộc). Một bước kiểm tra bắt buộc có trạng thái `NOT_RUN` sẽ khiến không thể đưa ra kết luận về mức độ sẵn sàng. Workflow phát hành không chạy lại các bước kiểm tra này trên tag, vì vậy chỉ tạo tag cho revision đã có bằng chứng xác minh được ghi nhận.
2. Hoàn thiện các tệp `LICENSE`, `NOTICE`, `COPYRIGHT.txt`, `README.md`, `CHANGELOG.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, `Makefile`, `.env.example` và hướng dẫn cài đặt. Chạy lệnh `python3 scripts/third_party_notices.py --check` khi Go module cache, `workspace-ui/node_modules` và môi trường runtime AI CPython 3.12 trên Linux x86-64 đã sẵn sàng. Chuẩn bị môi trường đó bằng lệnh `(cd capabilities/ai && uv sync --locked --no-dev --no-editable --python 3.12)`. Trình tạo sử dụng dữ liệu xuất runtime từ `uv.lock` và metadata của các wheel đã cài đặt. Nếu danh mục đã lỗi thời, hãy chạy lại lệnh mà không có `--check` và cập nhật thông tin ghi nhận quyền tác giả trong `COPYRIGHT.txt` và `NOTICE` khi cần. Xem xét mọi mục `UNVERIFIED` trước khi phân phối artifact liên quan. Các mục được đánh dấu `REVIEW NOTE (optional)` ghi nhận những bước kiểm tra phân loại hoặc ghi nhận quyền tác giả mà không phát hiện nghĩa vụ nào còn thiếu. Tùy chọn `--check` so sánh các byte được tạo ra. Danh mục dependency, thông tin ghi nhận quyền tác giả và tính tương thích của giấy phép phải khớp với các manifest, lockfile, Dockerfile và tệp Compose thực tế. CycloneDX SBOM được tạo bởi workflow phát hành (bước 3), không được lưu trong repository.

   Mã nguồn gốc của dự án sử dụng giấy phép Apache-2.0; metadata của bên thứ ba tuân theo [hướng dẫn duy trì chất lượng mã nguồn](source-hygiene.vi.md).

   Xác minh toàn bộ nội dung giấy phép Apache-2.0 trong `LICENSE`, mục đích cấp phép và thông tin ghi nhận quyền tác giả trong `NOTICE`, cũng như danh mục thành phần bên thứ ba có giấy phép được OSI phê duyệt trong `COPYRIGHT.txt`; báo cáo mọi dependency có giấy phép chưa được xác minh.

### Rà soát giấy phép của Python AI image

Trình tạo lưu bằng chứng rà soát theo đúng phiên bản trong hằng số `REVIEWED`: giấy phép, liên kết đến source distribution (hoặc upstream tag) đã được ghim phiên bản và, trong trường hợp wheel không chứa văn bản giấy phép, URL upstream đã được ghim phiên bản cùng mã SHA-256 của các byte được tái tạo trong `THIRD_PARTY_LICENSES.txt`. Trình tạo tải các văn bản đó tại thời điểm tạo vào bộ nhớ đệm bên ngoài Git, từ chối khi mã hash không khớp và nhúng chúng vào kết quả, do đó không có văn bản giấy phép nào được commit bên ngoài `THIRD_PARTY_LICENSES.txt`. Hãy rà soát lại các bằng chứng này khi phiên bản thay đổi.

[Danh sách OSI](https://opensource.org/licenses) xác nhận các giấy phép MIT, BSD-2-Clause, BSD-3-Clause, ISC, Apache-2.0, MPL-2.0 và LGPL-3.0 được các gói đã rà soát sử dụng đều được phê duyệt. Các điều khoản cấp phép linh hoạt cho phép phân phối các gói này cùng OpenDX-OS theo giấy phép Apache-2.0, với điều kiện đáp ứng các yêu cầu về thông báo và ghi nhận quyền tác giả. MPL-2.0 vẫn áp dụng cho các tệp thuộc phạm vi điều chỉnh, bao gồm bộ chứng chỉ của certifi, đồng thời yêu cầu người nhận được cung cấp mã nguồn thuộc phạm vi điều chỉnh hoặc được hướng dẫn cách lấy mã nguồn đó. LGPL-3.0 vẫn áp dụng cho Psycopg. Một wheel có thể chứa thêm mã và dữ liệu chịu các điều khoản riêng. Xem danh mục theo từng phiên bản để biết phạm vi của từng kết luận và các vấn đề còn tồn đọng.

`opendx-cap-ai` được phát hành và xác thực nguồn gốc (attestation) giống như mọi image khác. Bản ghi theo từng thành phần về các nghĩa vụ LGPL đối với thư viện native, các phiên bản mã nguồn tương ứng chính xác và các recipe build được lưu bên dưới và trong `COPYRIGHT.txt` (mục 6); đây là bản ghi tuân thủ ở cấp độ kỹ thuật, không phải ý kiến tư vấn pháp lý.

| Thành phần | Phiên bản và mã nguồn | Cách đóng gói khi phân phối |
| --- | --- | --- |
| Psycopg 3.3.9, Psycopg Binary 3.3.9, Psycopg Pool 3.3.3 | LGPL-3.0-only. libpq 18.6 từ https://ftp.postgresql.org/pub/source/v18.6/postgresql-18.6.tar.bz2 (sha256 555610c24d53e4316da5b7d3fc25c279d96856d5e0e23ee308c328c5fa881d9f) và OpenSSL 3.5.9 từ https://github.com/openssl/openssl/releases/download/openssl-3.5.9/openssl-3.5.9.tar.gz (sha256 603f5602e2eef00d77fbd429d34dcd5822bb301757a1bc9cdb24c670f1eb859a), được build bằng [recipe upstream](https://github.com/psycopg/psycopg/blob/bced8a8993064a378d5ca852215d99f73f4c6cae/.github/workflows/packages-bin.yml) | Các shared object riêng biệt trong `psycopg_binary.libs/` (libpq, libssl, libcrypto), được tìm thấy thông qua RPATH của extension `$ORIGIN/../psycopg_binary.libs`; văn bản giấy phép GPL-3.0 và LGPL-3.0 được đóng gói cùng image |
| FFmpeg 9.0.2 trong OpenCV 5.1.0.95 | LGPL-2.1-or-later. Tag `n9.0.2` = commit 946fcce07b6dcd0331c8cc609192aeff5e1924f8, https://github.com/FFmpeg/FFmpeg/archive/refs/tags/n9.0.2.tar.gz (sha256 6e374ed621e48faa40639307dff48ba6fe574a509977956d2cce9669b7cc27e9); tệp `docker/manylinux_2_28/Dockerfile_x86_64` trong source distribution của OpenCV là recipe build | Các shared object riêng biệt (libavcodec, libavformat, libavutil, libswscale, libswresample) trong `opencv_python_headless.libs/`, được phân giải thông qua `$ORIGIN` |
| GNU libiconv 1.18 trong lxml 6.1.3 | LGPL-2.1-or-later. https://ftp.gnu.org/gnu/libiconv/libiconv-1.18.tar.gz (sha256 3b08f5f4f9b4eb82f151a7040bfd6fe6c6fb922efe4b1659c66ea933276965e8), được build vào `etree.so` mà không có bản vá phân phối nào, bằng recipe wheel của lxml | Được liên kết tĩnh vào `etree.so` (`_libiconv_version` hiện diện, không có object riêng biệt). Người nhận có thể build lại `etree.so` từ các mã nguồn này theo mục 6(a) của LGPL-2.1 |
| Các runtime GCC 8.5.0 trong SciPy 1.18.1 và OpenCV 5.1.0.95 | libquadmath LGPL-2.1-or-later, libgfortran GPL-3.0-or-later WITH GCC-exception-3.1. Các source RPM từ kho lưu trữ AlmaLinux 8.10: gcc-8.5.0-28.el8_10.alma.1 (sha256 c94dbbd2cd6d5d01a5a6822ea18f8ce34942c25a80e17b4682d547d5e652dbd0, SciPy) và gcc-8.5.0-30.el8_10.alma.1 (sha256 8b476b1cbfd2acb8096c39baa49f336065bbef0a4f2dbb7e5b0390705ac52f51, OpenCV), khớp với SBOM của từng wheel | Các shared object riêng biệt trong `scipy.libs/` và `opencv_python_headless.libs/`, được phân giải thông qua `$ORIGIN`; một bản thay thế của một object như vậy đã được chấp nhận bởi `scipy.linalg` và `scipy.special` trong image đã build |

Mục 6 của `COPYRIGHT.txt` có kèm cam kết bằng văn bản về việc cung cấp mã nguồn tương ứng cho các thư viện này trong ít nhất ba năm.

## 2. Soạn thảo ghi chú phát hành

`.github/workflows/release-drafter.yml` chạy mỗi khi có push lên `main` và duy trì một bản phát hành nháp cho phiên bản semantic tiếp theo. `.github/release-drafter.yml` tự động gắn nhãn pull request dựa trên tiền tố trong tiêu đề theo quy ước conventional commit và nhóm chúng vào các mục Added, Fixed, Security, Docs, Maintenance và Breaking. Một thay đổi gây mất tương thích ngược trước phiên bản 1.0 sẽ làm tăng số phiên bản minor; một tính năng mới cũng làm tăng số phiên bản minor; các trường hợp còn lại làm tăng số phiên bản patch.

Xác nhận bản phát hành nháp chứa các thay đổi thuộc revision đã được xác minh. Tag trong bản nháp có định dạng `vX.Y.Z` và sẽ được sử dụng ở bước tiếp theo. Bộ tự động gắn nhãn đọc các nhãn repository `feature`, `fix`, `docs`, `maintenance`, `breaking` và `security`; hãy tạo các nhãn này trước nếu fork chưa có chúng.

Giữ cho `CHANGELOG.md` đồng bộ với bản nháp trước khi tạo tag: chuyển các mục bên dưới `[Unreleased]` vào một mục mới có định dạng `## [X.Y.Z] - YYYY-MM-DD`, nhóm chúng theo các tiêu đề của Keep a Changelog (Added, Changed, Deprecated, Removed, Fixed, Security) và cập nhật các liên kết so sánh ở cuối tệp. Ghi chú phát hành trên GitHub có thể chứa thông tin chi tiết hơn; changelog là bản tóm tắt ở cấp repository.

## 3. Tạo tag và chạy workflow phát hành

Tạo một annotated tag trên commit `main` đã được xác minh và push tag đó:

```sh
git switch main
git pull --ff-only
git tag -a vX.Y.Z -m "vX.Y.Z"
git push origin vX.Y.Z
```

Chỉ chủ sở hữu repository mới được phép tạo, di chuyển hoặc xóa tag: ruleset của repository `protect tags` áp dụng cho mọi ref `refs/tags/*` và chỉ cho phép tài khoản đó vượt qua quy tắc bảo vệ. Workflow phát hành chỉ chạy khi có thao tác push tag; workflow không hỗ trợ chạy thủ công. Workflow cũng từ chối một lần chạy được khởi tạo hoặc chạy lại bởi tài khoản khác.

Sau đó, `.github/workflows/release.yml` sẽ thực hiện các bước:

1. Xác thực tag tồn tại, khớp với định dạng `vX.Y.Z` và là tổ tiên của `main` (tag lightweight chỉ tạo ra cảnh báo);
2. Đóng gói `dist/dxos-open-core-X.Y.Z.tar.gz` bằng `scripts/package_release.sh`, chạy `scripts/release/verify-archive.sh` để từ chối archive nếu chứa tài liệu chỉ dùng cục bộ hoặc thiếu thành phần mà trình cài đặt cần, đồng thời ghi `dist/SHA256SUMS`; thư mục gốc của archive cũng chứa tệp `VERSION`, được `scripts/install.sh` sử dụng để gắn phiên bản vào `dxos-operator` đã build;
3. Tạo `dist/opendx-os-X.Y.Z.cdx.json` bằng `anchore/sbom-action`;
4. Tạo attestation cho tarball và SBOM bằng `actions/attest-build-provenance`;
5. Tải các artifact lên bản phát hành nháp hiện có hoặc tạo bản nháp bằng `--generate-notes` nếu chưa có bản phát hành nào cho tag đó. Workflow không bao giờ tự động công bố bản phát hành.

Khi một lần chạy thất bại, hãy chạy lại từ trang Actions hoặc bằng lệnh `gh run rerun <run-id> --failed`; lần chạy lại sử dụng cùng tag. Để phát hành bản sửa lỗi, hãy tạo tag mới thay vì di chuyển tag hiện có.

## 4. Rà soát các artifact được tạo

Bản phát hành nháp phải chứa tarball, `SHA256SUMS`, CycloneDX SBOM và tệp `.tar.gz.sha256` do trình đóng gói tạo ra. Xác minh checksum và build provenance trước khi công bố:

```sh
gh release download vX.Y.Z --pattern 'dxos-open-core-*.tar.gz' \
  --pattern 'opendx-os-*.cdx.json' --pattern 'SHA256SUMS'
sha256sum -c SHA256SUMS
gh attestation verify dxos-open-core-X.Y.Z.tar.gz --repo nguyentin05/opendx-os
gh attestation verify opendx-os-X.Y.Z.cdx.json --repo nguyentin05/opendx-os
```

Workflow Images phát hành các image `ghcr.io/nguyentin05/<image>` cho từng image được hỗ trợ khi có push lên `main` hoặc push tag `v*`:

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

Các thao tác push tag sẽ phát hành các tag `X.Y.Z` và `X.Y`; các thao tác push lên `main` sẽ phát hành các tag `main` và `sha-*`. Pull request sẽ build mọi image nhưng không push image nào. Xác minh provenance của một image bằng lệnh:

`gh attestation verify oci://ghcr.io/nguyentin05/opendx-operator:X.Y.Z --repo nguyentin05/opendx-os`.

## 5. Kiểm tra và cài đặt archive

Giải nén archive vào một thư mục tạm mới, sau đó chạy `scripts/install.sh <target-dir>` đã được giải nén để cài đặt vào một thư mục đích riêng biệt. Xác minh runtime/cấu hình bắt buộc của thư mục đích mà không phụ thuộc vào checkout ban đầu. Trình cài đặt sao chép bộ khung mã nguồn và thử build các thành phần; nó không thiết lập một deployment production được cấu hình hoàn chỉnh. Hãy ghi nhận rõ những giới hạn này. Lưu giữ bằng chứng trước khi dọn dẹp, chỉ xóa các thư mục tạm được tạo riêng cho lần chạy này.

Giữ lại các đặc tả hợp đồng của dự án, kiến trúc và tài liệu phát triển trong bản phân phối, bao gồm các thiết kế dùng chung và tài liệu bàn giao tích hợp. Khi đóng gói từ một checkout, trình đóng gói chỉ lấy các tệp được Git theo dõi, do đó các secrets cục bộ như `.env`, virtualenv và kết quả build sẽ không được đưa vào gói; `scripts/release/verify-archive.sh` cũng từ chối mọi tệp `.env` ngoại trừ `.env.example`. Script này còn loại trừ các tài liệu chỉ dùng cục bộ của người dùng (`.scratch/`, `.claude/`), hướng dẫn dành cho agent (`.agents/`, `AGENTS.md`, `AGENTS.local.md`, `CLAUDE.md`), workspace riêng tư `docs/superpowers/` và ghi chú lập kế hoạch nội bộ trong `docs/_internal/`; không loại trừ một thư mục tài liệu chỉ vì tên của nó gợi ý rằng thư mục đó chứa thiết kế hoặc tài liệu bàn giao. Một mục `export-ignore` trong `.gitattributes` không chứng minh được rằng tệp sẽ bị loại trừ khi sử dụng một trình đóng gói khác, vì vậy hãy kiểm tra archive được tạo bởi chính trình đóng gói thực tế. Mọi thay đổi đối với artifact đều yêu cầu đóng gói lại và xác minh checksum.

Kiểm tra nội dung archive và quá trình cài đặt, không chỉ kiểm tra cây mã nguồn. Ghi nhận rõ các quy tắc còn thiếu, dependency chưa được xác minh và các bước kiểm tra không thể thực hiện; danh sách các tệp dự kiến không phải là bằng chứng chứng minh việc tuân thủ.

## 6. Công bố

Rà soát bản phát hành nháp, ghi chú, artifact, checksum và attestation, sau đó công bố bản phát hành trong giao diện GitHub hoặc bằng lệnh `gh release edit vX.Y.Z --draft=false`. Xác nhận `CHANGELOG.md` đã có mục phiên bản tương ứng. Việc công bố là một hành động riêng biệt, phải nằm trong phạm vi công việc được giao và áp dụng cho đúng revision đã được xác minh. Bàn giao artifact, checksum, provenance và bằng chứng xác minh cùng với bản phát hành.

