---
title: Khắc phục sự cố
description: Chẩn đoán các lỗi thường khiến bản cài đặt hoặc một request dừng lại.
diataxis: how-to
status: active
last_reviewed: 2026-12-03
source_reviewed: 2026-12-03
---

# Khắc phục sự cố

Mục tiêu: tìm nguyên nhân của lỗi từ bằng chứng, rồi khắc phục.

Hãy bắt đầu với bằng chứng, không thay đổi cấu hình trước:

```bash
docker compose ps
docker compose logs --tail=100 <service>
scripts/test-compose.sh
```

Khi dùng AI, chạy các lệnh này với project và files của `make ai-up`
(`-p opendx-os-ai -f compose.yaml -f compose.rag.yaml`), hoặc đặt
`COMPOSE_PROJECT_NAME` và `COMPOSE_FILE` trong `.env`
([Cài đặt bằng Compose](install-compose.md#out-of-tree-archive-installation),
bước 4). Nếu không, `docker compose` thông thường sẽ truy cập base project.

Trên Kubernetes, dùng `kubectl -n dxos get pods`,
`kubectl get dxapplications`, và `kubectl -n dxos logs <pod>`. Ghi lại chính xác
command, revision và lỗi trước khi thay đổi bất cứ thứ gì; một fix không có
bằng chứng chỉ là suy đoán.

## Cài đặt lần đầu {#first-installation}

| Triệu chứng | Nguyên nhân có khả năng | Hành động |
| --- | --- | --- |
| Một cổng đã được sử dụng | Một service khác trên host | Ghi đè `*_PORT` tương ứng trong `.env`, hoặc dừng service khác |
| Một service khởi động lại hoặc vẫn unhealthy | Thiếu dependency, credential sai hoặc race trong lần khởi động đầu tiên | Đọc log; `scripts/test-compose.sh` báo entry point nào bị lỗi |
| Database login thất bại sau khi đổi mật khẩu | Mật khẩu chỉ được áp dụng trên data volume đầu tiên | Thay đổi mật khẩu của role cho khớp ([Thay đổi database password](install-compose.md#change-a-database-password)). `docker compose down -v` cũng hoạt động, nhưng sẽ xóa toàn bộ dữ liệu |
| UI tải được nhưng đăng nhập thất bại | Keycloak chưa sẵn sàng, issuer sai hoặc lệch clock | Kiểm tra `KEYCLOAK_HOSTNAME`, realm `dxos` và browser có thể truy cập issuer hay không |
| Keycloak hiển thị `Invalid parameter: redirect_uri` | Địa chỉ Workspace UI thay đổi sau khi volume `keycloak-data` được tạo; `DXOS_APP_URL` chỉ áp dụng cho volume mới | Thêm `<DXOS_APP_URL>/*` vào **Valid redirect URIs** của client `dxos-portal` trong admin console |
| Đăng nhập thất bại trên host name qua `http://` | Browser chỉ đăng nhập trên HTTPS hoặc `localhost` | Phục vụ host name qua TLS reverse proxy ([Cài đặt bằng Compose](install-compose.md#out-of-tree-archive-installation), bước 6) |
| Một user không thể đăng nhập sau khi nhập sai mật khẩu | Realm khóa tài khoản trong một khoảng thời gian sau năm lần nhập sai | Chờ lock kết thúc (tối đa 15 phút), hoặc xóa lock trên trang của user dưới **Users** trong admin console |
| Một user bị từ chối dù mật khẩu đúng | Tài khoản bị vô hiệu hóa trong Keycloak hoặc trong thư mục liên kết | Bật lại tài khoản tại đó. dxos-authz từ chối tài khoản bị vô hiệu hóa trong `ACCOUNT_SYNC_INTERVAL` (mặc định `5m`) |
| Điều hành viên đầu tiên không nhận `role_operator` | Email của tài khoản không phải `BOOTSTRAP_OPERATOR_EMAIL`, chưa được xác minh, hoặc đã có người giữ vai trò này | Đánh dấu email là đã xác minh trong Keycloak và đăng nhập lại. `docker compose logs authz` báo `is now the platform operator` khi thành công |
| `make ai-up` thất bại do credentials | AI env file thay đổi sau khi volume đã tồn tại | Dùng lại cùng giá trị credential, hoặc khởi động từ một named project mới |
| Không hoạt động sau `down -v` | Volume đã bị xóa; database trống | Khởi động lại và chờ Operator cài đặt `apps/` |

## Một ứng dụng bị thiếu hoặc không Ready {#an-application-is-missing-or-not-ready}

1. Theo dõi Operator: `docker compose logs -f operator`. Thành phần reconcile mỗi
   30 giây.
2. Xác thực và lập kế hoạch package trước khi cài đặt:

    ```bash
    go -C operator run ./cmd/dxos-operator validate ../apps/<app>/manifest.yaml
    go -C operator run ./cmd/dxos-operator plan ../apps/<app>/manifest.yaml
    ```

3. Kiểm tra `last_error` trên application row. Các lý do từ chối phổ biến gồm:
    - một capability mà bản cài đặt chưa bật;
    - thay đổi schema mang tính destructive hoặc không tương thích;
    - role hoặc table mà manifest không khai báo đúng.
4. Sửa package, và để lượt reconcile tiếp theo retry. Lần cài đặt đầu tiên thất
   bại được ghi là `Failed`; nâng cấp thất bại sẽ giữ phiên bản trước đó đang
   phục vụ.

## UI không hiển thị ứng dụng {#the-ui-doesnt-show-an-application}

- Bạn không giữ role trong application đó. Hãy nhờ điều hành viên cấp role
  ([Người dùng và vai trò](../administer/users-and-roles.md)).
- Grant vừa mới được thêm. Dùng **Làm mới quyền** (Refresh permissions). Portal
  thấy thay đổi ở request tiếp theo; command áp dụng trong vòng 5 giây theo
  mặc định (`ROLE_CACHE_TTL`), và live list đang mở trong vòng 60 giây.
- Bạn đang hoạt động dưới một role không thể đọc table. Hãy chuyển acting role.

## Lỗi request {#request-errors}

| Phản hồi | Ý nghĩa | Cần làm |
| --- | --- | --- |
| `400` | Body sai định dạng, thiếu required payload hoặc batch GraphQL body | Sửa request; một lần từ chối cần có reason |
| `401` | Thiếu token hoặc token đã hết hạn | Đăng nhập lại |
| `403` | Role hoặc record filter từ chối command | Kiểm tra acting role; không ai có thể duyệt request của chính mình |
| `404` | Không biết record **hoặc bạn không được phép xem** | Kiểm tra scope; bản ghi của phòng ban khác bị cố ý ẩn |
| `409` | Phiên bản hoặc state cũ, hoặc khóa idempotency được tái sử dụng với payload khác | Tải lại record và retry bằng phiên bản hiện tại |
| `422` | Thiếu required attachment hoặc attachment chưa được quét sạch, hoặc text chứa NUL character (`INVALID_CHARACTER`, kèm `field` bị từ chối) | Chờ quét, tải lên file sạch hoặc xóa character |
| `429` | Gateway rate limit | Back off; limit tính theo client address và route |
| `502`/`503`/`504` | Gateway không thể truy cập service, hoặc request đã timeout | Kiểm tra service và log; gateway không retry |

## Hộp thư đến hoặc Việc của tôi trống {#the-inbox-or-my-work-is-empty}

- Inbox được suy ra từ record state: draft riêng tư với người yêu cầu, và một
  record rời khỏi inbox khi state thay đổi.
- Work item xuất hiện vài giây sau command kích hoạt workflow.
- Một role query thất bại chỉ hiển thị danh sách một phần; retry sau khi làm
  mới permissions.
- My Work ẩn các item có `board_column` là `DONE`.

## AI và tri thức {#ai-and-knowledge}

| Triệu chứng | Ý nghĩa | Hành động |
| --- | --- | --- |
| `MODEL_UNAVAILABLE` | Không có model nào được bind, hoặc bound model không khả dụng | Đăng ký và bind model trong **Quản trị AI** |
| `MODEL_PROCESSING_DENIED` | Hosted knowledge class bị vô hiệu hóa | Bật `allow_hosted_personal` hoặc `allow_hosted_application` một cách có chủ ý |
| `MODEL_CALL_UNCERTAIN` | Một call có thể đã được gửi tới provider | Không gửi lại; xác nhận rồi retry qua authorized path |
| Indexing vẫn pending | Không có embedding model, hoặc knowledge class bị từ chối | Bind một model `EMBEDDING` và kiểm tra switch |
| Search không tìm thấy document đã lập index | Index của nó cho active embedding revision chưa hoàn chỉnh | Chờ worker hoàn tất indexing, hoặc retry từ library |
| Assistant nói rằng nó thiếu evidence hiện tại | Evidence hiện có không đủ để trả lời | Kiểm tra document đã sẵn sàng và bạn có thể đọc nó |
| Assistant trả về `UNAVAILABLE` cùng `MODEL_CALL_UNCERTAIN` | Một model call, chẳng hạn query embedding, có thể đã được gửi và kết quả không rõ | Tăng `AI_MODEL_TIMEOUT_SECONDS` nếu model chạy chậm ([slow providers](../administer/ai-models.md#slow-providers)) |
| Assistant trả về `UNAVAILABLE` cùng `MODEL_INPUT_TOO_LARGE` | Câu hỏi và required context không vừa working context limit | Tăng limit trong **Quản trị AI** ([working context](../administer/ai-models.md#assistant-working-context)) |
| Synthetic probe kết thúc `UNCERTAIN` | Provider đã vượt quá timeout | Tăng timeout trong phạm vi cho phép và tạo lại `cap-ai` và `cap-ai-worker` |
| Bản cài đặt AI cũ không khởi động được | Alembic ledger từ chối legacy Go schema | Thực hiện named rebuild trong [Cài đặt bằng Compose](install-compose.md#rebuilding-an-existing-model-installation) |

## Kubernetes {#kubernetes}

| Triệu chứng | Nguyên nhân có khả năng | Hành động |
| --- | --- | --- |
| Một pod giữ image cũ | Base dùng moving `:main` tag và node đã cache một tag cũ | Ghim image theo digest trong overlay |
| Secret thay đổi không có hiệu lực | Pod đọc secret khi khởi động | Chạy `apply.sh` và restart workload |
| cap-hr, cap-process hoặc ClamAV có zero replicas | Thành phần KEDA scale chúng về zero khi idle | Request đầu tiên mất vài giây; đây là hành vi dự kiến |
| Một application không được cài sau `kubectl apply` | Controller chưa reconcile, hoặc spec không hợp lệ | Chạy `kubectl get dxapplications` và đọc status condition |
| Thiếu core migration | Bản phát hành đã thêm migration sau khi database được tạo | Áp dụng bằng `scripts/migrate-core.sh` |

## Sao lưu và khôi phục {#backup-and-restore}

| Triệu chứng | Nguyên nhân | Hành động |
| --- | --- | --- |
| Restore dừng tại `objects.sha256` | `objects/` của chính backup không còn khớp manifest được ghi lúc backup: bản sao bị hỏng hoặc đã bị chỉnh sửa | Restore từ bản sao nguyên vẹn của backup. `restore.sh` tự điền `OBJECTS_DIR` |
| Restore dừng tại một bản ghi `core.files` | Database metadata và object byte không đến từ cùng một thời điểm | Restore cả hai từ cùng một backup |
| Không thể restore bản cài đặt AI cũ | Legacy AI checksum và Alembic ledger không tương thích | Dùng named rebuild; đừng restore `cap_ai` hàng loạt |
| Audit history khác sau restore | Không có external checkpoint anchor | Xem database là trust boundary và giữ backup chain |

## Khi nào nên dừng {#when-to-stop}

Không tiếp tục thay đổi cấu hình nếu không có bằng chứng. Nếu cùng một lỗi vẫn
còn sau hai lần thử dựa trên bằng chứng, hãy ghi lại command, revision, log và
những gì đã thử. Sau đó bàn giao theo
[quy tắc bằng chứng xác minh](../../contribute/verification.md). Một kiểm tra
`NOT_RUN` không phải là đã vượt qua.
