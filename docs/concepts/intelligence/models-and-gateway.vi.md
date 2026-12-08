---
title: Mô hình và cổng vào
description: Cách nhà cung cấp, bốn khe mô hình, bản sửa đổi mô hình bất biến và Model Gateway được kiểm toán quyết định dữ liệu mô hình được gửi đi đâu.
diataxis: explanation
status: active
last_reviewed: 2026-12-08
source_reviewed: 2026-12-08
---

# Mô hình và cổng vào

Mô hình không phải là một phần của nền tảng. Tổ chức chạy hoặc mua mô hình và
đăng ký nó trong **Quản trị AI** qua một người vận hành nền tảng
(`role_operator`). Việc đăng ký ghi lại nơi mô hình được lưu trữ (nhà cung cấp),
bản gọi chính xác đang được sử dụng (bản sửa đổi mô hình bất biến) và mục đích
sử dụng (khe mô hình). Mọi cuộc gọi mô hình trong `cap-ai` sau đó đều đi qua một
thành phần duy nhất là Model Gateway, thành phần này kiểm tra thẩm quyền, chính
sách xử lý và đích đến ngay trước khi gửi, đồng thời ghi lại một kết quả bền
vững. Không có mã nào khác gọi SDK của mô hình.

## Nhà cung cấp, bản sửa đổi và khe mô hình {#providers-revisions-and-slots}

```mermaid
flowchart LR
    subgraph Registry["Registry (platform operator)"]
        P["Provider<br/>execution, endpoint, protocol,<br/>encrypted key"]
        R["Model revision<br/>name, dimension,<br/>input and output limits"]
        S["Slot<br/>LLM | EMBEDDING | VLM | RERANKER"]
        P --> R --> S
    end
    S --> G["Model Gateway"]
    G --> D{"Checks before send"}
    D -->|allowed| X["Provider endpoint<br/>pinned address"]
    D -->|denied| N["Explicit outcome<br/>no send"]
```

**Nhà cung cấp** là một đích đến. Lớp thực thi của nhà cung cấp là `HOSTED` hoặc
`LOCAL`:

| Execution | Endpoint rule |
| --- | --- |
| `HOSTED` | HTTPS; chỉ phân giải đến các địa chỉ có thể định tuyến toàn cầu |
| `LOCAL` | HTTP hoặc HTTPS; chỉ phân giải đến các địa chỉ riêng hoặc loopback |

Trong cả hai trường hợp, dịch vụ metadata của đám mây cùng các địa chỉ
link-local, multicast và unspecified đều bị từ chối. Endpoint, lớp thực thi và
giao thức của nhà cung cấp không thể thay đổi sau khi đăng ký; thay thế một đích
đến có nghĩa là đăng ký một nhà cung cấp mới và một bản sửa đổi mô hình mới
([ADR 0012](../../adr/0012-dynamic-provider-management.md)). Có thể đổi tên,
vô hiệu hóa hoặc cấp API key mới cho nhà cung cấp. Các key được mã hóa bằng
Fernet key do triển khai nắm giữ (`AI_MODEL_MASTER_KEY`) và chỉ ghi được thông
qua API; registry chỉ hiển thị key có tồn tại hay không.

**Bản sửa đổi mô hình** là một bản ghi bất biến cho một mô hình tại một nhà cung
cấp: tên, số chiều đầu ra (chỉ mô hình embedding, từ 1 đến 4.096), yêu cầu lớn
nhất mà mô hình chấp nhận tính bằng ký tự (`input_chars`, mặc định 24.000) và
giới hạn đầu ra (`output_tokens`, mặc định 1.024). Thay đổi bất kỳ giá trị nào
dẫn đến một bản sửa đổi mới, để mọi thứ được lập chỉ mục hoặc được trả lời đều
có thể nêu chính xác bản sửa đổi đã tạo ra kết quả.

**Một deployment** là một nhà cung cấp đã bật được gắn vào một bản sửa đổi. Một
bản sửa đổi có thể có nhiều deployment — bản sao, biến thể endpoint hoặc các API
key khác nhau — mỗi deployment có `weight` định tuyến, `priority`, các giới
hạn tùy chọn theo phút cho số request (`rpm`) và token (`tpm`), và một tùy chọn
ghi đè `model_name`. Các deployment có
thể trộn provider `LOCAL` và `HOSTED` dưới cùng một bản sửa đổi. Registry lưu
chúng trong `cap_ai.model_deployments`; `POST /models` tự động tạo deployment đầu
tiên, và quản trị viên thêm, điều chỉnh hoặc xóa các deployment còn lại. Bộ cân
bằng tải của gateway phân bổ cuộc gọi theo `weight` của các deployment, còn
trạng thái sẵn sàng và tìm kiếm vector dựa trên mọi deployment đã bật, nên việc
xóa một deployment cũ hoặc provider của nó vẫn để các deployment khác phục vụ.
Vì `cap_ai.models.provider_id` cho phép NULL với `ON DELETE SET NULL`, một
provider cũ có thể được xóa sau khi deployment của nó đã bị xóa.

Tùy chọn ghi đè `model_name` cho phép một bản sửa đổi bất biến chuyển sang các
host hoặc provider đặt tên *cùng* một mô hình bên dưới theo cách khác nhau — ví
dụ `llama3.3:70b` trên Ollama so với
`meta-llama/Llama-3.3-70B-Instruct-Turbo` trên Together. Khi được đặt, deployment
đó gửi tên này thay cho tên bản sửa đổi; khi để `NULL`, tên bản sửa đổi được
gửi. Đặt nó bằng `POST /deployments` hoặc `PATCH /deployments/{id}`;
`{"model_name": null}` xóa nó về tên bản sửa đổi, còn giá trị rỗng hoặc chỉ khoảng
trắng bị từ chối (`422`). Thay đổi nó không bao giờ đổi bản sửa đổi, nên không
gian vector `EMBEDDING` và `expected_model_revision` vẫn ổn định.

**Khe mô hình** giữ tối đa một bản sửa đổi đang hoạt động cho mỗi mục đích:

| Slot | Used for | Protocol |
| --- | --- | --- |
| `LLM` | Lượt của Assistant và câu trả lời ứng dụng dựa trên bằng chứng | OpenAI-compatible |
| `EMBEDDING` | Vector cho việc lập chỉ mục và phía truy vấn của tìm kiếm | OpenAI-compatible |
| `VLM` | Mô tả ảnh tùy chọn trong quá trình lập chỉ mục | OpenAI-compatible |
| `RERANKER` | Sắp xếp lại tùy chọn các ứng viên tìm kiếm | Cohere hoặc Infinity |

Gắn một bản sửa đổi yêu cầu nhà cung cấp đã được bật và mục đích phù hợp. Xóa
gắn kết một khe sẽ tắt mục đích đó; vô hiệu hóa nhà cung cấp sẽ ngừng mọi việc
gửi qua nhà cung cấp đó cùng lúc. Nền tảng không bao giờ tự động chọn một tuyến
đám mây công cộng.

## Các phép thăm dò {#probes}

Một probe gửi dữ liệu tổng hợp cố định (lời chào, câu mẫu, ảnh một pixel hoặc
cặp tài liệu để rerank) đến một bản sửa đổi đã đăng ký trước hoặc sau khi gắn
bản sửa đổi đó. Probe không mang dữ liệu tenant, được ghi trong audit log và
sổ cái vận hành như mọi cuộc gọi khác, đồng thời báo cáo `SUCCEEDED`,
`FAILED_UNSENT` hoặc `UNCERTAIN`. Một probe thành công cho thấy đích đến trả lời
đúng dạng trong thời gian giới hạn.

## Các kiểm tra của gateway {#the-gateway-s-checks}

```mermaid
sequenceDiagram
    participant C as Caller (search, worker, Assistant)
    participant G as Model Gateway
    participant DB as cap_ai (registry, ledger)
    participant P as Provider
    C->>G: purpose, payload, processing context
    G->>DB: read bound revision under shared lock
    G->>G: authority and processing policy
    G->>DB: claim operation key (MAY_HAVE_SENT)
    alt key already used
        G-->>C: MODEL_CALL_UNCERTAIN, no send
    end
    G->>G: payload size and context budget
    G->>G: final fence: same binding, policy, exact URL, pinned address
    G->>P: POST, không redirect
    P-->>G: phản hồi hoặc từ chối
    alt từ chối tạm thời (429, 503, 500/502)
        G->>G: cách ly deployment lỗi, kiểm lại lease và policy
        G->>P: chuyển sang deployment khác, tối đa hai lần
    end
    G->>G: validate shape (dimension, indexes)
    G->>DB: SUCCEEDED, FAILED_UNSENT or UNCERTAIN
    G-->>C: result or explicit error
```

Trước khi bất kỳ dữ liệu nào rời khỏi tiến trình, gateway:

1. Đọc bản sửa đổi đang gắn cho mục đích. Nếu chưa gắn bản nào hoặc caller đã
   ghim một bản sửa đổi khác, kết quả là `MODEL_UNAVAILABLE`.
2. Áp dụng [chính sách xử lý](data-processing.md): caller hoặc tác vụ lập chỉ mục
   vẫn phải nắm giữ thẩm quyền của mình, mọi nguồn trong payload vẫn phải đọc
   được và các lớp dữ liệu của payload phải được phép cho lớp thực thi này.
   Nếu không, kết quả là `MODEL_PROCESSING_DENIED`.
3. Ghi nhận một operation key bền vững trong ledger với trạng thái
   `MAY_HAVE_SENT`.
4. Kiểm tra payload theo `input_chars` của bản sửa đổi và, với các cuộc gọi của
   Assistant, theo ngân sách working context (`MODEL_INPUT_TOO_LARGE`).
5. Phân giải endpoint, yêu cầu mọi địa chỉ phân giải phù hợp lớp thực thi và ghim
   một địa chỉ cho kết nối đồng thời vẫn xác minh tên host HTTPS.
6. Ngay trước khi truyền, lặp lại các kiểm tra gắn kết và chính sách, rồi chỉ
   cho phép `POST` đến scheme, host, port và path đã đăng ký.

SDK chạy với retries, fallbacks, caching, proxy từ môi trường và redirects đều
được tắt. Gateway nhúng một `litellm.Router` trong tiến trình, cấu hình
`num_retries=2`; Router sở hữu việc thử lại, chuyển sang deployment khác của cùng
bản sửa đổi theo từng lần thử, và đưa một deployment liên tục lỗi vào cooldown. Một
`RetryPolicy` chỉ cho Router thử lại một phản hồi *bị từ chối* chứng minh nhà cung
cấp đã trả lời mà không xử lý cuộc gọi (429 không kèm `insufficient_quota`, 500,
502 và 503); mọi lớp lỗi khác, kể cả timeout và mất kết nối, đều không được thử
lại. Lần thử lại chọn lại một deployment khỏe mạnh của cùng bản sửa đổi theo
`weight`, không bao giờ đổi mô hình hay bản sửa đổi, và mọi lần thử dùng chung một
giới hạn thời gian. Một `AllowedFailsPolicy` giữ cho các từ chối vĩnh viễn do
người dùng gây ra không cách ly một endpoint khỏe mạnh: chỉ lỗi có thể thử lại hoặc
lỗi transport mới được tính vào cooldown của deployment. Khi mọi deployment đủ
điều kiện đang trong cooldown, cuộc gọi thất bại với `MODEL_UNAVAILABLE` trước khi
ghi nhận bất kỳ operation key nào.

Mỗi lần thử HTTP — kể cả các lần thử lại — đi qua một transport được bảo vệ theo
từng deployment: nó mở một session ngắn, lấy khóa mô hình chia sẻ, kiểm lại giới
hạn thời gian, gắn kết, chính sách xử lý và ngân sách Assistant, ghim địa chỉ
đích, gửi request, rồi nhả khóa ngay khi lệnh HTTP trả về. Khóa không bao giờ được
giữ qua thời gian backoff của Router, nên quản trị viên thu hồi `HOSTED` hoặc tắt
một deployment trong lúc retry sẽ được lần thử kế tiếp thấy trước khi gửi. Timeout
hoặc mất kết nối vẫn không chắc chắn và không bao giờ được gửi lại
(`MODEL_CALL_UNCERTAIN`, sổ cái `UNCERTAIN`). Các từ chối vĩnh viễn — vượt context
window, xác thực, quyền, yêu cầu sai, không tìm thấy, đầu vào không xử lý được và
chính sách nội dung — thất bại ngay mà không chuyển sang deployment khác, ánh xạ
thành `MODEL_INPUT_TOO_LARGE` hoặc `MODEL_UNAVAILABLE`, và một `429`
`insufficient_quota` được ghi `FAILED_UNSENT` mà không chuyển deployment. Gateway
kiểm tra phản hồi trước khi sử dụng: embedding phải
có đúng số chiều đã đăng ký và giá trị hữu hạn; reranker phải trả về các index
hợp lệ, khác nhau (`MODEL_INVALID_RESPONSE` trong trường hợp ngược lại).

## Không bao giờ phát lại các vận hành không chắc chắn {#uncertain-operations-are-never-replayed}

Một cuộc gọi có thể thất bại sau khi request rời khỏi tiến trình: timeout,
mất kết nối hoặc lỗi nhà cung cấp. Gateway không thể biết nhà cung cấp đã xử lý
request hay chưa, và việc gửi lại có thể nhân đôi chi phí hoặc mức tiết lộ. Một
phản hồi bị từ chối thì khác: nhà cung cấp đã trả lời, nên chưa có gì được xử
lý. Đó là trường hợp duy nhất gateway thử lại, và nó vẫn bị giới hạn. Mỗi cuộc
gọi vì thế kết thúc trong một trạng thái của ledger:

| State | Meaning |
| --- | --- |
| `MAY_HAVE_SENT` | Đã ghi nhận; kết quả chưa được ghi |
| `SUCCEEDED` | Phản hồi đã đến và vượt qua xác thực; giữ số token khi được báo cáo |
| `FAILED_UNSENT` | Không có kết quả mô hình nào được xử lý: cuộc gọi dừng trước khi gửi, hoặc nhà cung cấp từ chối dứt khoát |
| `UNCERTAIN` | Request có thể đã đến nhà cung cấp rồi thất bại sau đó |

Một operation key chỉ được ghi nhận một lần. Caller thử lại bằng cùng key sẽ nhận
`MODEL_CALL_UNCERTAIN` mà không gửi lại. Việc lập chỉ mục gặp batch uncertain
phải chờ người dùng được cấp quyền xác nhận một lần thử mới, còn lượt Assistant
kết thúc ở `UNAVAILABLE` kèm `MODEL_CALL_UNCERTAIN`. Ledger ghi kết quả và các
quan sát token, không ghi nội dung prompt
([ADR 0010](../../adr/0010-model-operations-without-monetary-admission.md)).

## Giới hạn thời gian {#time-limits}

Mỗi cuộc gọi có một giới hạn thời gian do `cap-ai` và `cap-ai-worker` đọc khi
khởi động:

| Setting | Default | Allowed | Applies to |
| --- | --- | --- | --- |
| `AI_MODEL_TIMEOUT_SECONDS` | 18 | lớn hơn 0, tối đa 120 | Cuộc gọi tương tác: lượt Assistant, embedding truy vấn và reranking, probe `LLM` và `RERANKER` |
| `AI_MODEL_BACKGROUND_TIMEOUT_SECONDS` | 120 | lớn hơn 0, tối đa 180 | Cuộc gọi worker: embedding và mô tả ảnh trong khi lập chỉ mục, probe `EMBEDDING` và `VLM` |

Các giới hạn trên tuân theo ngân sách xung quanh: một lượt Assistant giữ lease
trong 200 giây trên toàn bộ cuộc gọi, còn tác vụ worker dừng sau 240 giây.
Cuộc gọi vượt giới hạn sau khi đã gửi sẽ ở trạng thái `UNCERTAIN`, nên giới hạn
quá ngắn đối với nhà cung cấp chậm sẽ xuất hiện như probe không chắc chắn và
vấn đề lập chỉ mục;
[Nhà cung cấp chậm](../../tasks/administer/ai-models.md#slow-providers)
giải thích cách điều chỉnh.

## Thiết lập từ môi trường {#setting-up-from-the-environment}

Trên một stack thường xuyên được dựng lại, `scripts/seed-models.py` lặp lại
thiết lập Quản trị AI từ `.env.models`, một tệp riêng bị Git bỏ qua mà các dịch
vụ không đọc. Tệp này gọi cùng API quản trị như UI, nên xác thực endpoint,
mã hóa key, probe và audit log vẫn được áp dụng không thay đổi. Các khe có cùng
endpoint, execution và protocol dùng chung một provider; provider hoặc revision
đã tồn tại có cùng giá trị sẽ được tái sử dụng, và một khe chỉ được gắn sau khi
probe thành công.
[Trang tác vụ](../../tasks/administer/ai-models.md#set-up-models-from-the-environment)
liệt kê các biến.

## Ví dụ {#example}

Quản trị viên đăng ký một máy chủ Ollama nội bộ làm provider `LOCAL` tại địa chỉ
riêng, thêm một revision embedding có dimension 768, probe revision rồi gắn nó
vào `EMBEDDING`. Việc lập chỉ mục bắt đầu trên các tài liệu đang chờ.

Sau đó, quản trị viên muốn dùng dịch vụ embedding được lưu trữ. Provider nội bộ
không thể đổi đích đến, nên họ đăng ký một provider `HOSTED` mới với HTTPS
endpoint và một revision mới, probe rồi gắn revision. Các tài liệu đã lập chỉ mục
bằng revision cũ rời khỏi tìm kiếm trực tiếp và được nhúng lại từ văn bản đã lưu.
Trong quá trình nhúng lại, dịch vụ được lưu trữ hết thời gian chờ ở một batch
sau khi request đã được gửi: batch đó ở trạng thái `UNCERTAIN`, tác vụ của tài liệu
thất bại với `MODEL_CALL_UNCERTAIN`, và không request nào được gửi lại cho đến
khi người dùng được cấp quyền xác nhận thử lại.

## Các bảo đảm bạn nhận được {#what-guarantees-you-get}

- Dữ liệu mô hình chỉ rời khỏi `cap-ai` qua gateway, đến một đích đến mà người
  vận hành nền tảng hiện tại đã đăng ký và gắn.
- Trước mỗi lần gửi, gateway kiểm tra lại gắn kết, thẩm quyền của caller và chính
  sách xử lý; quyết định đã được đưa ra trước đó không thể cấp quyền cho một
  lần gửi sau này.
- Một đích đến được lưu trữ chỉ được truy cập qua địa chỉ công cộng bằng HTTPS,
  đích nội bộ chỉ qua địa chỉ riêng hoặc loopback; không theo redirect.
- Một ngữ cảnh xử lý bị giới hạn `LOCAL` không bao giờ được gửi đến một
  deployment `HOSTED`, ngay cả khi cùng bản sửa đổi cũng có deployment được lưu
  trữ; chỉ các deployment đủ điều kiện mới vào bộ cân bằng tải.
- Một operation có thể đã được gửi không bao giờ được gửi lại dưới cùng key.
- Mọi thay đổi registry, gắn slot, probe và thay đổi settings đều được kiểm toán
  cùng quản trị viên thực hiện.

## Giới hạn {#limits}

- Các giao thức được hỗ trợ là OpenAI-compatible cho `LLM`, `EMBEDDING` và
  `VLM`, và Cohere hoặc Infinity cho `RERANKER`.
- Mỗi slot chỉ có một revision hoạt động. Một bản sửa đổi có thể có nhiều
  deployment; một từ chối tạm thời sẽ chuyển sang một deployment khác của cùng
  bản sửa đổi, không bao giờ sang mô hình hoặc bản sửa đổi khác.
- Chỉ phản hồi bị từ chối mới được thử lại, tối đa hai lần; timeout hoặc mất
  kết nối không bao giờ được gửi lại, và tăng time limit không bổ sung retries.
- Không thể đăng ký embedding có dimension trên 4.096.
- Xoay master key yêu cầu thay thế key của mọi provider; xem
  [Thông tin xác thực và nhật ký vận hành mô hình](../../tasks/administer/ai-models.md#credentials-and-model-operation-logs).

## Liên quan {#related}

- [AI models and providers](../../tasks/administer/ai-models.md): đăng ký,
  probe, gắn và điều chỉnh.
- [Data processing](data-processing.md): các lớp dữ liệu mà từng lớp thực thi
  được phép nhận.
- [Knowledge API: Model Gateway](../../reference/rag/api.md#model-gateway) và
  [RAG authorization](../../reference/rag/authorization.md#model-processing-policy).
- ADR [0010](../../adr/0010-model-operations-without-monetary-admission.md),
  [0011](../../adr/0011-python-intelligence-runtime.md) và
  [0012](../../adr/0012-dynamic-provider-management.md).
