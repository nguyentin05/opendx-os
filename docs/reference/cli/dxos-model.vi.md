---
title: CLI dxos-model
description: Các lệnh dùng để xác thực, nhập dữ liệu, kiểm tra và quản trị các phiên bản của danh mục mô hình.
diataxis: reference
audience: [operator, platform-developer]
status: active
owner: platform
last_reviewed: 2026-11-24
---

# CLI dxos-model

```text
dxos-model <command> [options]
```

`dxos-model` là công cụ triển khai độc lập ngoài luồng (out-of-band) dành cho danh mục mô hình. Đây không phải là một service, không phải phần mở rộng của Operator và không nằm trên bất kỳ luồng yêu cầu nào của người dùng cuối. Operator phải chủ động chạy công cụ này trong một môi trường quản trị được bảo vệ. Công cụ chỉ đọc tệp, stdin và các biến môi trường; đồng thời không bao giờ mở route công khai.

Quy trình triển khai đầy đủ được trình bày trong [câu trả lời từ mô hình](../../guides/knowledge/models.vi.md). Trang này mô tả đặc tả hợp đồng của các lệnh.

## Build

```bash
(cd capabilities && go build -o ../bin/dxos-model ./cmd/dxos-model)
```

Binary này là artifact được build cục bộ: không commit `bin/dxos-model`, không đóng gói nó vào image đã phát hành và không sao chép nó vào gói ứng dụng. Việc đóng gói có chứa binary này phải tuân theo [quy định về vệ sinh mã nguồn](../../contribute/source-hygiene.md).

## Các lệnh

| Lệnh | Mục đích |
| --- | --- |
| `validate --catalog FILE [--adapter-config FILE] [--adapter-origin URL]` | Xác thực ngoại tuyến một danh mục, các digest khai báo của registry và liên kết route. Không sử dụng cơ sở dữ liệu, mạng hoặc secret |
| `validate --adapter-config FILE` | Chế độ ngoại tuyến chỉ kiểm tra route. Không đọc danh mục; xem [Xác thực chỉ route](#route-only-validation) |
| `import --catalog FILE` | Khai báo các ứng viên đang bị vô hiệu hóa trong danh mục thông qua tài khoản đăng nhập catalog. Không bao giờ kích hoạt ứng viên |
| `verify --catalog FILE --profile ID --revision N` | Thực hiện một lời gọi tổng hợp có giới hạn đến route adapter đã được đánh giá đối với ứng viên được chỉ định |
| `list [--after-id ID --after-revision N] [--limit N]` | Lấy một trang metadata registry có giới hạn (1–100 bản ghi, mặc định 50) |
| `inspect --profile ID --revision N` | Xem chính xác một phiên bản profile |
| `slots` | Hiển thị bốn slot toàn cục cùng với phiên bản, liên kết và trạng thái khả dụng của từng slot |
| `activate --slot EMBEDDING\|LLM --profile ID --revision N --expected-slot-revision R --review FILE [--rollback]` | Thực hiện một lần chuyển đổi slot có kiểm toán đối với ứng viên đã được đánh giá độc lập |
| `deactivate --slot EMBEDDING\|LLM --expected-slot-revision R --reason TEXT` | Hủy liên kết một slot và ghi lại lý do |
| `policy approve --file FILE` | Thực hiện một lần phê duyệt xử lý PERSONAL có kiểm toán trên phiên phê duyệt được bảo vệ |
| `policy revoke --approval UUID --reason TEXT` | Thu hồi một phê duyệt xử lý PERSONAL |

Mọi lệnh đều chấp nhận `--json` và xuất ra một tài liệu JSON có cấu trúc ổn định thay vì các dòng văn bản dành cho người dùng. `--help` kết thúc với mã thoát 0.

### Xác thực chỉ route

Lệnh `validate --adapter-config FILE` khi không có `--catalog` sẽ xác định danh tính của từng route được cấu hình dựa trên cấu hình adapter đã được đánh giá. Với mỗi route, lệnh in ra digest, đường dẫn được cung cấp `/v1/routes/<digest>/call` và từng quy tắc mô hình được cung cấp, bao gồm mục đích sử dụng, số chiều embedding chính xác và các giới hạn đã được đánh giá. Các giới hạn và số chiều được lấy từ khai báo route, không bao giờ lấy từ phản hồi của provider.

```text
route digest=83ad328c6b4af2ecda6416cdf6f488dd062018548079fbb9684021917ae92082 path=/v1/routes/83ad328c6b4af2ecda6416cdf6f488dd062018548079fbb9684021917ae92082/call protocol_version=1 type=openai-compatible base_url=https://embed.example.com/v1 credential_ref=EMBED_PROVIDER_API_KEY
model example-embed-v1 purpose=EMBED dimension=1536 max_input_tokens=8191 max_output_tokens=1 max_bytes=65536 timeout_ms=30000
```

Đây là cách operator lấy đường dẫn endpoint trước khi danh mục tồn tại. Digest và đường dẫn được tính bằng cùng cơ chế chuẩn hóa (canonicalization) mà adapter sử dụng, vì vậy giá trị được tự tính thủ công sẽ không thể khác với route được cung cấp. `credential_ref` là tên tham chiếu đến biến môi trường, không phải giá trị secret. Chế độ này không đọc danh mục, không mở kết nối cơ sở dữ liệu và không thực hiện lời gọi mạng.

Khi sử dụng `--json`, thông tin tương tự được xuất ra dưới dạng một mảng các đối tượng:

```json
[
  {
    "digest": "83ad328c6b4af2ecda6416cdf6f488dd062018548079fbb9684021917ae92082",
    "path": "/v1/routes/83ad328c6b4af2ecda6416cdf6f488dd062018548079fbb9684021917ae92082/call",
    "protocol_version": 1,
    "type": "openai-compatible",
    "base_url": "https://embed.example.com/v1",
    "credential_ref": "EMBED_PROVIDER_API_KEY",
    "models": [
      {
        "model_id": "example-embed-v1",
        "purpose": "EMBED",
        "dimension": 1536,
        "limits": {"max_input_tokens": 8191, "max_output_tokens": 1, "max_bytes": 65536, "timeout_ms": 30000}
      }
    ]
  }
]
```

Việc cung cấp đồng thời `--catalog` và `--adapter-config` sẽ duy trì bước kiểm tra chéo danh mục: mọi ứng viên trên adapter origin được đóng gói kèm phải khớp chính xác với route đã cấu hình, đồng thời mỗi dòng đầu ra sẽ có thêm đường dẫn route. Nếu không cung cấp cả hai tham số này, lệnh sẽ báo lỗi đối số (mã thoát 2).

## Nhập token được bảo vệ

Các lệnh `list`, `inspect`, `slots`, `activate`, `deactivate`, `policy approve` và `policy revoke` được thực hiện thay mặt cho một operator đã xác thực:

| Đầu vào | Đặc tả |
| --- | --- |
| `--token-file FILE` | Tệp thông thường chỉ cho phép chủ sở hữu đọc, có quyền truy cập `0400`/`0600` (không cấp quyền cho group hoặc người dùng khác), dung lượng tối đa 16 KiB |
| `--token-stdin` | Cùng giới hạn trên, nhưng đọc từ standard input |

Bắt buộc phải cung cấp chính xác một trong hai đầu vào. Không có tham số nào cho phép truyền trực tiếp giá trị token và cũng không có `--actor`: actor là subject đã được xác minh của token, không bao giờ là định danh do bên gọi tự cung cấp. Token được xác minh trước khi thực hiện bất kỳ lời gọi cơ sở dữ liệu nào, dựa trên `OIDC_ISSUER_URL`, `OIDC_JWKS_URL` và `OIDC_AUDIENCE` (issuer, bộ khóa và audience hiện có của nền tảng). Token không bao giờ được in ra, ghi log hoặc lưu trữ lâu dài.

Token được lấy thông qua luồng đăng nhập hiện có của nền tảng sẽ được cung cấp cho lệnh. CLI không hỗ trợ password grant, lời nhắc nhập liệu tương tác hoặc lưu trữ token.

## Biến môi trường

| Biến | Được sử dụng bởi | Mục đích |
| --- | --- | --- |
| `AI_MODEL_CATALOG_DATABASE_URL` | `import` | Tài khoản đăng nhập catalog có quyền hạn chế `dxos_ai_model_catalog`; đây là DSN duy nhất mà lệnh import đọc |
| `AI_MODEL_ADMIN_DATABASE_URL` | `list`, `inspect`, `slots`, `activate`, `deactivate` | Tài khoản đăng nhập quản trị có quyền hạn chế `dxos_ai_model_admin` |
| `AI_MODEL_APPROVAL_DATABASE_URL` | `policy approve`, `policy revoke` | Tài khoản đăng nhập `dxos_authz` được bảo vệ; đây là phiên duy nhất mà các hàm phê duyệt PERSONAL được phép thực thi |
| `OIDC_ISSUER_URL`, `OIDC_JWKS_URL`, `OIDC_AUDIENCE` | Mọi lệnh quản trị | Xác minh token; bắt buộc phải có cả ba biến |
| `MODEL_ADAPTER_TOKEN` và mọi tham chiếu thông tin xác thực của route | `verify` | Token adapter của Gateway là `credential_ref` của ứng viên; không đọc khóa của nhà cung cấp |

Mỗi lệnh chỉ mở đúng cơ sở dữ liệu mà chính lệnh đó cần và không bao giờ chuyển sang sử dụng một tài khoản đăng nhập khác làm phương án dự phòng. DSN phải là URL PostgreSQL (`postgres://` hoặc `postgresql://`); DSN ở định dạng keyword/value sẽ bị từ chối trước khi bất kỳ kết nối nào được mở.

## Mã thoát

| Mã | Ý nghĩa | Nhãn |
| --- | --- | --- |
| 0 | Thành công | — |
| 2 | Đối số, cấu hình hoặc danh mục không hợp lệ | `MODEL_CLI_ARGUMENTS`, `MODEL_CATALOG_INVALID`, `MODEL_ADMIN_INVALID` |
| 3 | Bị từ chối | `MODEL_CATALOG_DENIED`, `MODEL_ADMIN_DENIED` |
| 4 | Xung đột (phiên bản slot đã cũ, khai báo bất biến) | `MODEL_CATALOG_CONFLICT`, `MODEL_ADMIN_CONFLICT` |
| 5 | Phụ thuộc không khả dụng | `MODEL_UNAVAILABLE` |
| 6 | Một thao tác thay đổi dữ liệu hoặc lời gọi có thể đã được gửi đi | `MODEL_CALL_UNCERTAIN`, `MODEL_ADMIN_UNCERTAIN` |

Chỉ nhãn ổn định mới được in ra; thông báo lỗi không bao giờ lặp lại DSN, token, đường dẫn, câu lệnh hoặc nội dung phản hồi từ hệ thống phía sau. Mã 6 có nghĩa là chưa xác định được kết quả: hãy đối soát bằng `slots`, `inspect` hoặc bản ghi phê duyệt trước khi thực hiện một thao tác đã được đánh giá khác. Không có lệnh nào tự động thử lại.

## Đầu ra JSON

| Lệnh | Cấu trúc |
| --- | --- |
| `validate` | Mảng `{profile_id, revision, provider_id, purpose, digest, external?}` hoặc mảng chỉ chứa thông tin route như ví dụ ở trên |
| `import` | `{created, unchanged}` |
| `verify` | `{profile_id, revision, declaration_digest, purpose, passed, dimension?, citation_ids, usage?, checked_at}`; không bao giờ chứa văn bản phản hồi, endpoint hoặc key |
| `list`, `inspect` | Mảng metadata profile có giới hạn: `{profile_id, revision, purpose, execution, provider_id, model_id, dimension, enabled, adapter_key, declaration_digest}` |
| `slots` | Mảng `{capability, slot_revision, profile_id, profile_revision, enabled}` |
| `activate`, `deactivate` | `{capability, profile_id, profile_revision, slot_revision, action, event_id}` |
| `policy approve` | `{approval}` |
| `policy revoke` | `{approval, changed}` |

## Tệp đánh giá

Lệnh `activate` yêu cầu một tài liệu đánh giá có chính xác các trường sau:

```json
{
  "declaration_digest": "<64 lowercase hex characters>",
  "qualification": {"profile_id": "...", "revision": 1, "declaration_digest": "...", "purpose": "...", "passed": true, "dimension": 1536, "citation_ids": ["E1"], "usage": {"input_tokens": 12, "output_tokens": 6}, "checked_at": "2026-11-24T10:00:00Z"},
  "attestation_ref": "<opaque human review reference>"
}
```

Đối tượng `qualification` là báo cáo JSON do lệnh `verify` in ra, được ràng buộc với cùng profile, revision, purpose và digest. `attestation_ref` là bản ghi đánh giá độc lập của con người; giá trị này không được tạo ra từ probe và một probe đạt yêu cầu không bao giờ tự động phê duyệt bất kỳ nội dung nào. Lệnh `policy approve` yêu cầu chính xác các trường đánh giá PERSONAL đã được phê duyệt theo định nghĩa trong [chính sách xử lý mô hình](../rag/authorization.vi.md#chính-sách-xử-lý-mô-hình).

Tệp đánh giá có dung lượng tối đa 64 KiB, phải là một đối tượng JSON duy nhất và không được chứa nội dung trùng lặp, tên trường chỉ khác nhau về chữ hoa/chữ thường, trường không xác định hoặc nội dung thừa ở cuối. Hàm cơ sở dữ liệu sẽ xác thực lại mọi giá trị và quyền hạn hiện tại của nền tảng; bước kiểm tra của CLI chỉ nhằm từ chối những tài liệu không thể là tài liệu được mong đợi, chứ không thay thế cho bước kiểm tra đó.

## Ranh giới bảo mật

- CLI là một client triển khai đáng tin cậy, không phải ranh giới bảo mật dành cho truy cập từ xa. Việc sở hữu DSN quản trị đồng nghĩa với việc có quyền hạn của hạ tầng triển khai: operator có thể kết nối cũng có thể đọc những dữ liệu mà tài khoản đăng nhập đó được phép đọc. Vì vậy, cần bảo vệ host, các tệp token và các tệp môi trường tương ứng.
- Một thao tác thay đổi dữ liệu chỉ thành công khi người thực hiện hiện có vai trò `role_operator` của Core và thuộc một người dùng ở trạng thái `ACTIVE`. Điều kiện này được kiểm tra bên trong cùng transaction ghi slot và sự kiện kiểm toán tương ứng. Cơ sở dữ liệu xác minh chính xác phiên làm việc (`session_user` và thiết lập role), đồng thời từ chối phiên có đặc quyền hoặc phiên đã bị thay thế.
- `import` không thể nâng cấp trạng thái ứng viên. `activate` và `deactivate` không thể phê duyệt xử lý dữ liệu; các lệnh phê duyệt cũng không thể thay đổi slot. `policy approve` và `policy revoke` từ chối thực thi trên mọi tài khoản đăng nhập không phải `dxos_authz`.
- `verify` gửi một yêu cầu tổng hợp cố định duy nhất đến endpoint adapter đã được đánh giá và được chỉ định trong catalog. Lệnh này không xác nhận một provider đủ điều kiện, không kích hoạt slot, không thiết lập cờ đánh giá đạt yêu cầu và không cấp quyền xử lý dữ liệu.
- Không có lệnh nào bổ sung route công khai để kiểm tra tình trạng hoạt động, điều khiển hoặc thay đổi dữ liệu; không có thông tin xác thực nào được chuyển từ tệp được bảo vệ vào danh sách đối số, tài liệu Compose đã render hoặc lịch sử shell.