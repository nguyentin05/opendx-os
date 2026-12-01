---
title: Định danh RAG gốc và ranh giới nguồn dữ liệu
description: Định danh RAG, phân quyền truy cập nguồn dữ liệu và các ranh giới của mô hình.
diataxis: explanation
status: active
last_reviewed: 2026-11-20
source_reviewed: 2026-11-20
---

# ADR 0009: Định danh RAG gốc và ranh giới nguồn dữ liệu

[ADR 0011](0011-python-intelligence-runtime.md) cập nhật các quyết định bên dưới liên quan đến runtime, quản trị mô hình, parser và triển khai. [ADR 0014](0014-global-model-processing-policy.md) thay thế các điều khoản bên dưới về chính sách xử lý theo từng ứng dụng, từng mục đích và từng revision; tất cả các quyết định về quyền hạn đối với nguồn dữ liệu và bảo mật vẫn được giữ nguyên.

- **Trạng thái:** Đã chấp thuận; triển khai một phần. Các chức năng nhập dữ liệu tri thức từ package và dữ liệu tri thức cá nhân, truy xuất theo phạm vi, trích dẫn và các cuộc hội thoại của chủ sở hữu đã được phát hành trong #70 (v0.2.0) và #103. Danh sách đăng ký bên dưới liệt kê các điều kiện vẫn chưa được đáp ứng. D10, các yêu cầu về reservation/settlement và quy tắc applied-migration đã được thay thế bởi [ADR 0010](0010-model-operations-without-monetary-admission.md); tất cả các quyết định khác, bao gồm cả các quyết định về bảo mật, vẫn được giữ nguyên.
- **Ngày:** 2026-11-13
- **Chủ sở hữu quyết định:** Chủ sở hữu repository/sản phẩm; người phụ trách issue `nguyentin05` là người chịu trách nhiệm được đề xuất, đang chờ xác nhận định danh và phân công.

[ADR 0007](0007-keycloak-authenticates-platform-authorizes.md) đã được chấp thuận và chịu trách nhiệm về định danh cũng như phân quyền của nền tảng. Đề xuất RAG này được đánh số lại từ 0007 thành 0009 trong quá trình tích hợp để tránh trùng với quyết định đó.

## Bối cảnh và các yếu tố phụ thuộc {#context-and-dependencies}

SQL hiện tại và các thành phần sử dụng tại thời điểm thực thi vẫn chỉ tương thích một phần với mô hình tổ chức đã được chấp thuận; ADR 0005 ghi nhận mô hình mục tiêu. Danh mục nguồn dữ liệu chi tiết và tiến độ triển khai được lưu trữ cục bộ theo môi trường của người dùng. Các số ADR 0005 và 0006 được dành riêng cho issue #9 và #10. Quyết định này không thay thế trách nhiệm của hai ADR đó.

ADR 0005 chịu trách nhiệm về mô hình mục tiêu một tổ chức và việc thay thế các điều khoản liên quan đến workspace trong ADR 0001/0003 cũng như các đặc tả hợp đồng dùng chung. ADR 0006 chịu trách nhiệm về vị trí đặt logic nghiệp vụ của ứng dụng; tại đây không lựa chọn app-service hook hoặc tính năng command-payload nào.

## Các quyết định và danh sách nghiệm thu {#decisions-and-acceptance-register}

D01–D06 ghi nhận các phê duyệt trong cuộc trao đổi ngày 2026-11-13. Bản sửa đổi đặc tả hợp đồng theo hướng ưu tiên RAG, đã được chủ sở hữu phê duyệt bên dưới, có ngày 2026-11-18. Việc chấp thuận ADR chính thức khác với việc phê duyệt một phiên triển khai; các yêu cầu mục tiêu này không khẳng định rằng cơ chế thực thi trong runtime đã hoàn tất.

| ID | Quyết định / trạng thái | Bằng chứng nghiệm thu / điều kiện còn lại |
| --- | --- | --- |
| D01 | Một tổ chức, không sử dụng workspace, `app_id` và `org_unit_id` độc lập; mô hình mục tiêu do chủ sở hữu cung cấp thông qua issue #9 | [ADR 0005](0005-department-and-application-data-model.md) đã được chấp thuận và hợp nhất cục bộ tại a0f7781; PR #59 hướng đến feat/db-org-model. Vẫn cần đồng bộ các đặc tả hợp đồng dùng chung/runtime và ánh xạ tập dữ liệu trước khi migration |
| D02 | Ứng dụng thư viện cá nhân đã đăng ký; mỗi người dùng sở hữu một thư viện `PRIVATE` trên các ngữ cảnh ứng dụng; không chia sẻ và không có quyền vượt qua kiểm soát dành cho quản trị viên | Người dùng đã chọn rõ ràng thư viện cá nhân, quyền chỉ dành cho chủ sở hữu và đề xuất thư viện đã đăng ký; P1/P2 phải chứng minh các route truy cập tệp gốc thực thi đúng quyền sở hữu |
| D03 | Bảo toàn dữ liệu hiện có; chặn migration cho đến khi các ánh xạ được xác định rõ ràng | Người dùng đã phê duyệt phương án migration thận trọng; các ánh xạ thực tế từ workspace sang installation/app/department phụ thuộc vào từng môi trường triển khai và phải được xem xét trước khi áp dụng |
| D04 | Vai trò nghiệp vụ có thẩm quyền từ DB; Keycloak chỉ quản lý định danh; kiểm tra tư cách thành viên hiện tại tại thời điểm bắt đầu request và trước khi gửi dữ liệu ra ngoài/trả phản hồi; khi có lỗi thì từ chối truy cập | Người dùng đã chọn DB làm nguồn có thẩm quyền; commit thay đổi vai trò trong DB có kiểm toán là nguồn dữ liệu có thẩm quyền. P1 phải xác định ranh giới Hasura/session, các giá trị mặc định của vai trò được chọn và định danh dịch vụ có phạm vi; không đồng bộ bản sao tư cách thành viên từ Keycloak |
| D05 | Schema tri thức lồng nhau và cơ chế xác định mức độ tin cậy theo từng loại nguồn | Người dùng đã phê duyệt schema lồng nhau; các trường chuẩn và điều kiện chính sách nằm trong các đặc tả hợp đồng được liên kết; việc triển khai parser/CRD/spec được lưu trữ vẫn thuộc P4 |
| D06 | Hạn chế chung trước đây đối với PERSONAL hosted; được D07 thay thế rõ ràng vào ngày 2026-11-18 | Chỉ được giữ lại làm lịch sử quyết định; không còn là chính sách xử lý mục tiêu |
| D07 | PERSONAL EMBED/GENERATE trên hosted yêu cầu Platform Admin phê duyệt mục đích/provider/profile-revision có kiểm toán, xem xét retention/training-use, trạng thái được bật và phân loại source/query độc lập hợp lệ; không yêu cầu từng người dùng opt-in | Bản sửa đổi theo hướng ưu tiên RAG đã được chủ sở hữu phê duyệt; các điều kiện chuẩn nằm trong tài liệu phân quyền; các hạn chế Go/SQL hiện có cần được bổ sung bằng migration và triển khai |
| D08 | Các nguồn của AGENT được lựa chọn phía máy chủ từ toàn bộ tư cách thành viên vai trò hiện tại trong DB, cộng với các nguồn PERSONAL chỉ dành cho chủ sở hữu | Giữ nguyên ADR 0007 đối với các API Hasura/capability hiện có sử dụng vai trò được chọn; không trao quyền có thẩm quyền về vai trò cho client/JWT/LLM |
| D09 | Các snapshot tin nhắn lịch sử chỉ dành cho chủ sở hữu vẫn được giữ lại sau khi nguồn/vai trò bị thu hồi thông thường; các liên kết yêu cầu quyền truy cập nguồn hiện tại và dữ liệu đã bị thu hồi không được đưa vào ngữ cảnh mới | Các thành phần tiêu thụ dữ liệu hội thoại/ngữ cảnh mới phải thực thi riêng quyền sở hữu bản ghi hội thoại và quyền đối với bằng chứng |
| D10 | Các lệnh gọi mô hình Agent giữa các ứng dụng sử dụng một ứng dụng Ready thực sự, được cấu hình bằng `AI_AGENT_BILLING_APP_ID` cho tài khoản ngân sách APP hiện có | Phương án hạch toán MVP mang tính thực tiễn, không phải quyền truy cập nguồn dữ liệu; quản trị viên cấp ngân sách, mỗi nguồn dữ liệu thực tế vẫn được phân quyền độc lập; phạm vi thanh toán chuyên biệt của nền tảng được hoãn lại |

## Cơ sở lý do và các phương án thay thế {#rationale-and-alternatives}

Một ứng dụng thư viện đã đăng ký giúp duy trì quan hệ `core.files.app_id` dùng chung theo yêu cầu, trong khi chính sách tài nguyên vẫn thuộc quyền quản lý của cap_ai. Việc mở rộng để tệp có chủ sở hữu độc lập với ứng dụng được hoãn lại vì sẽ làm mở rộng phạm vi migration Core và các thay đổi về phân quyền. Không bao giờ tự tạo một `app ID` chưa đăng ký, làm suy yếu một FK hoặc hardcode tên ứng dụng thư viện trong các handler dùng chung.

Cấu trúc `access` lồng nhau giúp giữ khai báo bảo mật trong cùng một vị trí và loại bỏ sự nhập nhằng giữa các ví dụ dạng phẳng và dạng lồng nhau trước đây. Các quyền được cấp cho người dùng cụ thể tại runtime chỉ áp dụng cho những tài liệu ứng dụng đủ điều kiện, không bao giờ áp dụng cho tài liệu cá nhân. Quyền xử lý mô hình độc lập với quyền READ và độc lập với chủ thể chi trả cho hoạt động suy luận.

## Sửa đổi đặc tả hợp đồng và những thay đổi cần triển khai (2026-11-18) {#contract-amendment-and-implementation-delta-2026-11-18}

D07 thay thế rõ ràng D06 và các điều khoản chung trước đây về PERSONAL hosted trong các đặc tả hợp đồng RAG authorization/API/answer cũng như hướng dẫn thiết lập mô hình. D07 không thay thế bất kỳ ADR nào đã được chấp thuận.

Cụ thể, ADR 0007 vẫn giữ nguyên cơ chế xác thực Keycloak, các vai trò nghiệp vụ được cấp từ DB và cơ chế phân quyền theo vai trò được chọn đối với các API Hasura/capability hiện có, bao gồm cả hành vi cache/subscription đã được tài liệu hóa. Luồng AGENT mới tự phân giải và kiểm tra mới toàn bộ tập hợp tư cách thành viên DB của nó; luồng này không được âm thầm mở rộng quyền của các API hiện có.

[Phân quyền](../reference/rag/authorization.md) là tài liệu chịu trách nhiệm về các điều kiện chi tiết liên quan đến nguồn dữ liệu, xử lý, bản ghi hội thoại và thanh toán. Bản sửa đổi đã ghi nhận những khoảng trống sau trong quá trình triển khai trước khi có harness.

| Thành phần tạo/tiêu thụ tại thời điểm sửa đổi | Triển khai được ghi nhận và thay đổi bắt buộc |
| --- | --- |
| `capabilities/internal/knowledge/models/policy.go` và `models/authority.go` | Chỉ chấp nhận APP/PERSONAL và từ chối hoàn toàn PERSONAL hosted; bổ sung quyền có thẩm quyền của AGENT và các quyết định PERSONAL được phê duyệt rõ ràng từ DB, không tin cậy các phân loại trong request |
| `capabilities/internal/knowledge/embedding.go` | `semanticCandidates` chỉ chấp nhận APP; bổ sung truy xuất hybrid PERSONAL chỉ dành cho chủ sở hữu và AGENT theo từng nguồn, kiểm tra chính sách độc lập cho từng nguồn, cố định revision/dimension và phương án dự phòng FTS đã được phân quyền |
| `capabilities/internal/knowledge/answers.go` | Chấp nhận APP/PERSONAL, yêu cầu LOCAL đối với việc tạo nội dung PERSONAL và một thành phần đọc theo vai trò được chọn; tích hợp PERSONAL hosted đã được phê duyệt và quyền có thẩm quyền của AGENT theo từng nguồn, đồng thời kiểm tra lại lần cuối toàn bộ bằng chứng/chính sách được cung cấp |
| `cap-ai/0001_metadata_jobs.sql` | `enforce_identity` và `read_document` ban đầu yêu cầu LOCAL_ONLY đối với các tệp tải lên cá nhân; giữ nguyên các cơ chế kiểm tra quyền sở hữu/tệp gốc, đồng thời cho phép các chính sách xử lý được phê duyệt rõ ràng thông qua một migration mới |
| `cap-ai/0004_models_vectors.sql` | `model_policy`, `worker_model_policy` và `queue_embeddings` cấm các nguồn riêng tư hosted; phê duyệt query bị ràng buộc với ứng dụng và có phân loại NON_PERSONAL. Bổ sung phê duyệt PERSONAL/query độc lập, xem xét mục đích và retention/training-use, phân quyền AGENT theo từng nguồn và điều kiện đủ tương ứng đối với vector/worker |
| `cap-ai/0005_model_registry.sql` và runtime resolver | Các slot đang hoạt động xác định profile, không xác định phê duyệt source/query. Giữ nguyên các binding và digest bất biến; chỉ Platform Admin được quản lý vòng đời trên phạm vi toàn bộ installation, không kế thừa quyền phê duyệt từ việc kích hoạt |
| Các thành phần tiêu thụ dữ liệu chat persistence/context và API/App Shell mới | Bổ sung các cuộc hội thoại/snapshot tin nhắn chỉ dành cho chủ sở hữu cùng nguồn gốc dữ liệu; giữ quyền READ trong lịch sử sau khi thu hồi, nhưng lọc lịch sử có nguồn gốc từ source khỏi mọi context mới bằng cách kiểm tra quyền hiện tại |
| Các thành phần tạo thao tác mô hình/hạch toán | Giữ nguyên reservation/settlement của Gateway, thông tin quy kết về ứng dụng thư viện thực tế và định danh worker; liên kết các thao tác AGENT với `AI_AGENT_BILLING_APP_ID` được cấu hình phía máy chủ và xác thực độc lập từng nguồn dữ liệu thực tế |

Các migration bắt buộc phải được bổ sung theo hướng cộng thêm, có đánh phiên bản **sau 0005**, trong schema `cap_ai`; tuyệt đối không viết lại checksum của các migration 0001/0004/0005 đã được áp dụng. Một migration chat cơ sở phải hỗ trợ môi trường triển khai chỉ sử dụng FTS mà không giả định các bảng mô hình tùy chọn đã tồn tại. Migration này phải bổ sung quyền sở hữu conversation/message, các snapshot lịch sử bất biến và nguồn gốc dữ liệu, cùng các helper truy xuất/đọc đa vai trò được cấp quyền trong phạm vi hẹp. Một migration riêng phụ thuộc vào mô hình phải khai báo rõ ràng yêu cầu đối với 0004/0005, thay thế các guard/function xung đột, bổ sung metadata/ràng buộc phê duyệt đã được xem xét và các quyền được cấp trong phạm vi hẹp cho các thao tác PERSONAL/AGENT.

Các bản ghi chính sách chỉ sử dụng local hiện có vẫn phải giữ nguyên trạng thái chỉ sử dụng local: không âm thầm phân loại lại, tự động phê duyệt provider hoặc tạo sẵn các phê duyệt ở trạng thái enabled. Áp dụng migration thông qua runner hiện có có kiểm tra checksum và các điều kiện tiên quyết tùy chọn được khai báo rõ ràng. API/worker/Gateway/UI và các bài kiểm thử migration/runtime-role phải được đồng bộ với các đặc tả hợp đồng này trong những công việc triển khai tiếp theo.

Harness sử dụng các module cap-ai chạy trong cùng tiến trình, không có agent service riêng, MCP, thực thi công cụ, hành động tự động, streaming hoặc backend theo từng ứng dụng. Bảng phía trên ghi nhận những thay đổi cần triển khai tại thời điểm sửa đổi. Các migration 0006–0010 và [triển khai Compose tùy chọn](../tasks/administer/ai-models.md) hiện đã triển khai harness. Việc xác nhận điều kiện đủ của installation vẫn là một bước vận hành riêng biệt.

## Hệ quả và các nguồn thông tin chuẩn {#consequences-and-canonical-sources}

- [Phân quyền](../reference/rag/authorization.md) là nguồn thông tin duy nhất quy định các điều kiện truy cập/nguồn dữ liệu và hành vi thu hồi quyền.
- [Các đặc tả hợp đồng RAG](../reference/rag/api.md) chịu trách nhiệm về tuần tự hóa, quyền sở hữu metadata/version, ranh giới job/publication và Gateway.
- Migration bảo toàn dữ liệu được giữ lại và chặn khi ánh xạ định danh/nguồn dữ liệu chưa rõ ràng; việc vô hiệu hóa capability không bao giờ đồng nghĩa với xóa dữ liệu. Bằng chứng chi tiết về migration/run được lưu trữ cục bộ theo môi trường của người dùng.
- [Bảo mật và tiêu chí nghiệm thu](../reference/security/index.md) xác định các yêu cầu bảo mật dùng chung; [xác minh](../contribute/verification.md) xác định các tiêu chuẩn bằng chứng. Kế hoạch kiểm thử RAG chi tiết và tài liệu bàn giao được lưu trữ cục bộ theo môi trường của người dùng.

Thư viện cá nhân có thể triển khai tìm kiếm toàn văn cục bộ trước khi triển khai RAG hosted. Trạng thái Ready của ứng dụng và trạng thái Ready của Knowledge Source là độc lập. Việc thu hồi quyền sẽ bị từ chối theo chính sách chuẩn ngay cả khi các chỉ mục được tạo ra từ nguồn dữ liệu vẫn còn được lưu trữ. Quá trình triển khai phải giữ lại các phiên bản nguồn dữ liệu đủ điều kiện trước đó khi lập chỉ mục thất bại, nhưng một worker chạy muộn tuyệt đối không được kích hoạt lại một nguồn đã bị loại bỏ.

Không được phép tạo FK mới từ Core đến capability, truy cập bằng superuser/BYPASSRLS, backend theo từng ứng dụng hoặc cho phép mô hình truy cập trực tiếp vào tệp gốc/cơ sở dữ liệu/secrets. Bản ADR này tự nó không tạo ra schema, quyền truy cập hoặc cơ chế thực thi trong runtime.