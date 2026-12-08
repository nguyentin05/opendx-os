---
title: Mô hình và nhà cung cấp AI
description: Đăng ký nhà cung cấp mô hình lưu trữ hoặc nội bộ, liên kết các khe mô hình, kiểm soát dữ liệu gửi đi và điều chỉnh thời gian chờ.
diataxis: how-to
status: active
last_reviewed: 2026-12-08
source_reviewed: 2026-12-08
---

# Mô hình và nhà cung cấp AI

Mục tiêu: kết nối các dịch vụ AI với mô hình tổ chức lựa chọn và kiểm soát dữ
liệu được gửi đến chúng.

OpenDX-OS không cung cấp hay yêu cầu tự chạy mô hình. Tổ chức tự chọn mô hình
và chạy chúng: nhà cung cấp lưu trữ, nền tảng suy luận riêng hoặc runtime tự
lưu trữ. Bạn có thể đăng ký mọi endpoint nói giao thức trong
[Cấu hình mô hình trong Workspace](#configure-a-model-in-workspace).
Tổ chức cũng sở hữu phần cứng, khả năng mở rộng, xác thực và giấy phép mô hình.
Xem [Intelligence](../../concepts/intelligence/index.md) để biết thiết kế.

## Trước khi bắt đầu {#before-you-begin}

- Bạn cần platform role `role_operator`. Các trang này gọi người giữ role là
  *platform operator*. Chỉ role đó thấy **Quản trị AI** trong thanh bên
  ([Người dùng và vai trò](users-and-roles.md)). **Quản trị AI** là màn hình
  duy nhất cho mọi mục trong trang này.
- Các dịch vụ AI (`cap-ai` và `cap-ai-worker`) phải đang chạy trước mọi bước
  trong trang này. Để khởi động bằng `make ai-up`, xem
  [Cài đặt Compose](#compose-installation) ở cuối trang.
- Bạn cần base URL của nhà cung cấp và, với nhà cung cấp lưu trữ, API key. Để
  chạy mô hình trên máy chủ riêng, xem
  [Ví dụ: chạy mô hình nội bộ](#example-run-models-locally).

## Cấu hình mô hình trong Workspace {#configure-a-model-in-workspace}

Nền tảng có bốn *khe* mô hình. Mỗi khe giữ tối đa một mô hình đang hoạt động:

| Khe | Mục đích | Giao thức (**Giao thức**) | Bắt buộc? |
| --- | --- | --- | --- |
| LLM | Trả lời ứng dụng bằng Assistant và bằng chứng | `openai` (chat completions tương thích OpenAI) | Cho Assistant |
| EMBEDDING | Vector tương thích để lập chỉ mục và tìm kiếm | `openai` (embeddings tương thích OpenAI) | Cho chỉ mục sẵn sàng tìm kiếm ([ADR 0013](../../adr/0013-mandatory-embedding.md)) |
| VLM | Mô tả ảnh tùy chọn để lập chỉ mục | `openai` (chat tương thích OpenAI có đầu vào ảnh) | Không |
| RERANKER | Xếp hạng lại ứng viên tùy chọn | `cohere` (Cohere v1 rerank) hoặc `infinity` (Infinity rerank) | Không |

API chỉ nhận chính xác `openai`, `cohere` và `infinity`. Nhà cung cấp `openai`
không thể phục vụ RERANKER, còn nhà cung cấp `cohere` hoặc `infinity` chỉ phục vụ
RERANKER.

### Thêm nhà cung cấp lưu trữ và liên kết mô hình {#add-a-hosted-provider-and-bind-a-model}

1. Đăng nhập với tư cách platform operator và chọn **Quản trị AI** trong thanh
   bên.
2. Trong **Nhà cung cấp**, điền biểu mẫu:

    | Trường | Nhập |
    | --- | --- |
    | **Tên** (name) | Tên bạn dễ nhận ra, ví dụ tên nhà cung cấp |
    | **Điểm kết nối** (endpoint) | API base URL chính xác của nhà cung cấp, ví dụ `https://api.openai.com/v1` |
    | **Nơi xử lý** (where processing runs) | **Bên ngoài** (hosted, `HOSTED`) |
    | **Giao thức** (protocol) | `openai`, hoặc `cohere` hoặc `infinity` cho reranker |
    | **Khóa API** (API key) | API key của nhà cung cấp |

3. Chọn **Thêm nhà cung cấp** (add provider). Kết quả mong đợi: **Đã lưu thay
   đổi.** và nhà cung cấp xuất hiện dưới biểu mẫu với dạng *name* · *endpoint*.
   Key được mã hóa và không bao giờ hiển thị lại.
4. Trong **Mô hình**, chọn nhà cung cấp tại **Nhà cung cấp**, rồi điền
   **Tên mô hình ở nhà cung cấp** (tên mô hình chính xác của nhà cung cấp) và
   **Mục đích** (purpose: `LLM`, `EMBEDDING`, `VLM` hoặc `RERANKER`). Với
   EMBEDDING, đặt **Số chiều** (dimension) bằng độ dài vector thực tế của mô
   hình. **Ký tự đầu vào tối đa** (input characters, mặc định 24.000, phạm vi
   1–4.000.000) và **Token đầu ra tối đa** (output tokens, mặc định 1.024,
   phạm vi 1–65.536) là giới hạn tùy chọn.
5. Chọn **Đăng ký mô hình** (register model). Kết quả mong đợi: mô hình xuất
   hiện dưới dạng *purpose* · *name*. Đăng ký mô hình cũng tạo **deployment**
   đầu tiên cho nhà cung cấp đã chọn. Mở **Chi tiết** (details) trên mô hình để
   quản lý các deployment bổ sung
   ([Quản lý deployment](#manage-deployments)).
6. Cạnh mô hình, chọn **Kiểm tra bằng dữ liệu mẫu** (test with sample data).
   Probe chỉ dành cho admin và gửi một đầu vào mẫu cố định. Nút **Probe** ở dòng
   mô hình kiểm tra toàn bộ bản sửa đổi; mỗi dòng deployment trong **Chi tiết**
   có **Probe** riêng để chỉ kiểm tra deployment đó. Kết quả mong đợi:
   **Kết quả kiểm tra:** `SUCCEEDED`.
    - `UNCERTAIN`: request đã được gửi nhưng không nhận được câu trả lời hợp
      lệ. Kiểm tra tên mô hình, API key và time limit
      ([Nhà cung cấp chậm](#slow-providers)). Log `cap-ai` ghi HTTP status của
      nhà cung cấp.
    - `FAILED_UNSENT`: không có gì được gửi. Kiểm tra nhà cung cấp đã bật và
      endpoint hợp lệ.
7. Trước khi liên kết mô hình lưu trữ: liên kết gửi dữ liệu người dùng nhập
   (`QUERY`) cho nhà cung cấp ngay lập tức. Nội dung tài liệu vẫn ở nội bộ đến
   khi bạn bật switch ở bước 8
   ([Dữ liệu được gửi đến mô hình lưu trữ](#what-is-sent-to-a-hosted-model)).
   Trong **Mô hình đang hoạt động**, chọn mô hình trong danh sách của khe. Khe
   của một bản sửa đổi dùng được khi có ít nhất một deployment đang bật và nhà
   cung cấp của nó đang bật; cột **Deployments** trong registry hiển thị số
   deployment đang bật và phạm vi `LOCAL` / `HOSTED`. Chỉ liên kết mô hình có
   probe kết thúc `SUCCEEDED`; màn hình không tự ép
   điều này. Kết quả mong đợi: **Đã lưu thay đổi.** Với mô hình lưu trữ,
   thông báo: **Prompt và tài liệu được bật sẽ được gửi tới** *provider*.
8. Quyết định loại tri thức nào được gửi đến mô hình lưu trữ: xem
   [Dữ liệu được gửi đến mô hình lưu trữ](#what-is-sent-to-a-hosted-model).

Sau đó xác nhận mục đích hoạt động tại nơi người dùng sử dụng:

- Với **LLM**, đặt câu hỏi cho Assistant cần `search_knowledge`. Xác minh câu
  trả lời có cơ sở kèm citation có thể mở.
- Với **EMBEDDING**, lập chỉ mục tài liệu và xác minh
  `embedded_chunks == total_chunks`. Chạy hybrid search với một cách diễn đạt
  khác và xác nhận thao tác EMBEDDING truy vấn thành công và tài liệu mong đợi
  được truy xuất.
- Với **VLM**, lập chỉ mục PDF có một hình dễ nhận ra. Xác minh thao tác VLM
  thành công và caption `vlm-picture` mô tả hình đã lưu.
- Với **RERANKER**, chạy hybrid search với nhiều ứng viên. Xác minh thao tác
  RERANKER thành công và thứ tự kết quả tuân theo thứ hạng.

**Lượt gọi mô hình gần đây** ở cuối màn hình liệt kê từng lệnh gọi kèm mục
đích, state và số token đã xác nhận.

### Quản lý deployment {#manage-deployments}

Một bản sửa đổi có thể đến nhà cung cấp qua nhiều **deployment** — bản sao, biến
thể endpoint hoặc các API key khác nhau — và có thể trộn nhà cung cấp `LOCAL`
và `HOSTED` dưới cùng một bản sửa đổi. Mở **Chi tiết** trên mô hình để xem từng
deployment với nhà cung cấp, nơi xử lý (`LOCAL` / `HOSTED`), trạng thái, tên mô
hình, weight, priority và giới hạn request/token.

Trạng thái của một dòng deployment là một trong:

- **Đang bật** (enabled): có thể phục vụ.
- **Đã tắt** (disabled): switch của chính deployment đang tắt.
- **Provider đang tắt** (provider disabled): nhà cung cấp của nó đang tắt.
- **Provider đã xóa** (provider deleted): nhà cung cấp của nó không còn tồn tại.
  Dòng vẫn hiển thị để bạn thấy vì sao một bản sửa đổi mất deployment.

Để thêm deployment, mở **Chi tiết** và chọn **+ Thêm deployment**. Chỉ những
nhà cung cấp tương thích giao thức và chưa được gắn vào bản sửa đổi này được
đưa ra: `RERANKER` nhận `cohere` và `infinity`; `LLM`, `EMBEDDING` và `VLM`
nhận `openai`. Nhà cung cấp đang tắt được đánh dấu `(đang tắt)`. Điền nhà cung
cấp, **model name tại provider** tùy chọn và các điều khiển định tuyến, rồi
chọn **Lưu deployment**.

**model name tại provider** ghi đè tên gửi lên upstream. Để trống để gửi tên
bản sửa đổi; khi đó dòng hiển thị **Theo tên revision**. Dùng nó khi hai host
đặt tên khác nhau cho cùng một mô hình, ví dụ `llama3.3:70b` trên Ollama và
`meta-llama/Llama-3.3-70B-Instruct-Turbo` trên Together.

**Priority** và **weight** điều khiển định tuyến: priority nhỏ hơn được thử
trước, weight cân bằng tải giữa các deployment khả dụng.

Để sửa deployment, chọn **Sửa** trên dòng của nó. Để tạm dừng mà không xóa,
dùng switch (**Bật deployment**). Để xóa, chọn **Xóa** và xác nhận. Xóa
deployment đang bật cuối cùng sẽ cảnh báo rằng khe sẽ không khả dụng.

!!! note "Để trống giới hạn để giữ giá trị hiện tại"
    Trong biểu mẫu sửa, **RPM** hoặc **TPM** để trống sẽ giữ giới hạn hiện tại
    của deployment; API chưa hỗ trợ xóa giới hạn về không giới hạn. Để đặt giới
    hạn khác, nhập giá trị mới.

Cột **Triển khai hiện tại** trên các bảng thao tác hiển thị bản sửa đổi của mỗi
lượt gọi cùng cấu hình deployment đang bật hiện tại. Ledger không ghi deployment
đã phục vụ một lượt gọi lịch sử, nên cột này phản ánh cấu hình hiện tại, không
phải deployment đã phục vụ lượt gọi đó.

### Đăng ký nhà cung cấp nội bộ {#register-a-local-provider}

Làm theo các bước tương tự với những khác biệt sau:

- Đặt **Nơi xử lý** thành **Nội bộ** (`LOCAL`) và để **Khóa API** trống trừ khi
  runtime yêu cầu.
- Endpoint có thể dùng HTTP hoặc HTTPS và phải resolve tới địa chỉ private hoặc
  loopback mà cả hai container AI đều truy cập được. Xem
  [Mạng riêng](#private-networking-and-provider-registration) để biết giá trị
  Ollama và Infinity.

### Quy tắc endpoint {#endpoint-rules}

Không cần environment allowlist hoặc triển khai lại để đăng ký base URL.

- Nhà cung cấp lưu trữ yêu cầu HTTPS và phải resolve tới địa chỉ globally
  routable. Nhà cung cấp nội bộ cho phép HTTP hoặc HTTPS và phải resolve tới địa
  chỉ private hoặc loopback.
- Hostname có thể đăng ký trước khi DNS hoặc service sẵn sàng, nhưng mỗi dispatch
  đều xác thực resolution thực tế.
- Gateway ghim địa chỉ đã xác thực cho mỗi thao tác, xác minh identity host
  HTTPS và từ chối redirect, metadata services, địa chỉ non-unicast và mixed DNS
  answers.
- Endpoint vi phạm quy tắc bị từ chối với
  **Cấu hình không hợp lệ hoặc điểm kết nối không an toàn.**
- Để thay đích đến, đăng ký nhà cung cấp và revision mô hình mới.

### Thay đổi, dừng hoặc xóa mô hình {#change-stop-or-remove-a-model}

- **Dừng mọi dispatch qua nhà cung cấp cùng lúc:** mở rộng nhà cung cấp trong
  **Nhà cung cấp**, bỏ **Đang bật** (enabled), rồi chọn **Lưu nhà cung cấp**
  (save provider). Tại cùng vị trí, **Thay khóa API** thay key còn **Xóa khóa
  đã lưu** xóa key.
- **Tắt một mục đích:** chọn **Tắt** (off) trong khe tương ứng dưới
  **Mô hình đang hoạt động**. Runtime đã dừng giữ binding, còn các thao tác
  thất bại vì không khả dụng.
- **Chuyển mô hình embedding:** đăng ký mô hình mới với dimension đầu ra thực tế
  và liên kết. Tài liệu không tương thích tạm thời biến mất khỏi tìm kiếm;
  dispatcher embed lại các chunk đã lưu và tài liệu quay lại tìm kiếm ngay khi
  chỉ mục hoàn tất.

Tải lên và cài đặt ứng dụng có thể hoàn tất trước khi mô hình embedding được
liên kết. Các indexing job chờ cho đến khi có mô hình EMBEDDING đang hoạt động.
Nếu mô hình lưu trữ, job theo từng loại tài liệu chờ thêm khi switch của nó
được bật; mô hình nội bộ không cần switch. **Lỗi đánh chỉ mục ứng dụng**
(application indexing errors) liệt kê tài liệu ứng dụng thất bại; chọn
**Thử lại** *app* / *source* để đưa một tài liệu vào hàng đợi.

Assistant yêu cầu LLM đang hoạt động. Không có hosted fallback tự động: không
tự động chọn public-cloud route và bạn không cần liên kết mọi khe. Không có
VLM thì tài liệu được lập chỉ mục không có picture caption. Không có reranker
thì tìm kiếm giữ ranking fusion hiện tại.

### Xác định điều kiện rerank score (tùy chọn) {#qualify-rerank-scores-optional}

Reranking sắp thứ tự ứng viên; mặc định không loại ứng viên nào vì raw score
chỉ có ý nghĩa với mô hình tạo ra nó. Để loại bằng chứng có điểm dưới relevance
floor, hiệu chỉnh chính xác revision reranker đã liên kết. Đặt
`AI_RERANK_CALIBRATION` thành JSON object ánh xạ revision UUID bất biến tới
floor đó, ví dụ
`AI_RERANK_CALIBRATION='{"<reranker-revision-uuid>": 0.42}'`, rồi tạo lại
`cap-ai` (cho search và Assistant) và `cap-ai-worker` nếu service rerank.

Floor chỉ áp dụng khi nhà cung cấp chấm mọi ứng viên được gửi. Khi tập score
bị thiếu, chỉ trả một phần, không hữu hạn hoặc revision không có mục, thứ tự
rank-only được giữ và operation log ghi là fallback. Không có threshold tích
hợp và không có giá trị dùng chung cho mọi mô hình: hiệu chỉnh từng mô hình trên
dữ liệu của bạn, xem xét ảnh hưởng trước khi tin cậy và xóa mục để tắt qualification.

## Dữ liệu được gửi đến mô hình lưu trữ {#what-is-sent-to-a-hosted-model}

!!! warning "Câu hỏi của người dùng được gửi tới nhà cung cấp ngay khi bạn liên kết mô hình lưu trữ"
    Liên kết mô hình lưu trữ vào một khe là quyết định gửi prompt đến nhà cung
    cấp đó. Dữ liệu người dùng nhập như câu hỏi và văn bản tìm kiếm (`QUERY`)
    được gửi ngay. Không cần thêm switch hoặc approval. Chỉ nội dung tài liệu
    có switch.

Nền tảng phân loại dữ liệu trong mỗi model call thành ba lớp:

| Lớp | Là gì | Gửi đến mô hình lưu trữ khi |
| --- | --- | --- |
| `QUERY` | Dữ liệu người dùng nhập: câu hỏi, tìm kiếm hoặc tin nhắn đầu tiên dùng làm tiêu đề cuộc trò chuyện | Luôn gửi, khi mô hình lưu trữ được liên kết |
| `PERSONAL` | Nội dung từ hoặc suy ra từ tài liệu Personal Library của người dùng | **Tri thức cá nhân** bật |
| `APPLICATION` | Nội dung từ hoặc suy ra từ knowledge source của ứng dụng | **Tri thức ứng dụng** bật |

Hai switch nằm trong **Chính sách xử lý dữ liệu** (data processing policy) trong
**Quản trị AI**:

- **Tri thức cá nhân** (personal knowledge, `allow_hosted_personal`)
- **Tri thức ứng dụng** (application knowledge, `allow_hosted_application`)

Cả hai mặc định tắt. Chọn checkbox để bật lớp tương ứng. Mỗi switch áp dụng cho
tất cả bốn mục đích, mọi ứng dụng và revision mô hình, nên revision hoặc nhà
cung cấp lưu trữ mới không cần approval mới. Mô hình nội bộ không cần switch.

Một lệnh gọi có thể mang nhiều lớp, ví dụ câu hỏi kèm đoạn truy xuất từ tài liệu
cá nhân và tài liệu ứng dụng. Mọi lớp trong lệnh gọi phải được phép; một lớp bị
từ chối chặn toàn bộ lệnh gọi. Quy tắc deny trong processing policy chặn lệnh
gọi ngay cả đến mô hình nội bộ, và lệnh gọi nội bộ vẫn cần caller hoặc indexing
job đang có quyền truy cập. Đăng ký nhà cung cấp chỉ chọn đích đến; không cấp
quyền gửi dữ liệu cá nhân hoặc ứng dụng.

Khi embedding model lưu trữ đang hoạt động không thể nhận một lớp,
**Quản trị AI** hiển thị cảnh báo như
**Tài liệu cá nhân đang chờ: bật Tri thức cá nhân…**. Lập chỉ mục bị từ chối
chờ với `MODEL_PROCESSING_DENIED` và tiếp tục khi lớp được bật. Tắt lớp không
xóa tài liệu, vector hoặc lịch sử đã lập chỉ mục. Xem
[Data processing](../../concepts/intelligence/data-processing.md) và
[ADR 0014](../../adr/0014-global-model-processing-policy.md).

## Thiết lập mô hình từ môi trường {#set-up-models-from-the-environment}

Trên demo hoặc test stack thường xuyên được xây lại, `scripts/seed-models.py`
lặp lại thiết lập trên từ environment variables thay vì UI. Đây là helper, không
phải nguồn cấu hình: script gọi cùng AI Management API như UI, nên xác thực
endpoint, mã hóa credential, probe và audit log không thay đổi, còn thay đổi
sau đó trong UI được giữ nguyên. Trong cài đặt thực, dùng UI: script đăng nhập
qua cơ chế demo.

**Cách đăng nhập.** Script đăng nhập với `AI_SEED_ADMIN` (mặc định
`quan.tri`), tài khoản phải giữ `role_operator`. Script dùng mật khẩu trong
`DEMO_PASSWORD` và thông tin đăng nhập administrator Keycloak
(`KEYCLOAK_ADMIN`, `KEYCLOAK_ADMIN_PASSWORD`), tất cả được đọc từ `.env` hoặc
shell. Với administrator login, script thêm tạm một Keycloak client cho phép
đăng nhập bằng script rồi xóa client sau. Vì vậy mật khẩu Keycloak của tài khoản
phải bằng `DEMO_PASSWORD`.

**Tài khoản demo.** `scripts/seed-demo.py seed` tạo tổ chức demo: sáu tài khoản
Keycloak với mật khẩu `DEMO_PASSWORD`, gồm `quan.tri` với `role_operator`,
`role_auditor` và `role_hr_admin`; ba phòng ban; và các role của họ. Chỉ chạy
trên demo installation, không bao giờ trên stack chứa dữ liệu thực.

**Biến.** Với mỗi khe `LLM`, `EMBEDDING`, `VLM` và `RERANKER`, đặt:

| Biến | Giá trị |
| --- | --- |
| `AI_<SLOT>_MODEL` | Tên mô hình nhà cung cấp phục vụ; khe không có giá trị sẽ bị bỏ qua |
| `AI_<SLOT>_ENDPOINT` | Base URL của nhà cung cấp; `HOSTED` yêu cầu HTTPS |
| `AI_<SLOT>_EXECUTION` | `HOSTED` hoặc `LOCAL` |
| `AI_<SLOT>_PROTOCOL` | `openai`, `cohere` hoặc `infinity` |
| `AI_<SLOT>_API_KEY` | Tùy chọn; không bao giờ in ra |
| `AI_EMBEDDING_DIMENSION` | Độ dài vector; bắt buộc với `EMBEDDING` |
| `AI_<SLOT>_INPUT_CHARS`, `AI_<SLOT>_OUTPUT_TOKENS` | Tùy chọn (API mặc định 24.000 và 1.024) |
| `AI_ALLOW_HOSTED_PERSONAL`, `AI_ALLOW_HOSTED_APPLICATION` | Tùy chọn, `true` hoặc `false`; đặt hai switch |

Các biến nằm trong riêng `.env.models`, không nằm trong `.env`: sao chép
`.env.models.example` rồi điền các khe sử dụng. Git bỏ qua `.env.models` vì nó
chứa API key và các dịch vụ không đọc nó. Biến export trong shell ghi đè file,
còn `--env-file` chọn file khác.

Chạy các lệnh sau từ thư mục gốc repository:

```bash
cp .env.models.example .env.models   # sau đó điền các khe bạn dùng
scripts/seed-demo.py seed            # chỉ demo: tạo tài khoản admin
scripts/seed-models.py --dry-run     # cho biết điều gì sẽ thay đổi
scripts/seed-models.py
```

Kết quả mong đợi: mỗi khe bạn đặt sẽ được liên kết. Các khe có cùng endpoint,
execution và protocol dùng chung một nhà cung cấp; revision nhà cung cấp hoặc
mô hình đã tồn tại cùng giá trị được tái sử dụng. Khe chỉ được liên kết sau khi
probe thành công. Chạy lại script với cùng biến không thay đổi gì. API key không
bao giờ được in ra.

Nếu probe thất bại, khe giữ binding hiện tại (hoặc để trống) và script thoát
không-zero. Revision mô hình mới vẫn được đăng ký, chưa liên kết.

## Ngữ cảnh làm việc của Assistant {#assistant-working-context}

Trong **Quản trị AI**, dưới **Cấu hình trợ lý** (Assistant settings), đặt
**Giới hạn ngữ cảnh làm việc (token)** thành số nguyên từ 4.096 đến 1.048.576,
rồi chọn **Lưu giới hạn ngữ cảnh** (save). Mặc định toàn cài đặt là 16.384 input
tokens. Chọn giới hạn khớp với cửa sổ thật của mô hình và còn chỗ cho
`output_tokens` đã cấu hình cùng overhead của nhà cung cấp.

Assistant đếm instructions, messages và tool schemas được cung cấp cho lời gọi đó, sau khi serialize, bằng model metadata
đi kèm và local tokenizer cho mô hình đã xác minh khi có. Nó dành chỗ cho output
và framing khi biết model window. Còn lại, nó ước lượng từ byte UTF-8 đã serialize
và framing overhead. Ước lượng có thể khác tokenizer của nhà cung cấp. Giới hạn
JSON chính xác `input_chars` của revision mô hình và `output_tokens` vẫn áp dụng.
Nếu nhà cung cấp từ chối request sau khi dữ liệu có thể đã được gửi, gateway ghi
thao tác là uncertain và không gửi lại. Xem
[Assistant behavior](../../reference/rag/answers.md).

Cùng bản ghi `PATCH /api/cap/ai/admin/assistant-settings` lưu các giới hạn agent
đã xác thực:

| Cài đặt | Mặc định | Phạm vi | Tác dụng |
| --- | --- | --- | --- |
| `tool_inline_result_max_bytes` | 1.024 | 128–65.536 | Kết quả tool đã hoàn tất ở mức này hoặc nhỏ hơn được tái sử dụng nguyên văn; kết quả lớn hơn được lưu dưới dạng stub gọn |
| `max_tool_calls_per_turn` | 2 | 1–16 | Số lần gọi tool được cung cấp và thực thi tuần tự, mỗi bước một lần, trước khi model phải trả lời không kèm schema tool |
| `recursion_limit` | 12 | 4–40 | Số superstep LangGraph cho một lượt; giới hạn thấp hơn dừng vòng lặp sớm hơn |
| `tool_retrieval_limit` | 5 | 1–20 | Số đoạn mà một tìm kiếm tri thức có thể trả về |
| `compaction_trigger_ratio` | 0,80 | 0,50–0,95 | Tỷ lệ của một trong hai giới hạn đầu vào bắt đầu compaction |
| `compaction_target_ratio` | 0,50 | 0,20–0,75 | Tỷ lệ của một trong hai giới hạn đầu vào nhắm tới sau compaction; phải nhỏ hơn trigger |

Lượt hiện tại luôn nhận toàn bộ kết quả tool, và các lần gọi tool được thực thi
tuần tự. Đặt `recursion_limit` đủ cao cho giới hạn gọi tool: mỗi lần gọi tool
tốn hai bước graph, nên mức tối thiểu là `2 × max_tool_calls_per_turn + 2`.
Cặp mặc định (2 lần gọi, 12 bước) nhất quán, và cơ sở dữ liệu cùng API thực
thi bất biến này. Bản ghi assistant settings chỉ ghi được qua các cột được cấp
quyền hẹp.

Compaction chạy nền sau khi lượt được lưu, dưới lock theo từng cuộc trò chuyện
và compare-and-set trên con trỏ summary; lượt tiếp theo vẫn được `fit_memory`
đồng bộ giới hạn. Một tìm kiếm tri thức chỉ đọc có thể tái sử dụng ledger entry
metadata trong một giờ sau khi kiểm tra lại quyền, active version, readiness và
citation.

## Nhà cung cấp chậm {#slow-providers}

Mỗi model call có time limit. Mô hình lưu trữ có thể chậm hơn đáng kể so với
mặc định, còn free hosted tier thường chậm nhất: một số embedding model mất 35
đến 45 giây mỗi lệnh gọi. Lệnh gọi vượt giới hạn được ghi là uncertain và không
bao giờ gửi lại. Triệu chứng gồm:

- synthetic probe kết thúc `UNCERTAIN`;
- indexing dừng với `MODEL_CALL_UNCERTAIN` và chờ authorized retry bằng
  `accept_uncertain`;
- Assistant trả `UNAVAILABLE` với `MODEL_CALL_UNCERTAIN` nếu một model call có
  thể đã được gửi và kết quả không rõ.

Ngược lại, nhà cung cấp trả lời bằng một từ chối — 429 không kèm
`insufficient_quota`, 503, hoặc 500/502 — được thử lại tối đa hai lần với
backoff ngắn, tất cả trong giới hạn thời gian của cuộc gọi, trước khi thất bại
thành `MODEL_UNAVAILABLE`; cuộc gọi bị từ chối được ghi là chưa gửi, nên việc
lập chỉ mục có thể thử lại sau. Synthetic probe chỉ gửi một lần và không được
thử lại. Một từ chối vì vượt context window thất bại ngay thành
`MODEL_INPUT_TOO_LARGE`.

| Tùy chọn | Mặc định | Phạm vi | Áp dụng cho |
| --- | --- | --- | --- |
| `AI_MODEL_TIMEOUT_SECONDS` | 18 | trên 0, tối đa 120 | Interactive calls: câu trả lời Assistant, query embedding và reranking trong search, và probe LLM/RERANKER |
| `AI_MODEL_BACKGROUND_TIMEOUT_SECONDS` | 120 | trên 0, tối đa 180 | Worker calls: embedding và picture captions trong indexing, và probe EMBEDDING/VLM |

!!! note "Probe EMBEDDING thành công không chứng minh search hoạt động"
    Probe EMBEDDING dùng background limit (mặc định 120 giây), nhưng query
    embedding trong search tương tác, kể cả search mà Assistant gọi, dùng
    interactive limit (mặc định 18 giây). Đặt `AI_MODEL_TIMEOUT_SECONDS` trên độ trễ của embedding model:
    nếu mô hình trả lời trong 45 giây, dùng 60.

Để thay đổi giới hạn:

1. Tại thư mục gốc repository, sửa `AI_MODEL_TIMEOUT_SECONDS` và
   `AI_MODEL_BACKGROUND_TIMEOUT_SECONDS` trong `.env`, hoặc trong file mà
   `AI_ENV_FILE` đặt tên nếu AI settings được giữ riêng.
2. Chạy `make ai-up`. Lệnh chạy `docker compose up -d`, tạo lại `cap-ai` và
   `cap-ai-worker` với giá trị mới. Để tạo lại chỉ hai dịch vụ:

    ```bash
    docker compose -p "${COMPOSE_PROJECT_NAME:-opendx-os-ai}" -f compose.yaml -f compose.rag.yaml \
      up -d cap-ai cap-ai-worker
    ```

    Nếu AI settings nằm trong file khác, thêm
    `--env-file .env --env-file <file>`.

Kết quả mong đợi: cả hai dịch vụ khởi động. Chúng đọc cả hai setting khi khởi
động và từ chối khởi động nếu giá trị ngoài phạm vi. Upper bounds tuân theo các
time budget khác: một lượt Assistant phải kết thúc trong 200 giây trên mọi
lệnh gọi, còn worker task dừng sau 240 giây. Tăng limit không thêm retry.

Thao tác uncertain không bao giờ được replay. Chỉ dùng documented authorized
retry, với `accept_uncertain` nơi ingestion surface yêu cầu; các retry bị giới
hạn, không lặp vô hạn. Xem
[RAG authorization](../../reference/rag/authorization.md#model-processing-policy)
và [Verification](../../contribute/verification.md).

## Credential và log thao tác mô hình {#credentials-and-model-operation-logs}

Đặt một Fernet key trong `AI_MODEL_MASTER_KEY` cho API và worker. Deployment
helper tạo key. Lưu key ngoài database và backup riêng khỏi database backups.
UI xóa secrets đã gửi và chỉ báo có credential hay không. Để rotate master key,
tắt nhà cung cấp, làm AI services yên tĩnh, giữ an toàn backup và key cũ, cập
nhật deployment key, thay credential từng nhà cung cấp qua **Quản trị AI** rồi
bật lại dispatch.

**Lượt gọi mô hình gần đây** hiển thị kết quả an toàn và confirmed token
observations. Thao tác bền bỉ mà kết quả mạng uncertain không đủ điều kiện replay.
Xem [Model Gateway](../../reference/rag/api.md#model-gateway).

## Ví dụ: chạy mô hình nội bộ {#example-run-models-locally}

`deploy/examples/model-serving/` là ví dụ tham khảo để thử tính năng AI trên một
host, không phải thành phần OpenDX-OS. Nó chứa hai Compose project độc lập không
phải service trong `compose.yaml` hoặc `compose.rag.yaml`. Nền tảng và dịch vụ AI
khởi động mà không cần chúng. Mỗi project chạy một upstream runtime không sửa
đổi:

| Runtime | Project | Phục vụ | Image mặc định |
| --- | --- | --- | --- |
| Ollama | `opendx-model-ollama` | LLM, EMBEDDING, VLM qua API tương thích OpenAI | `ollama/ollama:0.40.19` |
| Infinity Python/v2 | `opendx-model-infinity` | RERANKER qua `/rerank` | `michaelf34/infinity:0.0.80-cpu` |

Bạn không cần Infinity để dùng Ollama. Kiểm tra license của mọi mô hình được
chọn ([Giấy phép mô hình](#model-licenses)).

### Chạy Ollama {#run-ollama}

Khởi động project và pull các mô hình đã chọn:

```bash
cd deploy/examples/model-serving/ollama
cp .env.example .env
docker compose up -d
docker compose exec ollama ollama pull <chosen-llm>
docker compose exec ollama ollama pull <chosen-embedding-model>
docker compose exec ollama ollama pull <chosen-vlm>   # optional
docker compose exec ollama ollama list
```

Kết quả mong đợi: `ollama list` hiển thị các mô hình đã pull.

Project mặc định publish `127.0.0.1:11434` và đặt `OLLAMA_NO_CLOUD=1` để chỉ
dùng local weights. Không thay mô hình bằng cloud alias. Mô hình lưu trong
volume `ollama-models`. Chỉ publish host interface khác theo
[Mạng riêng](#private-networking-and-provider-registration).

Để dừng, khởi động hoặc xóa project:

```bash
docker compose stop
docker compose start
docker compose down       # giữ named volume
docker compose down -v    # xóa cached weights
```

Dùng cùng file cho mọi lệnh lifecycle GPU:

```bash
docker compose -f compose.yaml -f compose.gpu.yaml up -d
docker compose -f compose.yaml -f compose.gpu.yaml stop
docker compose -f compose.yaml -f compose.gpu.yaml start
```

### Chạy Infinity v2 để reranking {#run-infinity-v2-for-reranking}

Reranker đã chọn là bắt buộc. `INFINITY_MODEL_ID` rỗng thất bại trước khi
container khởi động, nên không tự tải gì. Hãy đặt giá trị, khởi động project
và kiểm tra health:

```bash
cd deploy/examples/model-serving/infinity
cp .env.example .env
# sửa .env: INFINITY_MODEL_ID=<model-id-or-local-path>
docker compose up -d
docker compose logs -f infinity
curl http://127.0.0.1:7997/health
curl http://127.0.0.1:7997/models
```

Kết quả mong đợi: `/health` trả lời và `/models` liệt kê mô hình đã chọn.
Runtime chỉ lấy mô hình đó trong lần khởi động đầu và cache trong `/app/.cache`
trong volume `infinity-models`. Lần khởi động sau tái sử dụng cache.

- Image `0.0.80-cpu` chỉ được publish cho `linux/amd64`. Trên arm64, đặt
  `INFINITY_IMAGE=michaelf34/infinity:0.0.80` (cùng release, CPU-only PyTorch
  trên arm64), hoặc chạy image amd64 bằng emulation.
- Cho offline start từ cache đã ấm, thêm `HF_HUB_OFFLINE=1` vào service
  environment trong local Compose override và xác minh không có fetch.
- Để ghim revision mô hình, thêm tham số `--revision <commit>` được hỗ trợ vào
  service command trong local override.
- Để dùng artifacts nội bộ, mount thư mục và đặt `INFINITY_MODEL_ID` bằng đường
  dẫn mounted.

Project đặt `INFINITY_TRUST_REMOTE_CODE=false`; không bật remote model code.
Lifecycle và lệnh GPU giống Ollama, với `-f compose.gpu.yaml` chọn CUDA image và
`--device cuda`.

### Mạng riêng và đăng ký nhà cung cấp {#private-networking-and-provider-registration}

Publication host mặc định chỉ loopback. Điều đó phù hợp với diagnostics từ
host, không phù hợp với AI services: trong `cap-ai` và `cap-ai-worker`,
`localhost` và `127.0.0.1` là chính container.

1. Chọn địa chỉ private hai container có thể truy cập. Trên một host, bind địa
   chỉ private host hoặc bridge thật; trên server khác, bind private interface
   hoặc VPN và chỉ cho phép client đã cấp quyền. Đặt
   `OLLAMA_BIND_ADDRESS` hoặc `INFINITY_BIND_ADDRESS` và, nếu cần, host port,
   rồi tạo lại project (`docker compose up -d`).
2. Hạn chế ingress bằng host firewall hoặc private network. Docker-published
   ports có thể vượt frontend firewall, nên xác minh listener thực tế thay vì
   giả định proxy bảo vệ.
3. API runtime không phải authentication boundary mặc định. Không publish ra
   public. Với remote access xác thực, dùng authenticated TLS proxy hoặc VPN
   được quản lý riêng; repository này không cung cấp hai thứ đó.

Chạy diagnostics có giới hạn từ cả hai AI services, thay địa chỉ. Chúng chứng
minh kết nối; không phải dispatch path.

```bash
# Từ thư mục gốc repository. Nếu AI stack dùng env file tùy chỉnh, truyền cùng --env-file.
docker compose -p "${COMPOSE_PROJECT_NAME:-opendx-os-ai}" -f compose.yaml -f compose.rag.yaml exec cap-ai \
  python -c "from urllib.request import urlopen; print(urlopen('http://<private-host>:11434/api/version', timeout=5).read().decode())"
docker compose -p "${COMPOSE_PROJECT_NAME:-opendx-os-ai}" -f compose.yaml -f compose.rag.yaml exec cap-ai-worker \
  python -c "from urllib.request import urlopen; print(urlopen('http://<private-host>:11434/api/version', timeout=5).read().decode())"
```

Dùng `http://<private-host>:7997/health` cho Infinity. Probe thành công từ một
service không chứng minh đường khác. Ollama `/api/version` chứng minh server
đang chạy, không chứng minh mô hình đã tải; Infinity `/health` khả dụng sau khi
startup tải mô hình đã chọn.

Sau đó đăng ký provider và mô hình như trong
[Cấu hình mô hình trong Workspace](#configure-a-model-in-workspace), với:

| Khe | Nhà cung cấp | **Nơi xử lý** | **Giao thức** | **Điểm kết nối** | Mô hình |
| --- | --- | --- | --- | --- | --- |
| LLM | Ollama | **Nội bộ** (`LOCAL`) | `openai` | `http://<private-host>:11434/v1` | mô hình chat có tool |
| EMBEDDING | Ollama | **Nội bộ** (`LOCAL`) | `openai` | `http://<private-host>:11434/v1` | mô hình embedding |
| VLM | Ollama | **Nội bộ** (`LOCAL`) | `openai` | `http://<private-host>:11434/v1` | mô hình chat có khả năng ảnh |
| RERANKER | Infinity v2 | **Nội bộ** (`LOCAL`) | `infinity` | `http://<private-host>:7997` | reranker đã chọn |

Base Ollama gồm `/v1`. Base Infinity là root, không có slash cuối hoặc `/rerank`;
gateway tự nối `/rerank`. Đăng ký đúng tên hoặc tag mô hình runtime đang phục
vụ, và đặt từng mục đích một immutable revision riêng. Chạy probe cho mọi mô
hình, rồi liên kết từng khe độc lập.

Nếu gateway từ chối protocol hoặc base URL, ghi minimal request và xem xét
contract của locked gateway version.

## Xây lại derived index (chỉ dành cho development) {#rebuild-the-derived-index-development-only}

Revision `0013` công bố internal search representation và revision `0014` công
bố representation có nhận diện figure, nên index derived từ profile cũ không
còn khả dụng thay vì bị đọc sai
([metadata contract](../../reference/rag/native-metadata.md#contextual-index-profile)).
Việc reset cũng xóa `figure_status` và cài fresh job UUID, nên thao tác tạo
caption figure đã ghi cho representation cũ không được tái sử dụng. Một nâng cấp
bình thường không bao giờ xóa derived data. Xây lại là maintenance action riêng
biệt, chỉ chạy sau khi xác nhận rõ ràng; chỉ chạy trên development hoặc test
installation dùng một lần, không bao giờ là bước deployment thông thường hoặc
trên installation của người dùng.

Điều kiện tiên quyết:

1. Dừng hoặc fence `cap-ai` và `cap-ai-worker` trước khi reset xóa dòng dữ
   liệu. Cả job dispatch và worker writes phải yên tĩnh.
2. Tạo database backup. Reset xóa derived chunks và ingestion jobs; giữ lại
   documents, versions, originals, grants, roles, model registry, operation
   ledger, conversations và replay protection.
3. Dùng migration database identity (identity mà `ai-migrate` dùng), không dùng
   API, worker hoặc broker login. Lệnh từ chối runtime role và từ chối mọi
   database tên không kết thúc `_test` trừ khi `AI_ALLOW_DESTRUCTIVE_RESET=1`
   được đặt có chủ đích.

```bash
# Từ thư mục gốc repository, với writers đã dừng.
docker compose -p "${COMPOSE_PROJECT_NAME:-opendx-os-ai}" -f compose.yaml -f compose.rag.yaml \
  stop cap-ai cap-ai-worker
docker compose -p "${COMPOSE_PROJECT_NAME:-opendx-os-ai}" -f compose.yaml -f compose.rag.yaml \
  run --rm --no-deps ai-migrate \
  python -m dxos_ai.knowledge.rebuild --confirm "${POSTGRES_DB:-dxos_db}" --dry-run
```

`ai-migrate` đã mang migration URL và identity. Database dùng một lần tên không
kết thúc `_test` cũng cần `-e AI_ALLOW_DESTRUCTIVE_RESET=1` trong lệnh `run`
đó; không đặt biến ở nơi khác.

Dry run báo phạm vi: có bao nhiêu current desired versions đủ điều kiện, version
nào sẽ reset và version nào vẫn bị chặn, và bao nhiêu chunks sẽ bị xóa. Dry run
không thay đổi gì. Chạy lại cùng lệnh không `--dry-run` để thực hiện reset; lệnh
requyệt `--confirm` bằng tên database hiện tại.

Với mỗi eligible version, một transaction trước hết lấy exclusive
model-metadata advisory lock (`pg_advisory_xact_lock(hashtext('dxos.ai.models'))`)
mà mọi worker write path giữ ở chế độ shared, để claim hoặc embedding write đang
chạy hoàn tất trước khi có gì bị xóa và worker write sau đó chờ reset commit.
Transaction chỉ xóa derived chunks, xóa `chunk_count`,
`indexed_embedding_revision` và `index_profile`, đặt version thành `PENDING`,
xóa active version của document (original download vẫn resolve qua desired
version) và thay ingestion job bằng job mới có UUID mới, không lease, không
dispatch và không error. UUID mới nghĩa là key ghi trong model operation ledger
không trùng với lần thử mới. Mỗi version commit trên connection riêng, nên
lệnh không bao giờ commit transaction mà caller vẫn sở hữu. Chạy lại lệnh an
toàn: mỗi version giữ đúng một job và dữ liệu không rò rỉ giữa các nguồn.

Version có embedding attempt trước đó chưa giải quyết bị giữ chặn, ledger không
thay đổi và được liệt kê trong report. Chỉ thêm `--accept-uncertain` khi
uncertainty đã được xem xét và một attempt mới được cấp quyền; reset sau đó
tiếp tục với fresh job UUID.

Sau reset, khởi động lại writers và bật khe EMBEDDING. Dispatcher phân luồng và
embed lại từng version, rồi version quay lại search khi là `READY`.

## Thêm {#more}

### Cài đặt Compose {#compose-installation}

Từ thư mục gốc repository, chạy `scripts/init-env.sh`, rồi `make ai-up`.
`make ai-up` khởi động một Compose project riêng, mặc định `opendx-os-ai`, với
`compose.yaml` và `compose.rag.yaml`. Lệnh không thêm AI services vào base stack
đang chạy: project mới có volume trống riêng và publish các host port giống
nhau. Lệnh cũng tạo credential database, broker và service identity giới hạn trong
`.env`.

1. Nếu base stack đang chạy, dừng bằng `docker compose down`.
2. Đặt `COMPOSE_PROJECT_NAME=opendx-os-ai` và
   `COMPOSE_FILE=compose.yaml:compose.rag.yaml` trong `.env`, để các lệnh
   `docker compose` sau truy cập project mới. Nếu không, truyền
   `-p opendx-os-ai -f compose.yaml -f compose.rag.yaml` cho mỗi lệnh.
3. Chạy `make ai-up`. Kết quả mong đợi: kết thúc bằng
   `[ai-up] Personal Library is available.`
4. Keycloak mới trống, nên seed lại tổ chức demo bằng
   `scripts/seed-demo.py seed`, hoặc tạo platform operator đầu tiên như mô tả
   trong [Cài đặt](../../get-started/installation.md).

`make ai-up` từ chối database được tạo mà không có schema `cap_ai`.
Các tùy chọn khác:

- Để dùng project cô lập khác, đặt `COMPOSE_PROJECT_NAME` bằng tên chưa có
  volume trong `.env` hoặc shell.
- Để giữ credential trong file riêng, đặt `AI_ENV_FILE` tới path khác. Helper
  điền placeholder trống. Chuyển file sau khi database volume tồn tại cần cùng
  credential hoặc volume mới, vì PostgreSQL chỉ áp dụng mật khẩu role khi khởi
  tạo lần đầu.

Overlay xây PostgreSQL 17 với pgvector 0.8.7 và PGMQ 1.13.2 và dùng một AI image
cho API, Celery worker và Alembic service one-shot.

Với deployment dùng identity riêng, đặt credential trong private environment
file và kết hợp `compose.yaml` và `compose.rag.yaml`. API và worker dùng riêng
application database login, còn broker có login giới hạn riêng. Chỉ `ai-migrate`
nhận migration database identity. Cấu hình distinct, verified Keycloak subjects
cho worker và File Service. Với renewing client credentials, để static bearer
tokens trống.

Cài đặt Go AI hiện có yêu cầu cutover có chủ đích. Xem
[Cài đặt và xây lại](../operate/install-compose.md#rebuilding-an-existing-model-installation).

### Kỳ vọng tài nguyên {#resource-expectations}

CPU là mặc định. Mức dùng bộ nhớ và cold-start phụ thuộc mô hình đã chọn,
context và host. Weights tải ở lần khởi động đầu, và request đầu chậm hơn steady
state. GPU cải thiện latency nhưng không làm mô hình quá lớn vừa. Cân chỉnh host
cho mô hình đã chọn; không runtime nào có cam kết phần cứng phổ quát.

### Giấy phép mô hình {#model-licenses}

Pinned example images là upstream projects cấp MIT license. Infinity v3 dùng
license khác có giới hạn, còn ví dụ không dùng nó. Model weights giữ license
riêng: kiểm tra license của mọi mô hình được chọn trước khi dùng. Repository này
không phân phối weights và không khẳng định mọi mô hình được hỗ trợ là mã nguồn
mở.

### Xác minh và giới hạn parser {#verification-and-parser-limits}

Dành cho developers: chạy `make test-ai` khi đã có Docker, uv, Vietnamese
Tesseract (`tesseract-ocr-vie`) và font hỗ trợ tiếng Việt (`fonts-noto-core`
hoặc tương đương). Lệnh cấp PostgreSQL dùng một lần và kiểm tra API,
authorization, broker recovery, ingestion PDF/Markdown thực, Vietnamese OCR,
cấu trúc bảng, retrieval và deterministic model paths. Xác minh riêng nhà cung
cấp đã triển khai bằng synthetic probe.

Docling dùng pinned offline layout và TableFormer assets cùng Tesseract trong
worker; không tải model asset hoặc parser service lúc runtime. Worker xử lý một
task mỗi lần và giới hạn input 20 MiB, PDF 100 trang và document 512 chunks.
Optional visual indexing giới hạn bốn figures mỗi document, mỗi figure là PNG
1 MB, 512 px; route VLM là egress duy nhất cho image. ClamAV admission cùng
các kiểm tra format, size và checksum chạy trước parsing. Parser compromise có
thể lộ worker privileges. Xem
[ADR 0011](../../adr/0011-python-intelligence-runtime.md).
