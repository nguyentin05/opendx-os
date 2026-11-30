---
title: Câu trả lời từ mô hình
description: Cấu hình embedding cho chức năng tìm kiếm tri thức và các mô hình tùy chọn dùng để tạo câu trả lời.
diataxis: how-to
audience: [operator, platform-developer]
status: active
owner: platform
last_reviewed: 2026-11-24
---

# Cài đặt AI và quản trị mô hình

## Cài đặt bằng Compose

Chạy `scripts/init-env.sh`, sau đó chạy `make ai-up` trên một project mới có tên riêng.

Helper mặc định sử dụng tên `opendx-os-ai` và tạo thông tin xác thực có quyền hạn chế cho cơ sở dữ liệu, broker và định danh dịch vụ trong tệp `.env`. Đặt `COMPOSE_PROJECT_NAME` để sử dụng một project độc lập khác. Đặt `AI_ENV_FILE` thành một đường dẫn khác để lưu các thông tin xác thực đó trong một tệp riêng; helper sẽ điền các giá trị còn trống trong tệp. Nếu chuyển đổi tệp sau khi volume cơ sở dữ liệu đã tồn tại, cần sử dụng lại đúng các giá trị thông tin xác thực hoặc tạo một volume mới, vì PostgreSQL chỉ áp dụng mật khẩu của các role trong lần khởi tạo đầu tiên. Project cần có các cổng chưa được sử dụng cho stack cơ sở. Overlay sẽ build PostgreSQL 17 cùng pgvector 0.8.7 và PGMQ 1.13.2, đồng thời dùng chung một image AI cho API, Celery worker và dịch vụ Alembic chạy một lần.

Đối với deployment sử dụng các định danh riêng, hãy đặt thông tin xác thực trong một tệp môi trường riêng tư và kết hợp `compose.yaml` với `compose.rag.yaml`. API và worker sử dụng các tài khoản đăng nhập cơ sở dữ liệu riêng biệt dành cho ứng dụng, còn broker có tài khoản đăng nhập riêng với quyền hạn chế. Chỉ `ai-migrate` được cấp định danh cơ sở dữ liệu của deployment. Hãy cấu hình các subject Keycloak riêng biệt và đã được xác minh cho worker, File Service và dispatcher. Để trống các bearer token tĩnh để sử dụng thông tin xác thực client có khả năng tự gia hạn.

Các bản cài đặt AI hiện có sử dụng Go cần được chuyển đổi một cách có chủ đích. [Cài đặt và xây dựng lại](../../operations/installation.vi.md#xây-dựng-lại-bản-cài-đặt-model-hiện-có).

## Tự cung cấp mô hình

OpenDX-OS không cung cấp hoặc yêu cầu dịch vụ triển khai mô hình. Tổ chức tự lựa chọn mô hình và vận hành chúng: thông qua một nhà cung cấp hosted, nền tảng suy luận riêng hoặc runtime tự lưu trữ. Có thể đăng ký bất kỳ endpoint nào hỗ trợ các giao thức được mô tả trong [Cấu hình mô hình trong Workspace](#cấu-hình-mô-hình-trong-workspace). Điều này cũng áp dụng cho phần cứng, khả năng mở rộng, cơ chế xác thực và giấy phép mô hình tương ứng.

## Ví dụ: chạy mô hình cục bộ

`deploy/examples/model-serving/` là một ví dụ tham khảo để thử nghiệm các tính năng AI trên một máy chủ, không phải là thành phần của OpenDX-OS. Thư mục này chứa hai project Compose độc lập, không phải là các dịch vụ trong `compose.yaml` hoặc `compose.rag.yaml`; nền tảng và các dịch vụ AI vẫn có thể khởi chạy mà không cần chúng. Mỗi project chạy một runtime upstream nguyên bản, không bị chỉnh sửa:

| Runtime | Project | Chức năng cung cấp | Image mặc định |
| --- | --- | --- | --- |
| Ollama | `opendx-model-ollama` | LLM, EMBEDDING, VLM thông qua API tương thích với OpenAI | `ollama/ollama:0.40.19` |
| Infinity Python/v2 | `opendx-model-infinity` | RERANKER thông qua `/rerank` | `michaelf34/infinity:0.0.80-cpu` |

Các image được cố định phiên bản sử dụng những dự án upstream được cấp phép MIT. Infinity v3 sử dụng giấy phép hạn chế khác nên không được dùng ở đây. Trọng số mô hình có giấy phép riêng: hãy kiểm tra giấy phép của từng mô hình được chọn trước khi sử dụng. Repository này không phân phối trọng số mô hình và cũng không tuyên bố rằng mọi mô hình được hỗ trợ đều là mã nguồn mở.

### Chạy Ollama

```bash
cd deploy/examples/model-serving/ollama
cp .env.example .env
docker compose up -d
docker compose exec ollama ollama pull <chosen-llm>
docker compose exec ollama ollama pull <chosen-embedding-model>
docker compose exec ollama ollama pull <chosen-vlm>   # tùy chọn
docker compose exec ollama ollama list
```

Project mặc định công bố cổng `127.0.0.1:11434` và thiết lập `OLLAMA_NO_CLOUD=1` để chỉ sử dụng trọng số mô hình cục bộ; không thay thế một mô hình bằng alias của dịch vụ cloud. Các mô hình được lưu trữ trong volume `ollama-models`. Chỉ công bố trên một giao diện mạng khác của máy chủ theo hướng dẫn tại mục [Mạng riêng](#mạng-riêng-và-đăng-ký-provider).

```bash
docker compose stop
docker compose start
docker compose down       # giữ lại volume có tên
docker compose down -v    # xóa các trọng số mô hình đã lưu trong bộ nhớ đệm
```

Sử dụng cùng các tệp cho mọi lệnh quản lý vòng đời GPU:

```bash
docker compose -f compose.yaml -f compose.gpu.yaml up -d
docker compose -f compose.yaml -f compose.gpu.yaml stop
docker compose -f compose.yaml -f compose.gpu.yaml start
```

### Chạy Infinity v2 để xếp hạng lại

Mô hình reranker được chọn là thành phần bắt buộc. Nếu `INFINITY_MODEL_ID` để trống, quá trình khởi chạy sẽ thất bại trước khi container bắt đầu, do đó không có mô hình nào được tải xuống một cách ngầm định.

```bash
cd deploy/examples/model-serving/infinity
cp .env.example .env
# chỉnh sửa .env: INFINITY_MODEL_ID=<model-id-or-local-path>
docker compose up -d
docker compose logs -f infinity
curl http://127.0.0.1:7997/health
curl http://127.0.0.1:7997/models
```

Runtime chỉ tải mô hình đã chọn trong lần khởi chạy đầu tiên và lưu vào bộ nhớ đệm tại `/app/.cache` trong volume `infinity-models`. Những lần khởi động lại sau đó sẽ sử dụng lại bộ nhớ đệm này. Image `0.0.80-cpu` chỉ được phát hành cho `linux/amd64`. Trên kiến trúc arm64, hãy đặt `INFINITY_IMAGE=michaelf34/infinity:0.0.80` (cùng bản phát hành, sử dụng PyTorch chỉ chạy CPU trên arm64), hoặc chạy image amd64 thông qua cơ chế giả lập.

Để khởi chạy ngoại tuyến từ bộ nhớ đệm đã được làm nóng, hãy thêm `HF_HUB_OFFLINE=1` vào môi trường của service trong một tệp Compose override cục bộ và xác minh rằng không có thao tác tải xuống nào diễn ra. Để cố định phiên bản mô hình, hãy thêm tham số `--revision <commit>` được hỗ trợ vào lệnh của service trong một tệp override cục bộ. Để sử dụng các artifact cục bộ, hãy mount thư mục chứa chúng và đặt `INFINITY_MODEL_ID` thành đường dẫn đã mount. Project thiết lập `INFINITY_TRUST_REMOTE_CODE=false`; không bật mã mô hình từ xa. Các lệnh quản lý vòng đời và GPU giống như đối với Ollama, trong đó `-f compose.gpu.yaml` dùng để chọn image CUDA và `--device cuda`.

### Yêu cầu tài nguyên

CPU là cấu hình mặc định. Mức sử dụng bộ nhớ và thời gian khởi động nguội phụ thuộc vào mô hình được chọn, context và máy chủ. Trọng số mô hình được tải trong lần khởi động đầu tiên, và yêu cầu đầu tiên sẽ chậm hơn so với khi hệ thống đã hoạt động ổn định. GPU giúp giảm độ trễ nhưng không thể khiến một mô hình quá lớn trở nên vừa với tài nguyên hiện có. Hãy cấu hình tài nguyên máy chủ phù hợp với những mô hình thực tế được lựa chọn; không có cam kết chung về phần cứng cho cả hai runtime.

## Mạng riêng và đăng ký provider

Mặc định, cổng được công bố trên máy chủ chỉ lắng nghe tại loopback. Cấu hình này phù hợp cho việc chẩn đoán từ phía máy chủ, nhưng không phù hợp để các dịch vụ AI sử dụng: bên trong `cap-ai` và `cap-ai-worker`, `localhost` và `127.0.0.1` chỉ đến chính container đó.

1. Chọn một địa chỉ mạng riêng có thể truy cập được từ cả hai container. Nếu chạy trên cùng một máy chủ, hãy bind vào địa chỉ riêng thực tế của máy chủ hoặc bridge; nếu chạy trên các máy chủ riêng biệt, hãy bind vào giao diện mạng riêng hoặc địa chỉ VPN và chỉ cho phép các client được cấp quyền truy cập. Đặt `OLLAMA_BIND_ADDRESS` hoặc `INFINITY_BIND_ADDRESS` và, nếu cần, đặt cổng của máy chủ, sau đó tạo lại project (`docker compose up -d`).
2. Giới hạn lưu lượng truy cập đi vào bằng firewall của máy chủ hoặc mạng riêng. Các cổng được Docker công bố có thể bỏ qua firewall ở lớp frontend, vì vậy hãy xác minh listener thực tế thay vì mặc định cho rằng proxy đang bảo vệ cổng đó.
3. Theo mặc định, API của cả hai runtime đều không phải là ranh giới xác thực. Không công bố chúng ra Internet công cộng. Đối với truy cập từ xa có xác thực, hãy sử dụng một TLS proxy có xác thực hoặc VPN được quản lý riêng; repository này không cung cấp các thành phần đó.

Chạy các lệnh chẩn đoán có giới hạn từ cả hai dịch vụ AI, thay thế địa chỉ bằng địa chỉ thực tế. Các lệnh này xác minh khả năng kết nối, không phải là đường dẫn dispatch.

```bash
# Chạy từ thư mục gốc của repository. Nếu stack AI sử dụng các tệp env tùy chỉnh, hãy truyền cùng các tùy chọn --env-file.
docker compose -p "${COMPOSE_PROJECT_NAME:-opendx-os-ai}" -f compose.yaml -f compose.rag.yaml exec cap-ai \
  python -c "from urllib.request import urlopen; print(urlopen('http://<private-host>:11434/api/version', timeout=5).read().decode())"
docker compose -p "${COMPOSE_PROJECT_NAME:-opendx-os-ai}" -f compose.yaml -f compose.rag.yaml exec cap-ai-worker \
  python -c "from urllib.request import urlopen; print(urlopen('http://<private-host>:11434/api/version', timeout=5).read().decode())"
```

Sử dụng `http://<private-host>:7997/health` cho Infinity. Một lần kiểm tra thành công từ một service không chứng minh rằng đường kết nối từ service còn lại cũng hoạt động. Ollama `/api/version` xác nhận máy chủ đang hoạt động, không xác nhận mô hình đã được tải; Infinity `/health` chỉ khả dụng sau khi quá trình khởi động đã tải mô hình được chọn.

Đăng ký provider và các phiên bản mô hình trong **Quản trị AI**:

| Slot | Provider | Kiểu thực thi | Giao thức | Base URL | Mô hình |
| --- | --- | --- | --- | --- | --- |
| LLM | Ollama | `LOCAL` | `openai` | `http://<private-host>:11434/v1` | Mô hình chat có khả năng sử dụng tool |
| EMBEDDING | Ollama | `LOCAL` | `openai` | `http://<private-host>:11434/v1` | Mô hình embedding |
| VLM | Ollama | `LOCAL` | `openai` | `http://<private-host>:11434/v1` | Mô hình chat có khả năng xử lý hình ảnh |
| RERANKER | Infinity v2 | `LOCAL` | `infinity` | `http://<private-host>:7997` | Mô hình reranker được chọn |

Base URL của Ollama bao gồm `/v1`. Base URL của Infinity là đường dẫn gốc, không có dấu gạch chéo ở cuối và không có `/rerank`; gateway sẽ tự thêm `/rerank`. Đăng ký chính xác tên hoặc tag mô hình mà runtime cung cấp và cấp cho mỗi mục đích sử dụng một revision bất biến riêng. Đối với EMBEDDING, hãy đặt số chiều bằng đúng độ dài vector thực tế và xác nhận giá trị này bằng synthetic probe trước khi bind. Probe chỉ dành cho admin và sử dụng các đầu vào cố định. Hãy chạy probe cho từng mô hình được chọn, sau đó bind từng slot độc lập. Probe thành công sẽ kiểm tra endpoint, giao thức và cấu trúc phản hồi bằng một đầu vào cố định. Sử dụng giao diện theo dõi các thao tác mô hình để xác nhận thành công trong quá trình kiểm tra từng thành phần sử dụng.

- Đối với **LLM**, hãy đặt cho Assistant một câu hỏi yêu cầu sử dụng `search_knowledge`. Xác minh rằng câu trả lời có căn cứ và đi kèm trích dẫn có thể mở được.
- Đối với **EMBEDDING**, hãy lập chỉ mục một tài liệu và xác minh `embedded_chunks == total_chunks`. Chạy tìm kiếm hybrid bằng một câu diễn đạt lại và xác nhận thao tác query EMBEDDING thành công cũng như tài liệu mong đợi được truy xuất.
- Đối với **VLM**, hãy lập chỉ mục một tệp PDF có hình ảnh dễ nhận biết. Xác minh thao tác VLM thành công và có caption `vlm-picture` được lưu trữ, mô tả đúng hình ảnh.
- Đối với **RERANKER**, hãy chạy tìm kiếm hybrid với nhiều kết quả ứng viên. Xác minh thao tác RERANKER thành công và kiểm tra thứ tự kết quả có tuân theo thứ hạng do mô hình đưa ra hay không.

Nếu gateway từ chối giao thức hoặc base URL, hãy ghi lại request tối thiểu và kiểm tra đặc tả hợp đồng tương ứng với phiên bản gateway đang được cố định.

Assistant cần một LLM. Một chỉ mục tri thức sẵn sàng phục vụ tìm kiếm cần có EMBEDDING ([ADR 0013](../../adr/0013-mandatory-embedding.vi.md)). VLM và RERANKER là các thành phần tùy chọn. Không cần Infinity để sử dụng Ollama và cũng không cần bind tất cả các slot. Runtime đã dừng vẫn giữ nguyên binding, nhưng các thao tác sẽ thất bại với trạng thái không khả dụng; xóa slot sẽ vô hiệu hóa mục đích sử dụng tương ứng. Việc thực thi cục bộ vẫn yêu cầu quyền hạn hiện hành của actor hoặc job, và một chính sách DENY đang áp dụng vẫn luôn được ưu tiên. Đăng ký provider chỉ lựa chọn đích đến, không cấp quyền gửi dữ liệu cá nhân hoặc dữ liệu ứng dụng.

Không có cơ chế tự động chuyển sang provider hosted. Một thao tác ở trạng thái không chắc chắn sẽ không bao giờ được replay. Chỉ sử dụng cơ chế retry được ủy quyền và ghi rõ trong tài liệu, kèm theo `accept_uncertain` khi giao diện ingestion yêu cầu; số lần retry có giới hạn, không phải một vòng lặp vô thời hạn. Nếu không có VLM, hệ thống sẽ bỏ qua caption hình ảnh tùy chọn; nếu không có reranker, hệ thống sẽ quay lại cơ chế xếp hạng fusion hiện có. Xem [Phân quyền RAG](../../reference/rag/authorization.vi.md#chính-sách-xử-lý-mô-hình) và [Xác minh](../../contribute/verification.vi.md).

## Cấu hình mô hình trong Workspace

Đăng nhập bằng tài khoản Platform Admin hiện có hiệu lực. Mở **Quản trị AI**, thêm một provider hosted hoặc local, đăng ký mô hình và chạy synthetic probe. Chọn revision trong một trong bốn slot. Sử dụng điều khiển bật/tắt để dừng ngay việc dispatch thông qua một provider hoặc xóa riêng một slot để vô hiệu hóa mục đích sử dụng tương ứng.

| Slot | Mục đích | Giao thức được hỗ trợ |
| --- | --- | --- |
| LLM | Assistant và câu trả lời cho ứng dụng có căn cứ từ bằng chứng | Chat completions tương thích với OpenAI |
| EMBEDDING | Các vector tương thích phục vụ lập chỉ mục và tìm kiếm | Embeddings tương thích với OpenAI |
| VLM | Mô tả hình ảnh tùy chọn phục vụ lập chỉ mục | Chat tương thích với OpenAI có đầu vào hình ảnh |
| RERANKER | Xếp hạng lại các kết quả ứng viên theo tùy chọn | Cohere v1 hoặc Infinity rerank |

Đăng ký từng mô hình embedding với số chiều đầu ra thực tế. Quá trình tải tệp lên và cài đặt ứng dụng có thể hoàn tất trước khi một mô hình embedding được bind. Các job tương ứng sẽ chờ mô hình bắt buộc và lớp dữ liệu tri thức hosted được bật.

Sau khi chuyển đổi mô hình, các tài liệu không tương thích sẽ tạm thời biến mất khỏi kết quả tìm kiếm. Dispatcher sẽ tạo lại embedding từ các chunk đã lưu và mỗi tài liệu sẽ xuất hiện trở lại trong kết quả tìm kiếm ngay khi chỉ mục của tài liệu đó hoàn tất. Platform Admin có thể retry quá trình lập chỉ mục ứng dụng bị lỗi từ mục Quản trị AI.

Assistant yêu cầu một LLM đang hoạt động. Không có route đến cloud công cộng nào được tự động lựa chọn.

Đăng ký chính xác base URL của provider trong **Quản trị AI**; không cần danh sách cho phép ở cấp biến môi trường hoặc triển khai lại hệ thống. Sử dụng một API base tương thích với OpenAI, chẳng hạn `https://api.openai.com/v1`. Provider hosted yêu cầu HTTPS và phải phân giải thành các địa chỉ có thể định tuyến toàn cục. Provider local cho phép HTTP hoặc HTTPS và phải phân giải thành các địa chỉ riêng hoặc loopback. Có thể đăng ký hostname trước khi DNS hoặc service tương ứng khả dụng, nhưng mỗi lần dispatch đều phải xác thực kết quả phân giải thực tế. Gateway cố định một địa chỉ đã được xác thực cho từng thao tác, xác minh danh tính host HTTPS và từ chối redirect, dịch vụ metadata, địa chỉ không phải unicast và các câu trả lời DNS chứa nhiều loại địa chỉ khác nhau.

Xử lý hosted không cần phê duyệt riêng cho từng query, từng ứng dụng hoặc từng revision. Việc bind một mô hình hosted vào slot chính là quyết định cho phép gửi prompt đến đích đến đó. Hai tùy chọn áp dụng trên toàn bộ bản cài đặt để kiểm soát dữ liệu tri thức hosted:

- `Tri thức cá nhân` (`allow_hosted_personal`)
- `Tri thức ứng dụng` (`allow_hosted_application`)

Cả hai tùy chọn đều mặc định bị tắt. Prompt thuộc lớp QUERY không cần tùy chọn bật tương ứng sau khi một mô hình hosted đã được bind. Trong context hỗn hợp, mọi lớp dữ liệu xuất hiện đều phải được bật; nếu một lớp bị tắt, toàn bộ payload sẽ bị chặn. Mỗi thiết lập áp dụng cho cả bốn mục đích sử dụng, mọi ứng dụng và mọi revision mô hình, vì vậy không cần tạo lại phê duyệt khi có revision hosted hoặc provider mới. Mô hình local không cần thiết lập chính sách xử lý. Xem [ADR 0014](../../adr/0014-global-model-processing-policy.vi.md).

Một mô hình embedding hosted đang hoạt động nhưng có lớp dữ liệu bị tắt sẽ hiển thị cảnh báo trong Quản trị AI; quá trình lập chỉ mục bị từ chối sẽ chờ với mã `MODEL_PROCESSING_DENIED` và tiếp tục khi lớp dữ liệu được bật. Việc tắt một lớp dữ liệu không bao giờ xóa các tài liệu đã lập chỉ mục, vector hoặc lịch sử.

## Provider phản hồi chậm

Mỗi lần gọi mô hình đều có giới hạn thời gian. Một mô hình hosted có thể phản hồi chậm hơn nhiều so với thời gian mặc định cho phép; các gói hosted miễn phí thường chậm nhất: một số mô hình embedding cần từ 35 đến 45 giây cho mỗi lần gọi. Một lệnh gọi vượt quá giới hạn sẽ được ghi nhận ở trạng thái không chắc chắn và không bao giờ được gửi lại. Các biểu hiện bao gồm:

- Synthetic probe kết thúc với trạng thái `UNCERTAIN`;
- Quá trình lập chỉ mục dừng với `MODEL_CALL_UNCERTAIN` và chờ được retry theo cơ chế được ủy quyền, kèm theo `accept_uncertain`;
- Assistant trả lời `NO_EVIDENCE` đối với một tài liệu đã được lập chỉ mục vì query embedding của tài liệu đó đã hết thời gian chờ.

Đặt các giới hạn trong tệp môi trường AI và tạo lại `cap-ai` cùng `cap-ai-worker`. Cả hai dịch vụ đều đọc cả hai thiết lập khi khởi động và từ chối khởi chạy nếu giá trị nằm ngoài phạm vi cho phép.

| Thiết lập | Mặc định | Phạm vi | Áp dụng cho |
| --- | --- | --- | --- |
| `AI_MODEL_TIMEOUT_SECONDS` | 18 | Lớn hơn 0, tối đa 120 | Các lệnh gọi tương tác: câu trả lời của Assistant, query embedding và reranking trong quá trình tìm kiếm, cùng các probe của LLM và RERANKER |
| `AI_MODEL_BACKGROUND_TIMEOUT_SECONDS` | 120 | Lớn hơn 0, tối đa 180 | Các lệnh gọi của worker: embedding và caption hình ảnh trong quá trình lập chỉ mục, cùng các probe của EMBEDDING và VLM |

Query embedding của một lượt Assistant hoặc một lần tìm kiếm là thao tác tương tác, vì vậy `AI_MODEL_TIMEOUT_SECONDS` cũng phải đủ để đáp ứng độ trễ của mô hình embedding. Ví dụ, nếu một mô hình cần 45 giây để phản hồi, hãy đặt giá trị là 60. Giới hạn trên được xác định theo các ngân sách thời gian khác: một lượt Assistant phải hoàn tất trong vòng 200 giây cho tất cả các lần gọi, còn một tác vụ worker sẽ dừng sau 240 giây. Việc tăng giới hạn thời gian không làm tăng số lần retry.

## Thông tin xác thực và nhật ký thao tác mô hình

Đặt một khóa Fernet trong `AI_MODEL_MASTER_KEY` để API và worker cùng sử dụng. Deployment helper sẽ tạo khóa này. Lưu khóa bên ngoài cơ sở dữ liệu và sao lưu riêng biệt với các bản sao lưu cơ sở dữ liệu. Giao diện người dùng sẽ xóa các thông tin bí mật đã gửi và chỉ báo cáo liệu thông tin xác thực có tồn tại hay không.

Để xoay vòng khóa master, hãy vô hiệu hóa các provider, tạm dừng hoạt động của các dịch vụ AI, lưu giữ an toàn bản sao lưu và khóa cũ, cập nhật khóa deployment, sau đó thay thế thông tin xác thực của từng provider thông qua Quản trị AI trước khi bật lại dispatch.

Giao diện theo dõi thao tác hiển thị các kết quả an toàn và thông tin về token đã được xác nhận. Một thao tác được lưu trữ bền vững nhưng có kết quả mạng không chắc chắn sẽ không đủ điều kiện để replay. Xem [Gateway mô hình](../../reference/rag/api.vi.md#model-gateway).

## Xác minh và giới hạn của parser

Chạy `make test-ai` khi đã cài đặt Docker, uv và Tesseract tiếng Anh. Lệnh này sẽ tạo một instance PostgreSQL tạm thời và kiểm thử API, phân quyền, khả năng phục hồi của broker, ingestion PDF và Markdown thực tế, OCR, truy xuất dữ liệu và các luồng xử lý mô hình có kết quả xác định. Hãy xác minh riêng provider đã triển khai bằng synthetic probe.

Docling sử dụng các layout asset ngoại tuyến đã được cố định phiên bản và Tesseract trong worker. Worker xử lý từng tác vụ một, đồng thời giới hạn mỗi đầu vào ở mức 20 MiB, mỗi tệp PDF ở mức 100 trang và mỗi tài liệu ở mức 512 chunk. Các bước kiểm tra ClamAV và xác minh định dạng, kích thước, checksum được áp dụng trước khi phân tích cú pháp. Nếu parser bị xâm phạm, các quyền của worker có thể bị lộ. Xem [ADR 0011](../../adr/0011-python-intelligence-runtime.vi.md).