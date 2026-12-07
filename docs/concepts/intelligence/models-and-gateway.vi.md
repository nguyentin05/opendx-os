---
title: Mô hình và cổng vào
description: Cách nhà cung cấp, bốn khe mô hình, bản sửa đổi mô hình bất biến, probe, fallback có thứ tự và Model Gateway được kiểm toán quyết định dữ liệu mô hình được gửi đi đâu.
diataxis: explanation
status: active
last_reviewed: 2026-12-07
source_reviewed: 2026-12-07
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
        R["Model revision<br/>name, params, capabilities,<br/>dimension, input/output limits"]
        S["Slot<br/>LLM | EMBEDDING | VLM | RERANKER"]
        F["Fallbacks<br/>ordered revisions,<br/>proven-unsent advance"]
        P --> R --> S
        S --> G["Model Gateway"]
        F --> G
    end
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
một hoặc nhiều Fernet key do triển khai nắm giữ (`AI_MODEL_MASTER_KEY`; key đầu
tiên mã hóa, mọi key trong danh sách đều giải mã được) và chỉ ghi được thông
qua API; registry chỉ hiển thị key có tồn tại hay không.

**Bản sửa đổi mô hình** là một bản ghi bất biến cho một mô hình tại một nhà cung
cấp: tên, số chiều đầu ra (chỉ mô hình embedding, từ 1 đến 4.096), yêu cầu lớn
nhất mà mô hình chấp nhận tính bằng ký tự (`input_chars`, mặc định 24.000),
giới hạn đầu ra (`output_tokens`, mặc định 1.024), `params` yêu cầu tùy chọn và
`capabilities` tùy chọn. Thay đổi bất kỳ giá trị nào dẫn đến một bản sửa đổi
mới, để mọi thứ được lập chỉ mục hoặc được trả lời đều có thể nêu chính xác bản
sửa đổi đã tạo ra kết quả.

**Khe mô hình** giữ một bản sửa đổi đang hoạt động cho mỗi mục đích, cùng danh
sách fallback có thứ tự tùy chọn:

| Slot | Used for | Protocol có thể phục vụ |
| --- | --- | --- |
| `LLM` | Lượt của Assistant và câu trả lời ứng dụng dựa trên bằng chứng | `openai`, `groq`, `deepseek`, `ollama`, `vllm`, `huggingface`, `nvidia_nim`, `anthropic`, `gemini` |
| `EMBEDDING` | Vector cho việc lập chỉ mục và phía truy vấn của tìm kiếm | `openai`, `vllm`, `nvidia_nim`, `gemini`, `jina_ai`, `infinity` |
| `VLM` | Mô tả ảnh tùy chọn trong quá trình lập chỉ mục | `openai`, `groq`, `ollama`, `vllm`, `nvidia_nim`, `anthropic`, `gemini` |
| `RERANKER` | Sắp xếp lại tùy chọn các ứng viên tìm kiếm | `cohere`, `infinity`, `nvidia_nim` |

Gateway công bố registry protocol này tại
`GET /api/cap/ai/admin/protocols`: mỗi mục nêu LiteLLM prefix, transport client,
các mục đích có thể phục vụ, base URL mặc định, cùng request parameter và
capability được chấp nhận. Việc đăng ký provider và model đều xác thực theo
registry này, nên danh sách protocol là dữ liệu chứ không phải enum trong
database; thêm một protocol không cần migration.
Hugging Face Router dùng route `/v1` tương thích OpenAI và hiện chỉ phục vụ
`LLM`. Các đường embedding của Hugging Face và Ollama chưa được cung cấp qua
protocol tương ứng. Protocol `ollama` dùng route `/v1` tương thích OpenAI cho
`LLM` và `VLM`, để mọi request đi qua client được ghim; protocol này không cung
cấp embedding. Có thể đăng ký route `/v1/embeddings` của Ollama bằng protocol
`openai` để dùng embedding. Cohere hiện chỉ hỗ trợ `RERANKER`; route embedding
cần endpoint được cấu hình rõ và chưa được xác minh qua gateway.

Gắn một bản sửa đổi yêu cầu nhà cung cấp đã được bật, mục đích phù hợp và một
probe thành công còn mới. Xóa gắn kết một khe sẽ tắt mục đích đó; vô hiệu hóa
nhà cung cấp sẽ ngừng mọi việc gửi qua nhà cung cấp đó cùng lúc. Nền tảng không
bao giờ tự động chọn một tuyến đám mây công cộng.

## Tham số và capability của mô hình {#model-parameters-and-capabilities}

Hai JSON object tùy chọn trên một bản sửa đổi tinh chỉnh cách gọi mô hình:

- `params` đặt giá trị mặc định cho request như `temperature`, `top_p`, `stop`,
  `seed`, `reasoning_effort`, embedding `dimensions` hoặc rerank `top_n`.
  Protocol và mục đích model quyết định key nào được chấp nhận; object tối đa 4 KiB và chỉ chứa
  scalar, list phẳng hoặc một object phẳng. Các trường payload của gateway (`messages`, `input`,
  `query`, `documents`) luôn thắng, nên tham số không thể thay thế dữ liệu được
  gửi.
- `capabilities` ghi lại mô hình hỗ trợ gì. Các key là `tools`, `vision`, `json`,
  `rerank` và `embedding`, mỗi key là boolean, tối đa 2 KiB. Khi thiếu `tools`
  hoặc `vision`, gateway suy ra từ catalog đi kèm của LiteLLM theo tên model có
  prefix nhà cung cấp. Chỉ `false` tường minh mới chặn: request LLM có tools bị
  bỏ qua khi `tools` là false, và lệnh gọi VLM khi `vision` là false
  (`MODEL_CAPABILITY_UNSUPPORTED`). Capability không khai báo vẫn do nhà cung
  cấp chịu trách nhiệm.

Tên đã đăng ký là model id của chính nhà cung cấp; gateway thêm protocol prefix
đúng một lần. Tên có thể chứa dấu gạch chéo (`openai/gpt-oss-120b` là model id
thật) và không bao giờ bị khử trùng lặp với prefix.

## Các phép thăm dò {#probes}

Một probe gửi dữ liệu tổng hợp cố định (lời chào, câu mẫu, ảnh một pixel hoặc
cặp tài liệu để rerank) đến một bản sửa đổi đã đăng ký, dù bản sửa đổi đó đã
được gắn hay chưa. Probe không mang dữ liệu tenant, được ghi trong audit log,
sổ cái vận hành và `cap_ai.model_probes` như mọi cuộc gọi khác, đồng thời báo
cáo `SUCCEEDED`, `FAILED_UNSENT` hoặc `UNCERTAIN`. Một probe thành công cho thấy
đích đến trả lời đúng dạng trong thời gian giới hạn.

Mọi kết quả đều được ghi; chỉ kết quả `SUCCEEDED` mới được tính. Gắn một khe
hoặc đưa một bản sửa đổi vào danh sách fallback yêu cầu probe như vậy không cũ
hơn `AI_MODEL_PROBE_MAX_AGE_SECONDS` (mặc định 30 ngày, từ 60 giây đến một năm).
Việc kiểm tra chạy khi binding thay đổi, không phải ở mọi cuộc gọi, nên một
binding đang hoạt động tiếp tục phục vụ cho đến khi quản trị viên thay đổi nó.
Migration `0022` backfill probe từ các operation đã thành công trước đó, nên
việc nâng cấp không làm mất hiệu lực một binding đang chạy.

## Các kiểm tra của gateway {#the-gateway-s-checks}

```mermaid
sequenceDiagram
    participant C as Caller (search, worker, Assistant)
    participant G as Model Gateway
    participant DB as cap_ai (registry, ledger)
    participant P as Provider
    C->>G: purpose, payload, processing context
    G->>DB: đọc primary và fallback có thứ tự dưới shared lock
    G->>G: authority and processing policy
    G->>DB: claim candidate key (MAY_HAVE_SENT)
    alt key đã được dùng
        G-->>C: MODEL_CALL_UNCERTAIN, không gửi
    end
    G->>G: payload size and context budget
    G->>G: final fence: cùng candidate, policy, exact URL, pinned address
    G->>P: POST, không redirect
    P-->>G: phản hồi hoặc từ chối
    alt từ chối tạm thời (429, 503, 500/502)
        G->>G: backoff có giới hạn, kiểm lại lease và policy
        G->>P: gửi lại, tối đa hai lần
    end
    alt từ chối dứt khoát và còn candidate khác
        G->>DB: FAILED_UNSENT cho candidate này
        G->>G: candidate kế tiếp dưới cùng deadline
    end
    G->>G: validate shape (dimension, indexes)
    G->>DB: SUCCEEDED, FAILED_UNSENT or UNCERTAIN
    G-->>C: result or explicit error
```

Trước khi bất kỳ dữ liệu nào rời khỏi tiến trình, gateway:

1. Đọc bản sửa đổi primary và các fallback có thứ tự cho mục đích. Kết quả là
   `MODEL_UNAVAILABLE` khi chưa có primary; caller đã ghim một bản sửa đổi chỉ
   nhận đúng bản đó, vì mô hình khác sẽ làm sai lệch ngân sách caller đã đo.
2. Áp dụng [chính sách xử lý](data-processing.md): caller hoặc tác vụ lập chỉ mục
   vẫn phải nắm giữ thẩm quyền của mình, mọi nguồn trong payload vẫn phải đọc
   được và các lớp dữ liệu của payload phải được phép cho lớp thực thi này.
   Nếu không, kết quả là `MODEL_PROCESSING_DENIED`. Chính sách được kiểm lại cho
   từng candidate trước khi gửi.
3. Bỏ qua candidate khai báo tường minh rằng thiếu capability cần thiết. Đây là
   bằng chứng cục bộ, nên không gọi nhà cung cấp và không tạo ledger entry.
4. Ghi nhận operation key bền vững của candidate đó trong ledger với trạng thái
   `MAY_HAVE_SENT`.
5. Kiểm tra payload theo `input_chars` của bản sửa đổi và, với các cuộc gọi của
   Assistant, theo ngân sách working context (`MODEL_INPUT_TOO_LARGE`).
6. Phân giải endpoint, yêu cầu mọi địa chỉ phân giải phù hợp lớp thực thi và ghim
   một địa chỉ cho kết nối đồng thời vẫn xác minh tên host HTTPS.
7. Ngay trước khi truyền, lặp lại các kiểm tra candidate, chính sách và đích đến,
   rồi chỉ cho phép `POST` đến scheme, host, port và path đã đăng ký.

SDK chạy với retries, fallbacks, caching, proxy từ môi trường và redirects đều
được tắt. Bản thân gateway chỉ thử lại một phản hồi *bị từ chối*: một từ chối
HTTP rõ ràng chứng minh nhà cung cấp đã trả lời mà không xử lý cuộc gọi (429
không kèm `insufficient_quota`, 503 và 500/502). 429 hoặc 503 là lời từ chối dứt
khoát; 500/502 được coi là tạm thời, dù nhà cung cấp về lý thuyết có thể đã sinh
kết quả trước khi lỗi, và việc thử lại có giới hạn chấp nhận rủi ro đó. Mỗi lần
thử lại chờ một backoff mũ ngắn, kiểm lại giới hạn thời gian và hàng rào chính
sách, và ở lại cùng bản sửa đổi, tối đa hai lần thử lại. Retry và candidate
fallback dùng chung một giới hạn thời gian. Timeout hoặc mất kết nối vẫn không
chắc chắn, kết thúc toàn bộ cuộc gọi và không bao giờ được gửi lại. Một từ chối
dứt khoát kết thúc candidate đó với `FAILED_UNSENT`; nếu còn candidate có thứ tự
khác, gateway có thể chuyển sang candidate đó. Các từ chối vĩnh viễn — vượt
context window, xác thực, quyền, yêu cầu sai, không tìm thấy, đầu vào không xử
lý được và chính sách nội dung — cũng dứt khoát: chúng kết thúc candidate và có
thể chuyển tiếp. Khi mọi candidate đều kết thúc mà không có kết quả, lỗi nhà
cung cấp cuối cùng được báo là `MODEL_INPUT_TOO_LARGE` hoặc
`MODEL_UNAVAILABLE`. Gateway kiểm tra phản hồi trước khi sử dụng: embedding phải
có đúng số chiều đã đăng ký và giá trị hữu hạn; reranker phải trả về các index
hợp lệ, khác nhau (`MODEL_INVALID_RESPONSE` trong trường hợp ngược lại).

## Fallback có thứ tự {#ordered-fallback}

Một khe có thể mang tối đa 16 bản sửa đổi fallback cho `LLM`, `VLM` hoặc
`RERANKER`. Platform operator thay thế toàn bộ danh sách có thứ tự một cách
nguyên tử bằng `PUT /api/cap/ai/admin/fallbacks/{purpose}` với body
`{"revisions": ["<first>", "<second>"]}`; danh sách rỗng xóa mọi fallback và
thay đổi được kiểm toán là `SET_FALLBACKS`. Mỗi bản sửa đổi phải khác nhau, đúng
mục đích, đang bật, cùng lớp thực thi với primary và có probe thành công còn
mới. Primary phải được gắn trước và luôn ở vị trí 0, nên không lặp lại trong
danh sách.

Khi gọi, gateway đọc primary và các fallback có thứ tự dưới một shared lock. Mỗi
candidate có operation key riêng, dẫn xuất từ mục đích, operation key của caller
và vị trí của candidate. Gateway chỉ chuyển sang candidate kế tiếp sau một kết
quả *chứng minh chưa gửi*:

- nhà cung cấp từ chối dứt khoát request, nên candidate được ghi
  `FAILED_UNSENT`; hoặc
- candidate khai báo cục bộ rằng thiếu capability cần thiết, nên không gọi nhà
  cung cấp và không tạo ledger entry.

Gateway không bao giờ chuyển tiếp sau `UNCERTAIN`, từ chối chính sách xử lý hoặc
thẩm quyền, từ chối ngân sách, xác thực payload, egress guard từ chối, hoặc một
bản sửa đổi bị caller ghim. `EMBEDDING` không bao giờ fallback: vector từ mô hình
khác không thể thỏa mãn revision đang hoạt động của chỉ mục. Fallback phải cùng
lớp thực thi, nên lỗi hosted không bao giờ âm thầm gửi dữ liệu sang dịch vụ nội
bộ hoặc ngược lại. Mọi retry và mọi candidate dùng chung một deadline của cuộc
gọi, và chỉ revision của candidate thành công được gắn vào kết quả.

## Hàng rào egress hai lớp {#two-layer-egress-guard}

Gateway kiểm tra method, origin, path, query và địa chỉ được ghim trong request
hook của HTTP client được inject. Hook cho phép request đúng tại API base path
hoặc bên dưới; client tắt proxy từ environment và redirect. Audit hook
`socket.connect` thứ hai bao phủ socket mở ngoài client đó; hook chỉ hoạt động
trong context hiện tại và không được kế thừa bởi thread mới. Allow-list là tập
địa chỉ đã xác thực cho cuộc gọi hiện tại. Mặc định
`AI_EGRESS_GUARD_MODE=enforce` chặn socket ngoài tập đó; `audit` chỉ ghi địa chỉ
và port rồi cho phép trong rollout có kiểm soát. Database fence tạm cho phép
chỉ địa chỉ và port đã phân giải của database. Socket hook không kiểm tra DNS
lookup hoặc UDP `sendto`, cũng không giới hạn kết nối từ thread con. Vẫn cần
`NetworkPolicy` ở container hoặc host làm ranh giới thứ ba. Xem
[cấu hình](../../reference/configuration.md#ai-services).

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
`MODEL_CALL_UNCERTAIN` mà không gửi lại. Fallback không phải là retry: đó là một
bản sửa đổi bất biến khác với key riêng, chỉ được thử sau một kết quả chứng minh
chưa gửi; một candidate không chắc chắn kết thúc cuộc gọi trước khi bất kỳ key
nào sau đó được ghi nhận. Việc lập chỉ mục gặp batch uncertain phải chờ người
dùng được cấp quyền xác nhận một lần thử mới, còn lượt Assistant kết thúc ở
`UNAVAILABLE` kèm `MODEL_CALL_UNCERTAIN`. Ledger ghi kết quả và các quan sát
token, không ghi nội dung prompt
([ADR 0010](../../adr/0010-model-operations-without-monetary-admission.md)).

## Giới hạn thời gian {#time-limits}

Mỗi cuộc gọi có một giới hạn thời gian do `cap-ai` và `cap-ai-worker` đọc khi
khởi động:

| Setting | Default | Allowed | Applies to |
| --- | --- | --- | --- |
| `AI_MODEL_TIMEOUT_SECONDS` | 18 | lớn hơn 0, tối đa 120 | Cuộc gọi tương tác: lượt Assistant, embedding truy vấn và reranking, probe `LLM` và `RERANKER` |
| `AI_MODEL_BACKGROUND_TIMEOUT_SECONDS` | 120 | lớn hơn 0, tối đa 180 | Cuộc gọi worker: embedding và mô tả ảnh trong khi lập chỉ mục, probe `EMBEDDING` và `VLM` |

Các giới hạn trên tuân theo ngân sách xung quanh: một lượt Assistant giữ lease
trong 200 giây trên toàn bộ cuộc gọi, còn tác vụ worker dừng sau 240 giây. Retry
và candidate fallback dùng chung một giới hạn; không bên nào được cấp thêm ngân
sách. Cuộc gọi vượt giới hạn sau khi đã gửi sẽ ở trạng thái `UNCERTAIN`, nên
giới hạn quá ngắn đối với nhà cung cấp chậm sẽ xuất hiện như probe không chắc
chắn và vấn đề lập chỉ mục;
[Nhà cung cấp chậm](../../tasks/administer/ai-models.md#slow-providers)
giải thích cách điều chỉnh.

## Thiết lập từ môi trường {#setting-up-from-the-environment}

Trên một stack thường xuyên được dựng lại, `scripts/seed-models.py` lặp lại
thiết lập Quản trị AI từ `.env.models`, một tệp riêng bị Git bỏ qua mà các dịch
vụ không đọc. Tệp này gọi cùng API quản trị như UI, nên xác thực endpoint,
mã hóa key, probe và audit log vẫn được áp dụng không thay đổi. Các khe có cùng
endpoint, execution và protocol dùng chung một provider; provider hoặc revision
đã tồn tại có cùng giá trị sẽ được tái sử dụng, và một khe chỉ được gắn sau khi
probe thành công. Script cũng kiểm tra mọi protocol và mục đích theo registry
trước lần ghi đầu tiên, và thoát khác 0 với khe không được hỗ trợ thay vì áp
dụng dở dang tệp.
[Trang tác vụ](../../tasks/administer/ai-models.md#set-up-models-from-the-environment)
liệt kê các biến.

## Ví dụ {#example}

Quản trị viên đăng ký một máy chủ Ollama nội bộ làm provider `LOCAL` tại địa chỉ
riêng, thêm revision `LLM` qua route `/v1` tương thích OpenAI, probe revision rồi
gắn nó vào `LLM`. Để dùng cùng server cho embedding, họ đăng ký route
`/v1/embeddings` bằng protocol `openai` và gắn revision `EMBEDDING` có dimension
768.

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
- Một khe chỉ chuyển sang bản sửa đổi có probe thành công còn mới, và mọi
  candidate fallback cũng vậy.
- Trước mỗi lần gửi, gateway kiểm tra lại gắn kết, thẩm quyền của caller và chính
  sách xử lý; quyết định đã được đưa ra trước đó không thể cấp quyền cho một
  lần gửi sau này.
- Một đích đến được lưu trữ chỉ được truy cập qua địa chỉ công cộng bằng HTTPS,
  đích nội bộ chỉ qua địa chỉ riêng hoặc loopback; không theo redirect. Một lớp
  bảo vệ ở mức socket hỗ trợ đích đã ghim và có thể enforce hoặc chỉ audit trong
  giai đoạn rollout.
- Fallback ở lại cùng lớp thực thi và chỉ chạy sau một kết quả chứng minh chưa
  gửi.
- Một operation có thể đã được gửi không bao giờ được gửi lại dưới cùng key.
- Mọi thay đổi registry, gắn slot, danh sách fallback, probe và thay đổi settings
  đều được kiểm toán cùng quản trị viên thực hiện.

## Giới hạn {#limits}

- Registry protocol hiện cung cấp `openai`, `groq`, `deepseek`, `ollama`,
  `vllm`, `huggingface`, `nvidia_nim`, `anthropic`, `gemini`, `cohere`,
  `jina_ai` và `infinity`; mỗi protocol chỉ phục vụ các mục đích được liệt kê.
- Protocol `ollama`, Hugging Face và Cohere hiện không phục vụ `EMBEDDING`; dùng
  protocol `openai` cho endpoint tương thích OpenAI của Ollama.
- Mỗi slot có một revision hoạt động, cộng tối đa 16 fallback có thứ tự cho
  `LLM`, `VLM` hoặc `RERANKER`; `EMBEDDING` không có fallback và không có
  fallback khác lớp thực thi.
- Fallback chỉ được chọn sau một kết quả chứng minh chưa gửi; một lần gửi không
  chắc chắn, từ chối chính sách hoặc revision bị ghim không bao giờ chuyển sang
  mô hình khác.
- Chỉ phản hồi bị từ chối mới được thử lại, tối đa hai lần mỗi candidate;
  timeout hoặc mất kết nối không bao giờ được gửi lại, và tăng time limit không
  bổ sung retries.
- Probe phải không cũ hơn `AI_MODEL_PROBE_MAX_AGE_SECONDS` (mặc định 30 ngày)
  khi gắn slot hoặc thêm fallback.
- Không thể đăng ký embedding có dimension trên 4.096.
- Master key có thể là danh sách xoay vòng phân tách bằng dấu phẩy; xoay bằng
  cách thêm key mới lên đầu và mã hóa lại mọi credential provider trước khi xóa
  key cũ. Xem
  [Thông tin xác thực và nhật ký vận hành mô hình](../../tasks/administer/ai-models.md#credentials-and-model-operation-logs).

## Liên quan {#related}

- [AI models and providers](../../tasks/administer/ai-models.md): đăng ký,
  probe, gắn, thêm fallback và điều chỉnh.
- [Data processing](data-processing.md): các lớp dữ liệu mà từng lớp thực thi
  được phép nhận.
- [Knowledge API: Model Gateway](../../reference/rag/api.md#model-gateway) và
  [RAG authorization](../../reference/rag/authorization.md#model-processing-policy).
- ADR [0010](../../adr/0010-model-operations-without-monetary-admission.md),
  [0011](../../adr/0011-python-intelligence-runtime.md),
  [0012](../../adr/0012-dynamic-provider-management.md),
  [0016](../../adr/0016-bounded-retry-of-rejected-model-responses.md) và
  [0017](../../adr/0017-provider-agnostic-model-gateway.md).
