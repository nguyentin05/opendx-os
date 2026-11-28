---
title: API tri thức
description: Đặc tả HTTP cho việc nhập dữ liệu tri thức và truy xuất dữ liệu theo phạm vi truy cập.
diataxis: reference
audience: [app-author, security-reviewer]
status: active
owner: platform
last_reviewed: 2026-11-23
---


# Các đặc tả hợp đồng chuẩn của RAG gốc

**Trạng thái:** Đặc tả hợp đồng chuẩn cho [ADR 0009](../../adr/0009-native-rag-identity-and-source-boundaries.md); chỉ tài liệu [phân quyền](authorization.vi.md) mới định nghĩa các điều kiện truy cập. `cap-ai` cung cấp các route này dưới `/api/cap/ai`: `GET /collections`, `POST /documents`, `GET /documents/{id}`, `POST /documents/{id}/versions`, `POST /documents/{id}/grants`, `DELETE /documents/{id}/grants/{userId}`, `POST /search`, `POST /answers`, `GET /documents/{id}/citations/{chunkId}` và `GET /ingestions/{jobId}`. Các endpoint `POST /collections`, `PUT /documents/{id}/policy` và `GET /admin/model-usage` hiện chưa được triển khai. Các cuộc hội thoại của chủ sở hữu được mô tả trong [các route của capability](../api/capability-routes.vi.md).

## Tuần tự hóa manifest Knowledge

Phần mở rộng chuẩn phiên bản 1 bên dưới `DXApplication.spec`:

```yaml
knowledge:
  sources:
    - id: hr_payroll
      path: knowledge/payroll_policy.pdf
      mediaType: application/pdf
      access:
        mode: RESTRICTED
        allowedRoles: [role_hr]
        grantsManagedBy: authorized_hr_admin
      indexingProfile: complex-pdf-v1
```

Đoạn này là ví dụ về đặc tả hợp đồng, không phải cấu hình được parser hiện tại chấp nhận. `id` ổn định trong phạm vi một ứng dụng; `path` được xác định tương đối so với gói ứng dụng, phải phân giải bên trong thư mục gốc bất biến của gói và không được phép thoát khỏi thư mục này thông qua việc duyệt đường dẫn hoặc symlink. `mediaType` phải khớp với dữ liệu đã được xác minh. `allowedRoles` phải là các vai trò đã được khai báo và hợp lệ; `grantsManagedBy` chỉ định một chính sách thẩm quyền đã được phê duyệt, không phải ID người dùng hoặc một chuỗi tùy ý có khả năng tự cấp quyền. Từ chối các tên policy/profile không xác định. ROLE và RESTRICTED là các chế độ dành cho gói ứng dụng; các nguồn PRIVATE cá nhân được đăng ký thông qua runtime đã xác thực, không thông qua YAML. RESTRICTED sử dụng các quyền cấp cho người dùng được chỉ định tại runtime, trong phạm vi giới hạn quyền tối đa của nó.

Phiên bản schema của phần mở rộng là 1; P4 phải lựa chọn và kiểm thử carrier tường minh của phần mở rộng này trong phiên bản API manifest/CRD hiện tại trước khi triển khai. Không sử dụng các bí danh phẳng một cách âm thầm (`file`, `contentType`, `visibility`, `allowedRoles` cấp cao nhất, `grantManagement`). Các manifest hiện có không khai báo knowledge vẫn hợp lệ. YAML, Go JSON tags, validation, planner, CRD/OpenAPI, app spec được lưu trữ và registry runtime phải sử dụng cùng một hệ thống tên trường. Các tên profile trong ví dụ là những khai báo yêu cầu profile được cấu hình thực tế, không phải các dependency parser đã được lựa chọn.

## Quyền sở hữu dữ liệu và các ràng buộc của capability

Tất cả các đối tượng bên dưới thuộc `cap_ai`. ID sử dụng UUID trừ khi có chỉ định khác; các tham chiếu đến ứng dụng/vai trò sử dụng định danh theo ADR 0005. Không bổ sung các cột workspace vào những đặc tả hợp đồng RAG mới. DDL vật lý chính xác phụ thuộc vào ADR 0005, framework migration và kế hoạch P2.

| Đối tượng | Định danh/bất biến bắt buộc |
| --- | --- |
| collections | id, app_id, scope APP/PERSONAL, owner_user_id đối với PERSONAL, status; bên gọi không thể chuyển quyền sở hữu của dữ liệu riêng tư sang người khác |
| documents | id, collection_id, owner_user_id, title, access_mode, policy_revision, active_version_id, revoked_at; chế độ cá nhân luôn cố định là PRIVATE |
| versions | id, document_id, source_kind UPLOAD/PACKAGE, sha256, phiên bản parser/chunker profile, state; phải có chính xác một trong hai trường file_id hoặc package_ref bất biến tùy theo loại nguồn |
| policies / ACL | giới hạn vai trò trên từng tài liệu và bộ giá trị duy nhất (document_id,user_id,action); thẩm quyền READ/MANAGE được tách biệt; không cho phép cấp quyền đối với nguồn cá nhân |
| bindings | app/entity_type/entity_id; quyền READ của bản ghi được liên kết là một điều kiện giao nhau bổ sung |
| elements / assets | ID phiên bản bất biến, parent/sequence/type/page/bbox/text/nội dung có cấu trúc/confidence; tham chiếu asset được bảo vệ, không tiết lộ thông tin nội bộ và checksum |
| chunks / chunk_elements | version/ordinal/text/content hash/liên kết element; duy nhất theo version+ordinal; chỉ mục tìm kiếm từ vựng hoạt động độc lập với trạng thái sẵn sàng của embedding |
| jobs | định danh duy nhất theo version+processing-profile, lease token/deadline, số lần thử, checkpoint, lỗi an toàn và trạng thái được lưu trữ bền vững |
| profiles / operations | mục đích model/phân loại/dimension nằm trong danh sách cho phép, chỉ lưu credential_ref, profile ID/revision bất biến; mỗi operation key có một bản ghi operation được lưu trữ bền vững với state, provider ID và bộ đếm token, không có tài khoản tiền tệ |
| processing approvals | phê duyệt của Platform Admin được kiểm toán, liên kết chính xác với provider/profile revision, mục đích, phân loại nguồn/truy vấn, đánh giá việc lưu giữ/sử dụng dữ liệu để huấn luyện và trạng thái bật; xem [phân quyền](authorization.vi.md) |
| conversations / messages | snapshot chỉ chủ sở hữu được truy cập và thông tin nguồn gốc dữ liệu; quyền READ trong lịch sử vẫn được duy trì sau khi thu hồi nguồn thông thường, nhưng bằng chứng được lưu giữ phải được xác thực lại quyền trước khi sử dụng |

Định danh nguồn logic chuẩn được giới hạn theo phạm vi, không bao giờ sử dụng checksum toàn cục: định danh tài liệu UPLOAD là `(collection_id, owner_user_id, initial_file_id)` và định danh phiên bản của nó là `(document_id, immutable_file_id)`. Việc đăng ký vào một collection khác sẽ cố ý tạo ra một đối tượng policy riêng và vẫn yêu cầu quyền đọc nguồn dữ liệu; thao tác này không kế thừa quyền được cấp từ collection khác. Định danh tài liệu PACKAGE là `(app_id, source_id)` và định danh phiên bản là `(document_id, immutable_package_revision, sha256)`; việc thay đổi dữ liệu trong cùng một revision bất biến là lỗi toàn vẹn dữ liệu. Các thay đổi processing-profile tạo ra job/chỉ mục dẫn xuất mới, không tạo bản sao của dữ liệu gốc chuẩn. Các lần đăng ký đồng thời có request key khác nhau nhưng cùng định danh nguồn theo phạm vi và payload đăng ký đã chuẩn hóa sẽ trả về cùng ID tài liệu/phiên bản chuẩn; metadata đăng ký xung đột sẽ trả về 409 mà không làm thay đổi dữ liệu gốc. Tính duy nhất ở DB và xử lý xung đột trong transaction thực thi quy tắc này một cách độc lập với receipt key.

`active_version_id` phải tham chiếu đến một phiên bản hoàn chỉnh, đủ điều kiện của cùng tài liệu. Các kiểm tra source kind/reference, tham chiếu cùng tài liệu và tính duy nhất của job phải được thực thi bằng các ràng buộc cơ sở dữ liệu, không chỉ dựa vào quy ước của UI. Các dữ liệu có cùng nội dung giữa những chủ sở hữu khác nhau không được hợp nhất quyền hạn. Các chỉ mục embedding dẫn xuất phải lưu revision của profile/model/dimension và không bao giờ trộn lẫn các dimension không tương thích; việc xây dựng lại chỉ mục không làm thay đổi byte dữ liệu gốc chuẩn.

## API Knowledge công khai

Tất cả các đường dẫn đều nằm dưới `/api/cap/ai`. Định danh được xác định từ context đã xác minh và thẩm quyền hiện tại trong DB. Việc từ chối truy cập tài nguyên được che giấu bằng phản hồi 404, không kèm title/excerpt/version. Chưa xác thực trả về 401; từ chối thay đổi policy/chuyển dữ liệu ra ngoài một cách tường minh trả về 403; dữ liệu đầu vào không hợp lệ trả về 400; phát lại request/revision xung đột trả về 409; request vượt kích thước cho phép trả về 413; media không được hỗ trợ trả về 415; nguồn không sạch trả về 422. Không có phản hồi quota: nền tảng không thực thi hạn mức chi phí bằng tiền. Các lỗi nội bộ không mong đợi trả về 5xx an toàn, không để lộ SQL, đường dẫn hoặc secret. Một lời gọi model có khả năng đã được gửi sẽ trả về 200 `SEARCH_ONLY` với reason `MODEL_CALL_UNCERTAIN`, hoặc 503 `MODEL_CALL_UNCERTAIN` khi bắt buộc phải tạo câu trả lời; trường hợp này được phân biệt với 503 `MODEL_UNAVAILABLE`.

| Method/path | Dữ liệu đầu vào và đầu ra |
| --- | --- |
| POST /collections | Phạm vi app/personal được yêu cầu và title; định danh do server quản lý; trả về collection ID sau khi tạo thành công và được phân quyền |
| GET /collections | Chỉ trả về danh sách collection hiển thị trong phạm vi được cấp quyền |
| POST /documents | `Idempotency-Key`; file_id, collection_id, title, visibility; visibility cá nhân chỉ được phép là PRIVATE; trả về 202 document_id/version_id/state QUEUED sau khi commit bền vững |
| GET /documents/{id} | Metadata/trạng thái có thể đọc; nếu không thì trả về 404 |
| POST /documents/{id}/versions | file_id CLEAN mới + idempotency key, quyền MANAGE; trả về 202 cùng các ID version/job bất biến |
| PUT /documents/{id}/policy | policy_revision dự kiến và mode/roles được phép; yêu cầu quyền MANAGE và tuân thủ giới hạn quyền; từ chối mở rộng quyền cá nhân |
| POST /documents/{id}/grants | user_id/action READ mục tiêu, quyền MANAGE và giới hạn quyền; luôn từ chối đối với dữ liệu cá nhân |
| DELETE /documents/{id}/grants/{userId} | Thu hồi quyền đã được phân quyền, kèm policy revision; không hỗ trợ quyền cấp cho dữ liệu cá nhân |
| POST /search | scope/query cùng bộ lọc collection tùy chọn; trả về các kết quả tìm kiếm từ vựng trên phiên bản đang hoạt động hoặc tìm kiếm kết hợp được phép và đã phân quyền |
| POST /answers | scope/query/max_citations/require_generation; xem đặc tả hợp đồng câu trả lời để biết các trường phản hồi đã triển khai và các phần mở rộng dự kiến |
| GET /documents/{id}/citations/{chunkId} | Bản xem trước source/asset của phiên bản đang hoạt động đã được xác thực lại quyền; không bao giờ trả về object key thô |
| GET /ingestions/{jobId} | Người đang có quyền READ đối với tài liệu có thể xem tiến trình an toàn; nếu không thì trả về 404 được che giấu |
| GET /admin/model-usage | Yêu cầu quyền operations tường minh; trả về dữ liệu tổng hợp về operation/token, không bao gồm nội dung riêng tư |

Đăng ký thông qua POST chỉ chấp nhận trạng thái CLEAN: không tạo tài liệu WAITING_SCAN trong đặc tả hợp đồng MVP này. Bản thân thao tác tải lên có thể vẫn bị cách ly cho đến khi dịch vụ quét hoàn tất. Một lần đăng ký thành công phải commit đồng thời document/version/job/audit và idempotency receipt; không bao giờ trả về 202 trước khi commit. Tính duy nhất của receipt dựa trên actor+app+action+key cùng fingerprint của payload đã chuẩn hóa; khi phát lại, hệ thống kiểm tra lại quyền truy cập hiện tại, trả về kết quả ban đầu nếu payload giống nhau và trả về 409 nếu payload không khớp. Request body không được phép thiết lập owner, các khai báo allowed-role hoặc trạng thái quét. Nội dung thay đổi phải được tạo thành file/version bất biến mới.

Các trường của kết quả tìm kiếm/trích dẫn: document_id, version_id, chunk_id, page (có thể null đối với Markdown), section_path, element_ids, bbox (có thể null), source_url tại route trích dẫn được bảo vệ; kết quả tìm kiếm bổ sung excerpt/score đã được phân quyền. `max_citations` phải được giới hạn theo đặc tả hợp đồng cấu hình P7. Không được để bên gọi tự kiểm soát các giới hạn request/parse/context không bị giới hạn; các giới hạn số phải được xác định trong kế hoạch của phase chịu trách nhiệm trước khi viết code.

[Đặc tả hợp đồng câu trả lời](answers.vi.md) chịu trách nhiệm về tuần tự hóa câu trả lời và các kết quả từ chối trả lời; không bao giờ được ngụ ý rằng quá trình tạo câu trả lời đã diễn ra đối với kết quả chỉ tìm kiếm. Các endpoint APP/PERSONAL hiện có tiếp tục duy trì ranh giới theo vai trò được chọn/chủ sở hữu. Đường dẫn chat mới bổ sung khả năng truy xuất nhiều nguồn `AGENT`: server phân giải tất cả membership hiện tại trong DB và các nguồn PERSONAL chỉ chủ sở hữu được truy cập, đồng thời chỉ chấp nhận câu hỏi trong request của lượt hội thoại. Cả client lẫn model đều không thể cung cấp thẩm quyền vai trò hoặc lựa chọn model/provider/profile. APP và PERSONAL hỗ trợ kết hợp FTS + Embedding trong phạm vi giới hạn khi được phân quyền và đáp ứng điều kiện; nếu không, phải duy trì FTS đã được phân quyền. Việc xử lý nguồn/truy vấn PERSONAL trên nền tảng lưu trữ yêu cầu phê duyệt độc lập có kiểm toán trong [chính sách xử lý mô hình](authorization.vi.md#chính-sách-xử-lý-mô-hình), không chỉ cần một slot đang hoạt động.

Việc lưu trữ chat giữ lại snapshot lịch sử của message chỉ chủ sở hữu được truy cập, kèm thông tin nguồn gốc dữ liệu. Việc thu hồi nguồn thông thường không ảnh hưởng đến khả năng đọc các snapshot này của chủ sở hữu cuộc hội thoại; tuy nhiên, các route truy cập bản gốc/trích dẫn hiện tại vẫn thực thi quyền READ đối với nguồn, và mọi context tạo sinh mới đều phải xác thực lại quyền đối với lịch sử có nguồn gốc từ dữ liệu nguồn. Xem [chính sách bản ghi hội thoại lịch sử](authorization.vi.md#lựa-chọn-source-agent-và-bản-ghi-hội-thoại-lịch-sử). [API cuộc hội thoại của chủ sở hữu](../api/capability-routes.vi.md#các-cuộc-hội-thoại-của-chủ-sở-hữu) lưu trữ các lượt hội thoại. Câu trả lời theo phạm vi được chọn vẫn không lưu trạng thái (stateless).

## Công bố ứng dụng và lập chỉ mục

`POST /internal/v1/package-sources/reconcile` chấp nhận `{schema_version: 1,
app_id, publication_generation, spec_digest}` thông qua listener nội bộ riêng biệt
và OIDC subject của dispatcher có phạm vi quyền hạn hẹp do môi trường triển khai
cung cấp. Endpoint này không chấp nhận snapshot nguồn, byte dữ liệu, địa chỉ
artifact hoặc giới hạn quyền cấp do bên gọi cung cấp. cap-ai đọc lại thẩm quyền
Core hiện tại và xác minh độc lập các artifact bất biến trước khi reconcile.
Các generation cũ hoặc được phát lại không thể khôi phục những nguồn đã bị gỡ bỏ.
Việc công bố trạng thái Ready và thông báo được lưu trữ bền vững phải được commit
cùng nhau; các lần thử gửi lại vẫn được duy trì khi Operator ngừng hoạt động.
Các thao tác đọc và kích hoạt xác thực độc lập Core hiện tại, source incarnation
và authorization generation, không phụ thuộc vào quá trình gửi thông báo.
Xem [tích hợp tri thức từ gói ứng dụng](../../guides/knowledge/package-knowledge.vi.md).

**App Ready** có nghĩa là cấu hình ứng dụng đã được công bố thành công. **Knowledge Source Ready** có nghĩa là nguồn dữ liệu đã có đầy đủ nội dung tìm kiếm từ vựng đủ điều kiện và thông tin nguồn gốc được bảo vệ. Trạng thái sẵn sàng của embedding là một trạng thái riêng của chỉ mục dẫn xuất. Operator không bao giờ chờ các lời gọi parser/model trong quá trình apply và không phải là dependency tại thời điểm xử lý request.

Nội dung nguồn thay đổi sẽ được lập chỉ mục bất đồng bộ. Giữ lại phiên bản trước đó đủ điều kiện trong khi cùng source ID vẫn còn được khai báo, đồng thời áp dụng giới hạn policy hiện tại của nguồn. Một source ID đã bị gỡ bỏ sẽ bị từ chối ngay tại thời điểm commit publication, ngay cả khi các chunk cũ vẫn còn. Transaction công bố của worker so sánh publication generation/khai báo nguồn hiện tại, trạng thái policy/nguồn, lease token và trạng thái hoàn chỉnh của candidate; thao tác công bố phải được thực hiện toàn bộ hoặc không thực hiện gì. Các worker hoàn tất muộn không thể khôi phục những nguồn đã bị gỡ bỏ. Những lần reconcile không liên quan không được đặt lại tài liệu đã tải lên/quyền đã cấp.

## Nhập dữ liệu và DocIR

Trạng thái job được lưu trữ bền vững: QUEUED -> CLAIMED -> PARSING -> CHUNKING -> READY_CANDIDATE -> ACTIVE; lỗi tạm thời chuyển sang RETRY_WAIT, lỗi nghiêm trọng/hết số lần thử lại chuyển sang FAILED, nguồn bị thu hồi chuyển sang BLOCKED. Lease hết hạn có thể được thu hồi để sử dụng lại; lease token cũ không thể ghi/công bố dữ liệu. Nội dung trước đó đang hoạt động được giữ lại cho đến khi thay thế nguyên tử. Chính sách thử lại/đồng thời/thời hạn lease yêu cầu các giá trị P5 tường minh.

DocIR bảo toàn cấu trúc phân cấp heading, code fence, các hàng logic trong bảng cùng header/unit, rowspan/colspan khi được hỗ trợ, page/bbox/element ID, nguồn gốc hình ảnh và confidence. Caption tổng hợp do model tạo phải được gắn nhãn và không bao giờ được xem là dữ liệu nguồn xác thực. Việc phân đoạn nội dung phải bảo toàn mối quan hệ `>=10,000,000 VND -> Director` cùng thông tin nguồn gốc tại trang 4. P5 lựa chọn parser adapter chỉ sau khi đánh giá các mẫu đại diện về tiếng Việt/PDF/bảng/tài liệu quét; tại đây chưa lựa chọn dependency Docling.

Event envelope: event_id, event_type `ai.document.version.registered`, schema_version 1, app_id, document_id, version_id, source_kind, source_ref, occurred_at. Không chứa byte dữ liệu tài liệu, văn bản riêng tư, thông tin xác thực hoặc các khai báo vai trò từ client. DB job poller là đủ cho MVP; các tác động phải có tính idempotent khi nhận sự kiện trùng lặp.

## Nền tảng registry model toàn cục (R1)

Đây là đặc tả hợp đồng chuẩn cho nền tảng registry tùy chọn đã được triển khai; việc triển khai không đồng nghĩa với việc hệ thống đã đáp ứng điều kiện đưa vào production. `RAG_GLOBAL_MODEL_REGISTRY_ENABLED` mặc định là `false`. Cấu hình này không thay thế các điều kiện xác nhận model/source hoặc policy hiện có. Khi đang OFF, giữ nguyên hành vi sử dụng tệp triển khai của Plan05 hiện tại: `embed_profile` và `generate_profile` có thể lựa chọn chính xác các revision profile hiện có theo những điều kiện hiện hành. Đây là cấu hình triển khai cũ, không phải cấu hình ghi đè từ ứng dụng hoặc người dùng. Tìm kiếm từ vựng đã được phân quyền vẫn khả dụng mà không cần model hoặc pgvector.

Khi đang ON, cơ sở dữ liệu là nguồn có thẩm quyền duy nhất đối với các binding của slot `ACTIVE` trên toàn bộ bản cài đặt. Có chính xác một slot cho mỗi loại `EMBEDDING`, `LLM` và `VLM`; một slot có thể chưa được liên kết. `RERANKING` được dành riêng và vô hiệu hóa cho đến khi có một đợt mở rộng riêng. Không được đặt lựa chọn model trong manifest ứng dụng, workflow, request UI hoặc tùy chọn người dùng. Tên capability ánh xạ đến các giá trị `purpose` của profile hiện có trong cơ sở dữ liệu như sau:

| Capability | Profile purpose hiện có | Binding R1 |
| --- | --- | --- |
| `EMBEDDING` | `EMBED` | Profile ID và revision chính xác |
| `LLM` | `GENERATE` | Profile ID và revision chính xác |
| `VLM` | None | Được dành riêng, chưa liên kết; không bao giờ ánh xạ thay thế sang tạo văn bản |
| `RERANKING` | None | Được dành riêng, vô hiệu hóa |

Binding không tồn tại, profile bị vô hiệu hóa/không đủ điều kiện hoặc adapter đã cấu hình không khả dụng sẽ trả về `MODEL_UNAVAILABLE` đối với thao tác model bắt buộc. Khi đang ON, tuyệt đối không âm thầm chuyển sang `embed_profile`/`generate_profile`, revision, provider hoặc capability khác. Tìm kiếm sẽ chuyển sang FTS đã được phân quyền khi embedding không khả dụng. Câu trả lời giữ nguyên cơ chế dự phòng SEARCH_ONLY theo phạm vi hiện có khi việc tạo câu trả lời là tùy chọn; khi có bằng chứng truy cập được và `require_generation=true`, nếu không thể tạo câu trả lời thì trả về 503 `MODEL_UNAVAILABLE`. Trường hợp không có bằng chứng vẫn trả về NO_EVIDENCE mà không gọi model. Việc từ chối policy được phân biệt với tình trạng model không khả dụng. Kích hoạt slot không đồng nghĩa với việc phê duyệt chuyển dữ liệu PERSONAL ra ngoài: quá trình xử lý nguồn và truy vấn vẫn phải đáp ứng độc lập [chính sách xử lý mô hình](authorization.vi.md#chính-sách-xử-lý-mô-hình). Các migration tùy chọn 0008–0010 triển khai việc xử lý PERSONAL có kiểm toán và xử lý AGENT theo từng nguồn. Bật chúng thông qua [hướng dẫn triển khai](../../guides/knowledge/models.vi.md).

Cấu hình khởi động chỉ có thể khai báo candidate và các tham chiếu adapter/secret; không thể ghi đè con trỏ `ACTIVE` trong cơ sở dữ liệu hoặc tự động nâng cấp candidate thành phiên bản hoạt động. Thông tin xác thực thô không bao giờ được đưa vào cơ sở dữ liệu, trình duyệt, log hoặc gói ứng dụng. Endpoint và adapter phải nằm trong danh sách cho phép của môi trường triển khai, không được lựa chọn từ request. Các API hosted là adapter được hỗ trợ đầu tiên; việc phục vụ model cục bộ trong Tier 1 là công việc tương lai, hiện chưa có model cục bộ đi kèm.

Giữ lại `cap_ai.model_profiles`, các danh sách cho phép của policy, định danh revision profile chính xác và các bản ghi `cap_ai.model_operations` được lưu trữ bền vững. Generation của embedding query/index phải thống nhất về định danh và dimension đó; thay đổi slot không được gán nhãn lại hoặc âm thầm trộn lẫn các vector hiện có. Các migration của registry được bổ sung sau `0004_models_vectors.sql`; checksum của các migration đã áp dụng tuyệt đối không được thay đổi, ngoại trừ đợt rebase phối hợp một lần được ghi nhận trong [ADR 0010](../../adr/0010-model-operations-without-monetary-admission.md), yêu cầu kiểm tra checksum trước và xây dựng lại cơ sở dữ liệu có chỉ định rõ ràng. `dxos_ai_gateway` giữ nguyên các quyền policy theo phạm vi và các giao diện operation chỉ dành cho gateway, đồng thời chỉ được bổ sung khả năng phân giải slot chỉ đọc và thực thi embedding lease-profile có fencing. Cả hai thao tác đọc đều trả về declaration digest bất biến đã lưu trữ. Runtime kiểm tra digest này với profile, adapter và metadata provider đã được chuẩn hóa, xác thực trước khi chấp nhận slot hoặc lease pin. Sai lệch endpoint hoặc loopback sẽ khiến hệ thống báo không khả dụng ngay cả khi danh sách candidate trống; trạng thái enabled không thuộc định danh declaration. Không endpoint hoặc secret thô nào được lưu trữ. Việc nhập candidate sử dụng một deployment identity riêng với phạm vi quyền hạn hẹp; không identity nào trong hai identity này được cấp quyền ghi toàn bộ các bảng `cap_ai`. Các hoạt động xác nhận điều kiện trong tương lai, promotion và rollback yêu cầu thẩm quyền Platform Admin, không bao giờ sử dụng thẩm quyền application-admin. Nền tảng này không cung cấp route thay đổi trạng thái trong production và không cấp quyền quản trị tương ứng.

### Ảnh hưởng đến thành phần sử dụng và rà soát đặc tả hợp đồng

| Thành phần sử dụng | Tích hợp bắt buộc khi registry được bật |
| --- | --- |
| Thiết lập model cho cap-ai HTTP và worker | Tôn trọng cờ mặc định OFF; phân giải slot DB khi ON mà không dự phòng về tham chiếu tệp |
| Tạo embedding query và index | Phân giải EMBEDDING, cố định revision/dimensions chính xác, duy trì trạng thái sẵn sàng tìm kiếm từ vựng độc lập |
| Dịch vụ trả lời | Phân giải LLM và phân biệt model không khả dụng với việc bị từ chối policy; duy trì cơ chế dự phòng theo phạm vi và bước xác thực quyền cuối cùng |
| Worker đánh giá trong tương lai | Sử dụng cùng định danh slot/revision và các điều kiện policy/accounting hiện có; không có cơ chế ghi đè model riêng |
| CLI quản trị triển khai | `dxos-model` là phần mở rộng quản trị bị giới hạn: operator đã xác thực, các tài khoản đăng nhập triển khai chuyên biệt và các hàm SQL có kiểm toán. Đây là công cụ ngoài luồng, không phải một route |
| Vai trò cấp phát model | Chỉ được nhập candidate trong phạm vi hẹp, không được kích hoạt hoặc ghi toàn bộ bảng |
| App Shell/UI | Không có bộ chọn model hoặc thông tin xác thực; hiển thị các kết quả không khả dụng/search-only hiện có và loại bỏ context cũ |

Phần mở rộng quản trị không bổ sung tập hợp endpoint HTTP. Không có route thay đổi trạng thái công khai, không có Admin UI và không tự động kích hoạt: `dxos-model` chạy trong context triển khai được bảo vệ, sử dụng token file hoặc stdin; mỗi thao tác thay đổi là một hàm SQL transaction xác minh chính xác session, `role_operator` hiện tại của Core và slot revision được kỳ vọng trước khi ghi dữ liệu. Khởi động và các lệnh `validate`/`import` không bao giờ thực hiện promotion; một lần kiểm tra `verify` tổng hợp không bao giờ thực hiện promotion hoặc cấp quyền xử lý dữ liệu. Xem [đặc tả hợp đồng CLI](../cli/dxos-model.vi.md).

Rà soát đặc tả hợp đồng khi registry ở cả trạng thái OFF và ON: OFF duy trì các tham chiếu profile chính xác theo cơ chế cũ; ON sử dụng một nguồn thẩm quyền slot DB duy nhất ngay cả khi có các tham chiếu tệp. Xác nhận rằng manifest và request không thể lựa chọn model, các slot không tồn tại vẫn duy trì FTS đã được phân quyền và thao tác tạo câu trả lời bắt buộc trả về kết quả không khả dụng. Đây là các trường hợp nghiệm thu khi rà soát/triển khai, không phải kết quả kiểm thử phân quyền runtime. Nền tảng này điều chỉnh vùng lưu trữ capability tùy chọn và ranh giới phân quyền hiện có của nền tảng; không thay đổi ADR nào đã được chấp thuận. Việc phê duyệt provider cho production và các route vòng đời trong tương lai vẫn là công việc riêng.

## Model Gateway

Chỉ sử dụng các profile tạo sinh/embedding đã được cấu hình; không chấp nhận key, URL provider hoặc credential ref từ bên gọi. Gateway xác minh độc lập policy xử lý và thẩm quyền hiện tại trước mỗi thao tác bên ngoài, sau đó nhận quyền sở hữu một bản ghi operation được lưu trữ bền vững, kiểm tra lại sau khi chờ cơ sở dữ liệu, ghi nhận ý định gửi request và kiểm tra thẩm quyền thêm một lần ngay trước khi gọi adapter đã được liên kết. Adapter được gọi tối đa một lần cho mỗi operation key. Kết quả từ provider không xác định sẽ ghi nhận trạng thái `UNCERTAIN`; ý định đã lưu trữ ngăn chặn mọi lần gửi lại sau đó. Khi policy/thẩm quyền không khả dụng, hệ thống sẽ từ chối theo nguyên tắc an toàn (fail closed). Công tắc ngắt khẩn cấp vẫn duy trì FTS đã được phân quyền.

Bản ghi operation lưu trữ actor, app được quy kết, profile ID/revision, purpose, fingerprint, trạng thái vòng đời, provider request ID tùy chọn có giới hạn, bộ đếm token đầu vào/đầu ra, mã lỗi đã được làm sạch và giới hạn kích thước cùng latency. Bản ghi này không bao giờ lưu prompt body, byte dữ liệu nguồn, response hoặc key. Số lượng token là bằng chứng quan sát, không phải khoản phí; chúng chỉ được ghi nhận khi trạng thái là `SUCCEEDED`. Mỗi phê duyệt thực tế theo provider/data-class/purpose và mỗi lần xác nhận điều kiện vận hành phải được cấp phát một cách tường minh; đặc tả hợp đồng này không phê duyệt bất kỳ provider nào. [Quy kết và trạng thái lưu trữ bền vững](authorization.vi.md#quy-kết-thao-tác-model-và-trạng-thái-lưu-trữ-bền-vững) quy định các operation chỉ dành cho PERSONAL được gán cho ứng dụng thư viện và các operation AGENT đa ứng dụng được gán cho ứng dụng Ready thực sự được cấu hình bằng `AI_AGENT_PROCESSING_APP_ID`. Ứng dụng đó không bao giờ thay thế cho việc phân quyền hoặc phân loại nguồn dữ liệu.
