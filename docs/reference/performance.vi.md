---
title: Hiệu năng
description: Phương pháp benchmark, môi trường và kết quả đo được của các bản phát hành OpenDX-OS.
diataxis: reference
status: active
last_reviewed: 2026-12-03
source_reviewed: 2026-12-03
---

# Hiệu năng

Trang này có bốn phần: [phương pháp](#benchmark-method) mà mọi benchmark tuân
theo, [kết quả của v1.0.0-rc.1](#results-for-v100-rc1) đo theo phương pháp đó,
[các đợt đo không chính thức trước đó](#measured-results), và
[các bộ đo còn phải chạy](#suites-still-to-run-for-v100) cho v1.0.0.

!!! warning "Một máy trạm dùng chung, dữ liệu tổng hợp"
    Kết quả của v1.0.0-rc.1 đo trên một máy trạm dùng chung, không phải máy
    chuyên dụng, với bộ sinh tải chạy trên cùng máy và dữ liệu tổng hợp. Các bộ
    M, P, L và D đạt; F không đạt vì hai bất biến bị vi phạm ở hai trong ba lần
    chạy; W, O và Q chưa chạy. Chỉ so sánh các kết quả này với kết quả đo trên
    cùng máy và cùng phương pháp, không so với sản phẩm khác.

## Phương pháp benchmark {#benchmark-method}

Một kết quả benchmark chỉ là bằng chứng khi người khác biết chính xác đã đo cái
gì, đo trên đâu, đo thế nào, và có thể chạy lại. Kết quả dùng các trạng thái
của [xác minh](../contribute/verification.md#recording-results).

### Đối tượng đo {#subject}

- Đo đúng một revision: một tag release candidate hoặc release, xác định bằng
  SHA đầy đủ của commit, SHA-256 của archive và digest của các image. Không bao
  giờ đo một cây làm việc có thay đổi chưa commit, đầu một nhánh có thể di
  chuyển, hay merge ref của một pull request.
- Cài từ archive phát hành và các image đã công bố.
- Ghi lại mọi cấu hình khác mặc định. Chỉ được nâng giới hạn tốc độ của gateway
  cho lần chạy tải trên một stack benchmark dùng một lần, và phải ghi rõ cạnh
  kết quả.

### Môi trường {#environment}

- Dùng một máy chuyên dụng. Ghi lại model CPU, số CPU logic, bộ nhớ, loại ổ
  đĩa, kernel, phiên bản Docker và Compose, và loại instance nếu chạy trên
  cloud.
- Với các lần đo năng lực, ghim các container của stack vào một tập CPU
  (`cpuset`) gồm 2 hoặc 4 nhân và chạy bộ sinh tải trên các nhân còn lại. Ghi
  lại governor tần số CPU; dùng `performance` khi máy cho phép.
- Ghi môi trường thành một digest ngắn (hash của các trường đã ghi), để chỉ so
  sánh hai kết quả khi môi trường của chúng trùng nhau.

### Dữ liệu {#data}

- Sinh tập dữ liệu bằng script với một seed ngẫu nhiên cố định. Ghi lại số dòng
  của từng bảng và một digest của tập dữ liệu (SHA-256 của số dòng đã sắp xếp
  và seed).
- Đưa về đúng tập dữ liệu đó trước mỗi lần chạy. Một lần chạy bắt đầu trên dữ
  liệu còn sót lại là không hợp lệ.

### Lấy mẫu {#sampling}

- **Khởi động, rồi mới đo.** Bỏ một khoảng khởi động (tải: 60 s; micro: phần
  khởi động riêng của Go benchmark cộng `-count=10`) và chỉ báo cáo cửa sổ đo.
- **Lặp lại.** Chạy mỗi phép đo ba lần và báo cáo trung vị của ba lần, kèm độ
  phân tán.
- **Báo cáo phân phối:** độ trễ p50, p95, p99 và lớn nhất, thông lượng và tỉ lệ
  lỗi; với micro benchmark là ns/op, B/op và allocs/op.
- **Mô hình mở cho tải.** Tạo tải theo tốc độ đến cố định hoặc tăng dần, không
  dùng một số người dùng cố định chạy vòng lặp: vòng lặp đóng chậm lại theo hệ
  thống và che mất hàng đợi (coordinated omission). Báo cáo các request không
  gửi kịp là bị bỏ (dropped).
- **Đo cả bộ sinh tải.** Ghi lại mức dùng CPU của chính bộ sinh tải. Một lần
  chạy mà bộ sinh tải bị bão hòa là không hợp lệ.

### Bất biến {#invariants}

Một con số hiệu năng chỉ hợp lệ khi hệ thống vẫn đúng trong lúc tạo ra nó. Sau
mỗi lần chạy tải hoặc chạy lỗi:

| Bất biến | Kiểm tra |
| --- | --- |
| Không có lỗi máy chủ | Không có phản hồi `5xx` ngoài khoảng thời gian cố ý gây lỗi |
| Mỗi lệnh được chấp nhận có đúng một bản ghi audit | Số dòng audit của lần chạy bằng số lệnh thành công |
| Mọi sự kiện đã commit đều được gửi | Không còn sự kiện outbox nào chưa gửi sau thời gian xả |
| Mỗi tác động của workflow xảy ra đúng một lần | Số bước workflow đã xử lý bằng số tác động mà các lệnh yêu cầu; không trùng lặp |
| Không có việc cần làm mồ côi | Không còn việc cần làm đang mở trên một hồ sơ mà trạng thái không còn cần nó |

Một bất biến bị vi phạm làm lần chạy FAIL, dù độ trễ thế nào.

### Ngưỡng {#thresholds}

- **Các bộ đo tải:** một mức tải đạt khi độ trễ p95 của mọi request dưới
  500 ms và dưới 1% request lỗi. p99 được báo cáo nhưng không dùng làm ngưỡng.
  Năng lực của một cấu hình là tốc độ đến cao nhất vẫn còn đạt.
- **Micro benchmark:** mỗi phép đo ghi kèm một trần cấp phát bộ nhớ. Không dùng
  ngưỡng thời gian tuyệt đối giữa các phần cứng khác nhau.
- **So sánh tương đối (dự kiến sau v1.0.0):** khi đã ghim một revision đối
  chứng, một thay đổi được so với nó trên cùng máy bằng ba cặp ứng viên và đối
  chứng xen kẽ; trung vị tỉ lệ p50 trên 1,5, hoặc tỉ lệ thông lượng dưới 1/1,5,
  là một suy giảm.

### Bản ghi kết quả {#result-record}

Mỗi phép đo tạo ra một bản ghi JSON; báo cáo của một bản phát hành được sinh từ
các bản ghi.

```json
{
  "schema": "opendx-bench-v1",
  "suite": "load",
  "target": "procurement workload, 4 cores pinned",
  "subject": {
    "tag": "v1.0.0-rc.1",
    "commit": "<40-character SHA>",
    "archive_sha256": "<sha256>",
    "images": {"opendx-cap-process": "sha256:<digest>"}
  },
  "environment_digest": "env:<hash>",
  "dataset_digest": "sha256:<hash>",
  "config_overrides": ["gateway limit-count raised"],
  "sampling": {"warmup_seconds": 60, "measure_seconds": 120, "repetitions": 3, "model": "ramping-arrival-rate"},
  "results": {
    "arrival_rate_per_second": 300,
    "latency_ms": {"p50": 0, "p95": 0, "p99": 0, "max": 0},
    "error_rate": 0.0,
    "dropped": 0,
    "generator_cpu_cores": 0.0
  },
  "invariants": {"server_errors": "PASS", "audit": "PASS", "outbox": "PASS", "effects_once": "PASS", "orphans": "PASS"},
  "status": "PASS"
}
```

Các giá trị trong ví dụ chỉ là chỗ giữ chỗ. Một phép đo thiếu hoặc không có mẫu
nào là FAIL hoặc NOT_RUN, không bao giờ là PASS.

### Nghiệm thu {#acceptance}

1. Chọn tag cần đo và ghi lại SHA, SHA-256 của archive và digest của các image.
2. Ghi lại môi trường và digest của nó.
3. Chạy mọi bộ đo; ghi một bản ghi cho mỗi phép đo.
4. Kiểm tra mọi bản ghi: đủ các trường bắt buộc, đã kiểm tra bất biến, số mẫu
   khác không.
5. Sinh báo cáo từ các bản ghi. Mỗi bộ đo hiện PASS, FAIL hoặc NOT_RUN kèm lý
   do.
6. Liên kết báo cáo và các bản ghi từ ghi chú phát hành.

### Quy tắc báo cáo {#reporting-rules}

- Ghi rõ giới hạn cạnh các con số: một máy, dữ liệu tổng hợp, vị trí bộ sinh
  tải, mọi cấu hình đã thay đổi.
- Chỉ so sánh các kết quả cùng phương pháp này và cùng digest môi trường; không
  so với số liệu của dự án khác đo bằng phương pháp riêng của họ.
- Không đưa lên trang công khai những kết quả làm lộ một lỗ hổng bảo mật chưa
  sửa, cho tới khi bản sửa được phát hành.
- Một benchmark không lấy được đầu vào bắt buộc thì không đạt và phải nói rõ lý
  do.

### Tham khảo {#prior-art}

- Ghim revision cần đo, ghi nguồn gốc trong từng bản ghi kết quả, trần cấp phát
  bộ nhớ và so sánh theo cặp với đối chứng, như trong các workflow nghiệm thu
  hiệu năng và benchmark của
  [synapse-ce](https://github.com/KKloudTarus/synapse-ce).
- Mô hình tải mở và đóng trong
  [k6](https://grafana.com/docs/k6/latest/using-k6/scenarios/concepts/open-vs-closed/).
- Giảm nhiễu cho các lần chạy đầu cuối, theo
  [Hasura](https://hasura.io/blog/decreasing-latency-noise-and-maximizing-performance-during-end-to-end-benchmarking).
- Đếm công việc đã hoàn thành thay vì công việc đã bắt đầu, theo
  [Camunda](https://blog.bernd-ruecker.com/how-to-benchmark-your-camunda-8-cluster-48ada4b047b6).

## Kết quả của v1.0.0-rc.1 {#results-for-v100-rc1}

Đo theo phương pháp trên, trên một máy trạm dùng chung với dữ liệu tổng hợp.
[Kết quả đầy đủ](https://github.com/nguyentin05/opendx-os/blob/main/benchmarks/v1.0.0-rc.1.md)
(tiếng Anh) nêu từng lần chạy, cách thiết lập và các giới hạn.

| Bộ đo | Kết luận | Điểm chính |
| --- | --- | --- |
| M Micro | PASS | Lập kế hoạch cho 50 bảng trong 24 ms; một lần kiểm tra quyền khoảng 1 µs |
| P Chi phí phân quyền | PASS | Phân vị 95 tối đa 395 ms trên 1.000.000 dòng, ở mọi phạm vi |
| L Tải và năng lực | PASS | 80 request mỗi giây trên 4 nhân và trên 2 nhân (60 trên 2 nhân với 100.000 đề nghị) |
| D Triển khai | PASS trên Compose | Apply trong 4,2 s; từ cài đặt tới ứng dụng `Ready` đầu tiên trong 111 s khi đã có sẵn image |
| F Tính đúng khi có lỗi | FAIL | Hai trong ba lần chạy vi phạm một bất biến |
| W, O, Q | NOT_RUN | Không nằm trong kế hoạch của v1.0.0 |

## Các kết quả đã đo {#measured-results}

Các đợt dưới đây được đo trước khi có phương pháp trên, trên các commit của
`main`. Mỗi đợt chỉ là một lần quan sát, và không có tải nào được tạo theo tốc
độ đến có kiểm soát: dùng chúng để hình dung độ lớn, không phải số liệu năng
lực.

### Đối tượng và môi trường {#subjects-and-environments}

| Đợt | Ngày | Đối tượng (commit trên `main`) | Môi trường |
| --- | --- | --- | --- |
| R1 Compose | 2026-11-29 | `f3d66e67e3d54098ec4a67f4570ddeaf3a472fd0` | **W**: một máy trạm, 8 CPU logic, 15 GB RAM (khoảng 6 GB trống lúc bắt đầu, dùng chung với một cụm kind), Docker 29, Compose v5.1.3. Stack build từ mã nguồn, stack cơ bản cộng overlay AI, cổng trên `127.0.0.1`, dữ liệu demo từ `scripts/seed-demo.py` |
| R1 kind | 2026-11-29 | `f3d66e67e3d54098ec4a67f4570ddeaf3a472fd0` | **K**: kind v0.33.0, node image `kindest/node:v1.37.0`, trên máy trạm W. Cụm phát triển của `scripts/k8s/dev-cluster.sh`: chỉ có PostgreSQL, Hasura và controller (không có Kestra, không có cap-process), controller `--requeue-interval=20s` |
| R1 EKS | 2026-11-29 | Image build từ `f30523c99e944cbad30f087bd028e7277912c1bc`, triển khai theo digest | **E**: một cụm Amazon EKS v1.36.5, 2 node, region ap-southeast-2, một ALB, thành phần `components/keda`. Máy khách ở Việt Nam: khoảng 1 s của mỗi request là thời gian khứ hồi TLS |
| R2 AI | 2026-11-29 | `1f0ab4c859c577d077c47e3dc2c2307487fa530c` | Máy trạm W, Compose với overlay AI, `AI_MODEL_TIMEOUT_SECONDS=60`. Mô hình hosted trên gói miễn phí của OpenRouter (LLM `nvidia/nemotron-3-ultra-550b-a55b:free`, EMBEDDING `nvidia/nemotron-3.5-embed-8b:free`, số chiều 4096) |
| R3 Compose | 2026-11-30 | `f9569260806cd10379f4136e399236c3ac58561d` | Máy trạm W, Compose với overlay AI khởi động bằng `make ai-up`; mô hình hosted và timeout như R2 |
| R3 kind | 2026-11-30 | `f9569260806cd10379f4136e399236c3ac58561d` | Môi trường K |

Mọi đợt đều dùng cấu hình mặc định, trừ các cổng đã dời (và, ở R1 và R2, các
origin của Keycloak và UI đi theo chúng), tên project Compose, các timeout AI
nêu trên, và tên cơ sở dữ liệu cho một script test ở R3.

### Triển khai (bộ D) {#deployment-suite-d}

| Phép đo | Kết quả | Đợt |
| --- | --- | --- |
| Thêm nóng trên Compose: chép một gói (bản sao đổi tên của `apps/process-fixture` kèm workflow) vào `apps/` cho tới khi `Ready` | 29,2 s | R1 Compose |
| Như trên, trên một stack đang rảnh | 24,3 s | R3 Compose |
| Như trên, trong lúc Kestra còn đang xử lý khoảng 76 lượt chạy do một bài test lỗi để lại | 45,8 s | R3 Compose |
| Gỡ gói đó cho tới khi `Removed` (dữ liệu được giữ) | 42 s (R1); 27,6 s và 49,8 s (R3) | R1, R3 Compose |
| `kubectl apply` `DXApplication` `process-fixture` cho tới khi `Ready` | 7,3 s | R1 kind |
| `kubectl apply` `DXApplication` `procurement` cho tới khi `Ready` | 5 s | R1 kind |
| Cùng tài nguyên `process-fixture` cho tới khi `Ready`, mọi condition đều true | 25,7 s | R1 EKS |
| Nâng phiên bản kèm một cột cho phép rỗng, cho tới khi có `activeVersion` mới | 5,3 s | R1 kind |
| `kubectl delete` một `DXApplication` cho tới khi lệnh trả về | 6,9 s (kind); 17,7 s (EKS) | R1 kind, R1 EKS |
| Xóa tay một quyền Hasura, cho tới khi reconcile định kỳ khôi phục | 12 s (requeue 20 s, kind); 26 s (EKS) | R1 kind, R1 EKS |
| Như trên, có đặt annotation `dxos.io/reconcileAt` | 1 s | R1 kind |
| Như trên, với `spec.interval: 90s` | 72 s | R1 kind |
| Thu hồi tay một quyền cơ sở dữ liệu, cho tới khi được khôi phục | 6 s | R3 kind |
| Thêm tay một quyền và một grant ngoài kế hoạch, cho tới khi bị gỡ | 11 s | R3 kind |
| Controller dự phòng (hai replica, `--leader-elect`) tiếp quản sau khi pod leader bị xóa | 15 s | R1 kind |
| `docker compose up -d --build` stack cơ bản trên một bản clone mới | 82 s | R1 Compose |
| `make ai-up` (stack cơ bản và overlay AI) trên một bản clone mới | 3 phút 35 s | R3 Compose |
| `scripts/k8s/dev-cluster.sh up` | 3 phút 22 s (R1); 3 phút 28 s (R3) | R1, R3 kind |

Thời gian thêm nóng trên Compose gồm cả thời gian chờ lượt chạy kế tiếp của
Operator (`OPERATOR_RECONCILE_INTERVAL`, mặc định `30s`), nên phụ thuộc vào lúc
gói được đặt vào so với lượt chạy.

### Giảm về 0 rồi tăng lại trên Kubernetes {#scale-from-zero-on-kubernetes}

| Phép đo | Kết quả | Đợt |
| --- | --- | --- |
| Request đầu tiên tới cap-process khi đang 0 replica (`GET` lịch sử hồ sơ), qua endpoint công khai | 2,59 s (1,12 s khi đã chạy sẵn) | R1 EKS |
| Request đầu tiên tới cap-hr khi đang 0 replica (`/api/cap/hr/me`) | 2,16 s (1,09 s khi đã chạy sẵn) | R1 EKS |
| Giảm về 0 sau request cuối cùng | Khoảng 5 phút (`scaledownPeriod: 300`) | R1 EKS |

### Lỗi và phục hồi (bộ F) {#faults-and-recovery-suite-f}

Các request qua gateway trong lúc một dịch vụ phía sau bị dừng hoặc bị kill
(R3 Compose, ma trận lỗi trên authz, Hasura, cap-process, Kestra và APISIX):

| Phép đo | Kết quả |
| --- | --- |
| Lời gọi chậm nhất của mọi client khi một dịch vụ phía sau ngừng | 2,01 s (một `504` từ proxy của UI, hoặc một lần đọc GraphQL) |
| Tải lên, chạy lệnh và tải xuống khi cap-process bị dừng hoặc bị kill | `503` trong 0,00 tới 0,14 s, một `504` ở 2,00 s |
| Hồ sơ bị ghi dở | Không có (mọi hồ sơ đã tạo đều nhất quán) |

Phục hồi sau khi dịch vụ được khởi động lại (R1 Compose: một người đề nghị lặp
lại tải lên, quét, tạo và gửi, trong khi một quản lý đọc mỗi 0,5 s; dịch vụ bị
dừng bằng `docker stop`, hoặc bị kill bằng `SIGKILL`, trong 12 s):

| Dịch vụ | Phục hồi sau `stop` | Phục hồi sau `kill` |
| --- | --- | --- |
| PostgreSQL | 6,9 s | 2,0 s |
| Keycloak | 0,8 s (không lỗi khi ngừng: khóa và token đã được cache) | 0,4 s |
| dxos-authz | 0,2 s | 0,6 s |
| Hasura | 0,9 s | 5,1 s |
| APISIX | 2,3 s | 3,2 s |
| cap-process | 29,2 s | 16,5 s |
| Kestra | 0,4 s (không lỗi khi ngừng: outbox gửi lại) | 0,4 s |
| ClamAV (quét lại tiếp tục) | 20,5 s | 14,4 s |
| cap-ai | 0,1 s | 0,6 s |
| cap-ai-worker | 0,1 s | 0,1 s |

Tác động của workflow sau lỗi (R3 Compose): một ma trận lỗi 10 lượt với 137 lần
gửi, một `SIGKILL` Kestra 1 s sau 60 lần gửi song song, và PostgreSQL bị kill
trong lúc 80 lần gửi song song. Ngay sau các lỗi, một số đề nghị chưa có việc
cần duyệt và 31 sự kiện đang chờ gửi. Sau khoảng gửi lại 5 phút: **0 trên 277
đề nghị thiếu việc cần duyệt, 0 bản trùng**, và cả 293 sự kiện đã được gửi,
không có lỗi.

PostgreSQL bị kill trong lúc 80 lần gửi song song (R1 và R3 Compose): 27 lệnh
đã commit và 53 lệnh trả về `503`. Gửi lại cả 80 với cùng idempotency key cho
80 lần thành công; 27 lệnh đã commit trả lại đúng kết quả ban đầu, và mỗi hồ sơ
có đúng một dòng audit, một sự kiện và một biên nhận lệnh. PostgreSQL trả lời
được truy vấn đọc 1,1 s sau khi khởi động lại (R1).

Sao lưu và khôi phục (R3 Compose): sao lưu theo quy trình trong tài liệu, xóa
mọi volume dữ liệu, rồi chạy khôi phục. Cả 13 số dòng được so sánh đều bằng
nhau (người dùng, vai trò, ứng dụng, tệp, audit, tài liệu và đoạn AI, lượt chạy
Kestra, và các bảng khác); đăng nhập, đọc, tải tệp đính kèm và tải tài liệu thư
viện đều chạy, và một lần gửi mới có việc cần duyệt sau 4 s. Thời gian sao lưu
và khôi phục không được đo.

### Độ trễ tương tác {#interactive-latency}

| Phép đo | Kết quả | Đợt |
| --- | --- | --- |
| Trợ lý, câu trả lời có căn cứ với một trích dẫn (1 lần embedding câu hỏi và 2 lần gọi LLM) | 12,2 s | R3 Compose |
| Trợ lý, câu hỏi về tài liệu riêng của người khác (không có căn cứ) | 11,9 s | R3 Compose |
| Trợ lý, câu trả lời có căn cứ với một lần gọi LLM chậm (23,2 s) | 31,8 s | R3 Compose |
| Trợ lý, câu trả lời chung không truy xuất | 3,7 s | R2 AI |
| Thăm dò mô hình (LLM và EMBEDDING) | 5,3 s và 5,2 s (R3); 6,7 s và 5,8 s (R2) | R2, R3 |
| Tài liệu PDF và Markdown nhỏ được lập chỉ mục (`READY`) | Trong vòng 5 s | R3 Compose |
| Đăng nhập bằng authorization code và PKCE, ba người dùng demo | 376, 418 và 527 ms | R3 Compose |
| Danh sách GraphQL đầu tiên sau khi khởi động (lạnh), rồi các lần sau | 1,0 s, rồi 4 tới 50 ms | R2 AI |
| 210 lời gọi đo thời gian qua origin của UI | Trung vị 19 ms, lớn nhất 260 ms | R2 AI |
| Cập nhật trực tiếp: subscription của quản lý nhận một đề nghị vừa gửi | 0,89 s sau lệnh | R1 Compose |
| Việc cần duyệt hiện ra sau khi gửi | 3 s | R3 Compose |
| Tạo 5.000 đề nghị, rồi xem các trang danh sách theo phạm vi của từng vai trò | 5,9 s để tạo; 10 tới 78 ms mỗi trang | R1 Compose |

Độ trễ của mô hình phụ thuộc nhà cung cấp: các mô hình hosted miễn phí ở trên
chiếm phần lớn mọi thời gian của Trợ lý trong bảng này.

### Vấn đề đã biết khi tải dồn dập {#known-issue-under-bursts}

1.150 request GraphQL nhỏ từ một client, 20 request song song (R3 Compose):
1.138 request trả về `200` và 12 trả về `502` (khoảng 1%), do các kết nối tới
Hasura bị đóng trong lúc gateway dùng lại chúng. Khi dùng bình thường không
thấy `502` nào (0 trên 37 lời gọi trong smoke test R3, 0 trên 522 ở R2).

## Các bộ đo còn phải chạy cho v1.0.0 {#suites-still-to-run-for-v100}

!!! note "Trạng thái cho v1.0.0"
    M, P, L, D và F đã có bản ghi cho v1.0.0-rc.1 (xem
    [kết quả](#results-for-v100-rc1)). Còn phải chạy: W, O và Q, cùng các dòng
    Kubernetes của D và F.

| ID | Bộ đo | Đo gì | Chạy trên | Mức ưu tiên |
| --- | --- | --- | --- | --- |
| M | Micro | Go benchmark không cần cơ sở dữ liệu hay dịch vụ: bộ lập kế hoạch của Operator (`BuildPlan`, `GenerateDDL`, `GenerateHasuraOperations`) trên manifest sinh ra với 5, 20 và 50 bảng, và phân quyền của capability (`CanSee`, `Matches`) với phạm vi cá nhân, phòng ban, tổ chức và với bộ lọc hồ sơ lồng nhau. Mỗi phép đo có ns/op, B/op, allocs/op và một trần cấp phát | Máy bất kỳ | Bắt buộc |
| L | Tải và năng lực | Qua gateway, với tư cách người dùng đã đăng nhập: tạo đề nghị mua sắm, liệt kê đề nghị đang mở có bộ lọc, chạy lệnh kế tiếp, đọc lịch sử, liệt kê đề nghị của mình. Tập dữ liệu 10.000 và 100.000 đề nghị; tăng dần tốc độ đến cho tới khi không đạt mức dịch vụ; lặp lại với stack ghim vào 2 và 4 nhân; bộ nhớ đỉnh của từng dịch vụ. Đăng nhập bằng mật khẩu và làm mới token đo riêng | Máy benchmark | Bắt buộc |
| P | Chi phí phân quyền | Cùng một truy vấn danh sách ở phạm vi tổ chức, phòng ban và cá nhân trên 10.000, 100.000 và 1.000.000 dòng; p50 và p95 theo phạm vi và kích thước, kèm kế hoạch `EXPLAIN (ANALYZE, BUFFERS)` | Máy benchmark | Bắt buộc |
| W | Thông lượng workflow | Số tác động hoàn thành mỗi giây, độ trễ từ lúc commit lệnh tới lúc việc cần làm hiện ra (p50, p95), tồn đọng outbox, và thời gian xả sau một đợt dồn dập | Máy benchmark | Nên có |
| D | Triển khai | Thời gian `validate`, `plan` và `apply` cho manifest mua sắm (lần đầu và apply lại khi không đổi); từ cài đặt tới ứng dụng sẵn sàng đầu tiên trên một VM trống, có và không có image sẵn; `DXApplication` tới `Ready` trên EKS; thời gian sửa sai lệch và chi phí kiểm tra sai lệch mỗi lần reconcile; 1, 10 và 50 tài nguyên tới `Ready` kèm CPU và bộ nhớ của controller (`controller_runtime_reconcile_time_seconds`, `workqueue_depth`) | Máy benchmark, EKS | Bắt buộc |
| F | Tính đúng khi có lỗi | Trong một lần chạy tải ổn định: khởi động lại Kestra, kill cap-process giữa lúc chạy lệnh, xóa pod controller giữa lúc reconcile, thêm độ trễ và ngắt kết nối giữa cap-process và Kestra và giữa các dịch vụ với PostgreSQL. Thời gian phục hồi và số lần gửi lại; mọi bất biến phải giữ | Máy benchmark | Bắt buộc |
| O | Vận hành | Chạy ngâm hai giờ ở một nửa năng lực (độ dốc bộ nhớ, số kết nối, độ tăng outbox và audit); diễn tập sao lưu và khôi phục với 100.000 đề nghị và tệp của chúng (thời gian và điểm khôi phục); mức dùng tài nguyên khi rảnh và kích thước image; chi phí thuê một VM đáp ứng mức năng lực | Máy benchmark | Nên có |
| Q | Chất lượng | Recall@k và MRR của tìm kiếm thư viện cá nhân trên một bộ câu hỏi tiếng Việt có nhãn, so với một mốc tìm kiếm từ vựng; điểm Lighthouse và axe của Workspace UI, và kích thước bundle; OpenSSF Scorecard; quét image và quét web cơ bản | Máy benchmark, CI | Tùy chọn |

Ngoài phạm vi của v1.0.0: so sánh với sản phẩm khác, cổng chặn suy giảm trong
CI với một revision đối chứng được ghim, và triển khai nhiều node hoặc sẵn sàng
cao. Kết quả được công bố trong
[`benchmarks/`](https://github.com/nguyentin05/opendx-os/tree/main/benchmarks);
script benchmark và các bản ghi thô được giữ ngoài repository.

## Liên quan {#related}

- [Xác minh và bằng chứng](../contribute/verification.md)
- [Triển khai trên Kubernetes](../tasks/operate/deploy-kubernetes.md)
- [Triển khai workflow và sự kiện](api/events.md)
- [Sao lưu và khôi phục](../tasks/operate/backup-restore.md)
