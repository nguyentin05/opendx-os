---
title: Phân quyền RAG
description: Cơ chế phân quyền truy cập nguồn dữ liệu và mô hình định danh dành cho RAG gốc.
diataxis: reference
audience: [security-reviewer, platform-developer]
status: active
owner: platform
last_reviewed: 2026-11-24
---


# Phân quyền RAG và độ tin cậy của nguồn dữ liệu

**Trạng thái:** Chính sách chuẩn cho [ADR 0009](../../adr/0009-native-rag-identity-and-source-boundaries.md). Runtime opt-in thực thi các ranh giới về nguồn dữ liệu và mô hình đã được triển khai; các điều kiện xác nhận môi trường triển khai và những giới hạn triển khai còn lại được mô tả trong ADR và [hướng dẫn về mô hình](../../guides/knowledge/models.vi.md).

## Quyền truy cập tài liệu

Mọi thao tác trên nội dung nguồn đều yêu cầu tác nhân đã được xác minh, người dùng ACTIVE hiện tại trong DB, các membership vai trò có thẩm quyền và ứng dụng/collection đang được kích hoạt cùng version hiện tại đã được cấp quyền. Các API APP hiện có xác thực vai trò được chọn dựa trên các quyền cấp hiện tại trong DB. Luồng chat `AGENT` mới lựa chọn source phía máy chủ bằng cách sử dụng tất cả membership vai trò hiện tại có thẩm quyền từ cơ sở dữ liệu; luồng này không thay đổi hành vi chọn vai trò của [ADR 0007](../../adr/0007-keycloak-authenticates-platform-authorizes.md) đối với các API Hasura/capability hiện có. Các tham số scope chỉ thu hẹp phạm vi quyền hạn; chúng không bao giờ cấp thêm quyền. Một bản ghi miền nghiệp vụ được liên kết sẽ bổ sung điều kiện READ có thẩm quyền tương ứng.

| Chế độ | Điều kiện READ bổ sung |
| --- | --- |
| PRIVATE | Người dùng đã xác thực phải trùng với chủ sở hữu tài liệu |
| ROLE | Một vai trò hiện được DB cấp quyền và áp dụng cho ứng dụng nguồn phải thuộc phạm vi vai trò được phép của ứng dụng đó |
| RESTRICTED | Điều kiện về phạm vi vai trò tương tự AND phải có quyền READ được cấp cho người dùng được chỉ định |

Đối với các API APP hiện có, vai trò đáp ứng điều kiện ở trên là vai trò đã được xác thực và lựa chọn. Đối với `AGENT`, máy chủ phân giải riêng một vai trò đáp ứng điều kiện cho từng ứng dụng nguồn dựa trên các membership hiện tại của tác nhân trong DB; vai trò thuộc một ứng dụng không thể đáp ứng điều kiện về phạm vi vai trò của ứng dụng khác. Các source PERSONAL vẫn phải đáp ứng điều kiện về chủ sở hữu, bất kể có vai trò nào.

Tất cả các hàng dữ liệu đều phải đồng thời đáp ứng những điều kiện trong SourceAccessPolicy bên dưới. Source/mode/state không xác định sẽ bị từ chối. Các collection cá nhân luôn ở chế độ PRIVATE; từ chối mọi nỗ lực mở rộng phạm vi hiển thị hoặc bổ sung quyền cấp, kể cả từ quản trị viên. Quyền MANAGE yêu cầu phải có thẩm quyền rõ ràng, không tự động cấp quyền READ đối với nội dung riêng tư và không thể mở rộng phạm vi vai trò được phép của ứng dụng. Các thao tác thay đổi vòng đời dữ liệu cá nhân yêu cầu phải là chủ sở hữu. Không tồn tại cơ chế bỏ qua kiểm tra toàn cục dành cho operator/HR/quản trị viên mô hình.

## SourceAccessPolicy

| Nguồn | Các điều kiện bắt buộc về độ tin cậy và quyền truy cập |
| --- | --- |
| UPLOAD | File Service ID bất biến phải tồn tại trong đúng phạm vi ứng dụng/chủ sở hữu; người gọi có quyền đọc tệp gốc; trạng thái quét hiện tại là CLEAN; byte dữ liệu phải khớp với checksum đã ghi nhận; chỉ scanner mới được phép xác nhận trạng thái CLEAN |
| PACKAGE | Publication của ứng dụng ở trạng thái Ready; source ID vẫn được khai báo trong tập source hiện tại đã được cấp quyền; nguồn gốc package/checksum bất biến đã được xác minh; source được phê duyệt để xử lý; version được giữ lại phải đáp ứng điều kiện theo phạm vi quyền hiện tại của source đó |

PACKAGE không có bản tải lên giả lập từ người dùng, chủ sở hữu hoặc hàng dữ liệu `core.files`. Trước khi parser thực thi, byte dữ liệu PDF/Markdown của package vẫn phải trải qua các bước kiểm tra malware/định dạng/kích thước/tài nguyên tương ứng. “Package đã được công bố” không đồng nghĩa với việc được phép thực thi mã nhúng hoặc bỏ qua các biện pháp an toàn của parser. Một version package đã được lập chỉ mục trước đó có thể tiếp tục hoạt động khi quá trình cập nhật thất bại, nhưng chỉ khi source ID của nó vẫn được khai báo và chính sách hiện tại cho phép; việc xóa source sẽ lập tức thu hồi tất cả version của source đó. Các thao tác đọc và kích hoạt xác minh generation/source membership có thẩm quyền trong registry đã được commit đồng bộ, ngay cả khi việc phân phối thông báo reconcile bị trì hoãn; nếu không thể xác minh publication hiện tại, các package source liên quan sẽ bị từ chối.

Áp dụng các điều kiện này cho metadata, tìm kiếm, OCR, xem trước, tải tệp gốc, trích dẫn, hình ảnh/bảng dữ liệu dẫn xuất và các lời gọi tool trong tương lai. Các route truy cập tệp gốc của File Service phải thực thi quyền truy cập cá nhân chỉ dành cho chủ sở hữu; riêng document ACL không thể bảo vệ tệp gốc nếu tệp đó được cho phép đọc rộng rãi.

## Membership, revision và thu hồi quyền hiện tại

Đối với quyền truy cập source RAG, tại mỗi request và ngay trước khi xử lý dữ liệu bên ngoài/trả về phản hồi, hệ thống phải truy vấn người dùng/membership hiện tại có thẩm quyền trong DB cùng revision hiện tại của document/source/policy. Keycloak xác minh định danh trong token (chữ ký, issuer, audience, tính hợp lệ và subject); `core.users` ở trạng thái ACTIVE hiện tại và `core.user_roles` xác định membership nghiệp vụ. Các claim business-role trong JWT không thể cấp hoặc khôi phục hiệu lực cho một vai trò. Một vai trò mới được DB cấp quyền không yêu cầu phải làm mới các claim vai trò trong JWT. Đối với các API RAG hiện có sử dụng vai trò được chọn, role/header chỉ là bộ chọn trong request và phải được xác thực dựa trên membership hiện tại trong DB cùng phạm vi app/capability. Ngược lại, AGENT phân giải các vai trò đáp ứng điều kiện cho từng source từ tất cả quyền được cấp hiện tại trong DB. Khi DB/policy gặp lỗi, phải từ chối truy cập theo nguyên tắc fail-closed; không lưu cache quyết định cho phép truy cập RAG giữa các request. Những lần kiểm tra RAG mới này không thay thế ngữ nghĩa cache/subscription hiện có của Hasura theo ADR 0007. Độ mới của JWKS không liên quan đến việc thu hồi business-role.

Một lệnh thu hồi đã được commit trước lần kiểm tra phân quyền cuối cùng sẽ khiến phản hồi source mới/việc gửi source ra ngoài bị từ chối; việc thu hồi xảy ra sau đó không thể thu hồi lại những byte đã được gửi đi. Các câu trả lời MVP không sử dụng streaming. Các quyền cấp/policy của document được cập nhật bằng cách kiểm tra revision hoặc khóa hàng dữ liệu, đồng thời ghi nối tiếp audit và tăng policy revision trong cùng một transaction. Việc vô hiệu hóa cache diễn ra sau commit; các bước kiểm tra chuẩn vẫn chặn truy cập ngay cả khi thao tác vô hiệu hóa cache/xóa chỉ mục thất bại. Transaction thay đổi vai trò có thẩm quyền được commit là transaction DB đã được cấp quyền và kiểm toán, không phải thao tác cập nhật vai trò trong Keycloak. Không yêu cầu đồng bộ vai trò Keycloak để thu hồi business-role. Việc thu hồi định danh/session tại Keycloak là một vấn đề riêng: không được mô tả sai rằng token hết hạn hợp lệ và việc vô hiệu hóa người dùng trong DB sẽ được truyền tức thời thành thao tác đăng xuất khỏi Keycloak. Hasura, các route truy cập tệp gốc và ngữ cảnh registry/UI phải sử dụng cùng một nguồn thẩm quyền DB; chỉ riêng middleware của capability không thể bảo vệ GraphQL.

## Lựa chọn source AGENT và bản ghi hội thoại lịch sử

`AGENT` là một scope truy xuất nhiều source phía máy chủ, không phải vai trò hoặc định danh ứng dụng. Máy chủ xác định các APP source đủ điều kiện và các source PERSONAL chỉ dành cho chủ sở hữu của tác nhân dựa trên thẩm quyền hiện tại trong DB. API hội thoại của chủ sở hữu tiếp nhận câu hỏi và xác định tập source phía máy chủ. Danh sách vai trò do client gửi, claim business-role trong JWT và ID ứng dụng do LLM đề xuất không bao giờ được dùng làm căn cứ cấp quyền. Mọi candidate, kết quả tìm kiếm từ vựng/vector, source được trích dẫn và mục ngữ cảnh không được trích dẫn đều phải đáp ứng chính sách source-app hiện tại của chính nó. Không truy vấn tất cả ứng dụng nào được phép bỏ qua các điều kiện này trước khi xếp hạng hoặc làm rò rỉ tiêu đề/số lượng dữ liệu bị từ chối thông qua kết quả.

Cả truy xuất APP và PERSONAL đều hỗ trợ cơ chế kết hợp FTS + Embedding có giới hạn khi các profile và phê duyệt tương ứng đang hoạt động. Khi model semantic bị thiếu, không khả dụng hoặc chưa được xác nhận đủ điều kiện, hệ thống vẫn duy trì FTS đã được cấp quyền. Tập source bao gồm tất cả vai trò hoặc kết quả khớp embedding đều không cấp quyền xử lý dữ liệu.

Snapshot hội thoại/tin nhắn chỉ thuộc về chủ sở hữu hội thoại đã xác thực; quyền quản lý Platform Admin/model không cấp quyền READ bản ghi hội thoại. Việc thu hồi quyền đối với tài liệu nguồn hoặc vai trò theo cách thông thường không xóa hoặc ẩn các tin nhắn lịch sử và snapshot câu trả lời của chủ sở hữu. Các bản gốc được liên kết, bản xem trước trích dẫn, nội dung tải xuống và đoạn trích được truy xuất mới luôn yêu cầu quyền truy cập source hiện tại. Snapshot được giữ lại không cấp quyền truy cập source: trước bất kỳ lượt chat mới, thao tác tạo lại câu trả lời, tóm tắt hoặc lời gọi model nào khác, phải xác thực lại quyền đối với toàn bộ nội dung lịch sử có nguồn gốc từ source và chính sách xử lý tương ứng. Loại bỏ bằng chứng đã bị thu hồi quyền và các bản tóm tắt dẫn xuất khỏi ngữ cảnh mới, ngay cả khi tin nhắn đã lưu trữ vẫn có thể đọc được. Không bao giờ gửi toàn bộ bản ghi hội thoại làm nguồn bằng chứng chưa qua kiểm tra. Việc lưu giữ/xóa snapshot là vấn đề riêng biệt với việc thu hồi quyền truy cập source thông thường.

## Thẩm quyền của dịch vụ và cơ sở dữ liệu

Định danh Operator chỉ có thể đăng ký các snapshot package bất biến cho những revision ứng dụng do Operator quản lý; định danh này không thể đọc tài liệu PRIVATE. Định danh Worker bị giới hạn theo job/version được phân công và source đủ điều kiện, kiểm tra lại trạng thái CLEAN/tính toàn vẹn và không thể cấp quyền truy cập hoặc tùy ý đánh dấu sạch các tệp. API người dùng không thể gửi định danh dịch vụ. Thông tin xác thực phải được lưu giữ ở phía máy chủ.

P2 phải tạo thẩm quyền API/worker riêng biệt theo nguyên tắc đặc quyền tối thiểu, với các quyền cấp cap_ai được liệt kê cụ thể và quyền truy cập source được kiểm soát. Không cấp quyền hàng loạt trên các schema capability khác, toàn bộ bảng Core, các bucket lưu trữ object gốc hoặc những bảng trong tương lai; không sử dụng superuser/BYPASSRLS. Việc công bố package của Operator phải sử dụng API nội bộ có phạm vi hẹp hoặc ranh giới ghi dữ liệu đã được rà soát, không sử dụng SELECT nội dung document. Việc từ chối truy cập phải được kiểm thử bằng các vai trò kết nối thực tế.

## Chính sách xử lý mô hình

READ là điều kiện cần nhưng chưa đủ cho bất kỳ hoạt động xử lý dữ liệu bên ngoài nào. EMBED và GENERATE đối với PERSONAL trên nền tảng lưu trữ chỉ được phép khi có phê duyệt rõ ràng đã được kiểm toán từ Platform Admin. Một model slot đang được kích hoạt, adapter đã được xác nhận đủ điều kiện, thông tin xác thực do sản phẩm tài trợ hoặc ngân sách chi tiêu không bao giờ đồng nghĩa với việc PERSONAL đã được phê duyệt. Không có cơ chế opt-in xử lý trên nền tảng lưu trữ dành riêng cho từng người dùng. PERSONAL vẫn là lớp truy cập chỉ dành cho chủ sở hữu ngay cả khi hoạt động xử lý đã được phê duyệt.

Phê duyệt phải ràng buộc mục đích xử lý (`EMBED` hoặc `GENERATE`), định danh provider, profile revision bất biến chính xác, các classification của source và truy vấn được phép, việc rà soát thời hạn lưu trữ và sử dụng dữ liệu để huấn luyện, người phê duyệt/thời điểm phê duyệt và bản ghi audit. Phê duyệt, policy và profile phải đang được kích hoạt tại thời điểm hiện tại. Máy chủ xác thực độc lập classification của source và classification của truy vấn; các khai báo từ client không thể phân loại một truy vấn cá nhân thành truy vấn không chứa dữ liệu cá nhân. Ngữ cảnh kết hợp APP/PERSONAL vẫn phải tuân thủ các yêu cầu xử lý của PERSONAL. Một lời gọi embedding chỉ dành cho truy vấn cũng cần có phê duyệt truy vấn tương ứng, ngay cả khi chưa truy xuất bất kỳ source nào. Mỗi source phải độc lập đáp ứng chính sách xử lý hiện tại và provider/profile/purpose được chọn; một source đã được phê duyệt không đồng nghĩa với việc các source còn lại trong request cũng được phê duyệt. Classification không xác định, thiếu thẩm quyền hoặc phê duyệt bị vô hiệu hóa/không khớp đều khiến việc gửi dữ liệu ra ngoài bị từ chối. Quyền READ đối với source và quyền xử lý dữ liệu phải được kiểm tra ngay trước mỗi lần gửi và kiểm tra lại đối với từng mục bằng chứng được cung cấp ngay trước khi trả về phản hồi không streaming.

Xem mọi câu hỏi trong chat toàn cục là có khả năng chứa dữ liệu PERSONAL trong quá trình xử lý trên nền tảng lưu trữ, ngay cả khi đang tìm kiếm trong các scope APP hoặc tạo câu trả lời chỉ dựa trên bằng chứng APP. Đối với EMBED chỉ dành cho truy vấn, yêu cầu phải có bản rà soát truy vấn PERSONAL hiện tại và chính xác cho ứng dụng đang được tìm kiếm, bên cạnh các chính sách scope và model thông thường. Đối với GENERATE có căn cứ từ AGENT, yêu cầu phải có một bản rà soát truy vấn PERSONAL hiện tại riêng biệt cho ứng dụng xử lý được cấu hình. Các điều kiện READ đối với source và điều kiện xử lý được áp dụng độc lập theo ứng dụng và vai trò thực tế hiện tại của từng source.

Chỉ Platform Admin được quản lý các model slot và phê duyệt xử lý trên phạm vi toàn bộ bản cài đặt; ứng dụng và request chat không thể lựa chọn model, provider, endpoint hoặc thông tin xác thực. Gateway xác minh chính xác slot đang hoạt động và revision trước khi gửi truy vấn hoặc câu trả lời toàn cục. Việc thay đổi slot yêu cầu phải có phê duyệt tương ứng với profile revision mới và giữ nguyên các vector hiện có gắn với profile ban đầu. Khi không có phê duyệt/model đủ điều kiện, hãy sử dụng PostgreSQL FTS đã được cấp quyền và kết quả chỉ tìm kiếm (search-only) được tài liệu hóa, thay vì sử dụng provider chưa được phê duyệt. RERANK và OCR/VLM trên nền tảng lưu trữ, cũng như việc cung cấp dịch vụ model cục bộ, nằm ngoài phạm vi của phần triển khai này. Tài liệu và phản hồi từ model vẫn là dữ liệu không đáng tin cậy, không thể cấp quyền sử dụng tools, thẩm quyền hoặc URL của provider.

## Ranh giới triển khai đáng tin cậy

Quản trị model là một thao tác triển khai, không phải một request path. `dxos-model`
chạy ngoài băng (out of band) trong môi trường quản trị được bảo vệ; công cụ này không bổ sung Admin API,
không có route thay đổi dữ liệu công khai và không có dịch vụ thường trú. Đây là một
client triển khai đáng tin cậy, không phải ranh giới bảo mật truy cập từ xa: một tác nhân
nắm giữ thông tin xác thực DB quản trị vốn đã có đặc quyền hạ tầng, vì vậy
máy chủ, tệp token và các tệp môi trường phải được bảo vệ như các bí mật triển khai.
Các tệp môi trường không được mã hóa.

Định danh được xác minh hai lần vì hai mục đích khác nhau:

| Lớp | Nội dung được xác lập |
| --- | --- |
| `dxos-model` | Chữ ký, issuer, audience và thời hạn hết hạn của access token thông qua bộ xác minh hiện có và `OIDC_ISSUER_URL`/`OIDC_JWKS_URL`/`OIDC_AUDIENCE`. Subject đã được xác minh là tác nhân duy nhất; không có cờ `--actor` và cũng không có cờ truyền giá trị token |
| Hàm cơ sở dữ liệu | Session triển khai chính xác và thẩm quyền nghiệp vụ hiện tại: người dùng Core ACTIVE đang nắm giữ `role_operator`, được kiểm tra bên trong transaction thay đổi dữ liệu và được tuần tự hóa cùng các hàng dữ liệu thẩm quyền |

Các claim vai trò trong JWT không cấp bất kỳ quyền nào ở đây. Một operator đã bị thu hồi quyền hoặc vô hiệu hóa sẽ bị từ chối ngay cả khi có token hợp lệ; token không bao giờ được lưu trữ hoặc ghi log. Mỗi lệnh chỉ mở đúng một phiên đăng nhập:

| Phiên đăng nhập | Các lệnh | Ranh giới quyền hạn |
| --- | --- | --- |
| `dxos_ai_model_catalog` | `import` | Chỉ dành cho Importer; không thể kích hoạt, thay đổi slot hoặc đọc dữ liệu tri thức được bảo vệ |
| `dxos_ai_model_admin` | `list`, `inspect`, `slots`, `activate`, `deactivate` | Chỉ các hàm quản trị; `session_user` và thiết lập role phải chính xác là phiên đăng nhập này, đồng thời không được cấp quyền ghi vào bảng |
| `dxos_authz` | `policy approve`, `policy revoke` | Session duy nhất mà các hàm phê duyệt PERSONAL hiện có được thực thi; các phiên đăng nhập runtime, Gateway, worker và catalog không thể gọi những hàm này |

Các phiên đăng nhập runtime (API, worker, dispatcher, Gateway) giữ nguyên các quyền hiện có và không thể quản lý model. Adapter hoàn toàn không nắm giữ thông tin xác thực cơ sở dữ liệu.

Việc rà soát độc lập bởi con người và bằng chứng kiểm tra probe là hai yếu tố riêng biệt, không yếu tố nào có thể thay thế yếu tố còn lại. Một lần chạy `verify` là một request tổng hợp có giới hạn, chứng minh rằng route chính xác đã được rà soát có thể phản hồi theo giao thức hiện có với dimension hoặc citation hợp lệ; việc này không xác nhận đủ điều kiện cho bất kỳ provider nào và không phê duyệt bất cứ điều gì. Bản rà soát kích hoạt phải đính kèm báo cáo đó dưới dạng `qualification` **và** một `attestation_ref` riêng biệt, tham chiếu đến bản rà soát độc lập đã được con người ghi nhận. Cơ sở dữ liệu kiểm tra để đảm bảo cả hai cùng xác định một profile, revision, purpose và declaration digest với candidate đã lưu trước khi ghi dữ liệu. Một probe đạt yêu cầu nhưng không có xác nhận của con người sẽ bị từ chối; một bản xác nhận không có bằng chứng probe tương ứng cũng sẽ bị từ chối.

Việc kích hoạt slot và phê duyệt xử lý cũng là hai thao tác riêng biệt. Kích hoạt cho phép sử dụng profile đã được rà soát và ràng buộc revision chính xác với `EMBEDDING` hoặc `LLM`; thao tác này không bao giờ phê duyệt việc gửi dữ liệu PERSONAL ra ngoài trên nền tảng lưu trữ và không gọi `cap_ai.approve_agent_processing`. Ngược lại, một phê duyệt không ràng buộc hoặc nâng cấp slot. Một revision slot mới vẫn cần có phê duyệt hiện hành riêng cho revision đó; các vector hiện có vẫn gắn với profile revision và dimension đã tạo ra chúng.

## Quy kết thao tác model và trạng thái lưu trữ bền vững

Thanh toán không thuộc phạm vi của đặc tả hợp đồng này. [ADR 0010](../../adr/0010-model-operations-without-monetary-admission.md)
thay thế ADR 0009 D10 và các yêu cầu về reservation/settlement: không có
tài khoản ngân sách, reservation hoặc sổ cái usage; một thao tác được tiếp nhận thông qua
bản ghi `cap_ai.model_operations` được lưu trữ bền vững thay vì thông qua tài khoản tiền tệ.

Mỗi thao tác model duy trì một bản ghi bền vững cho mỗi operation key. Chỉ
model gateway, thông qua các interface có phạm vi hẹp `claim_model_operation`, `begin_model_operation` và
`finish_model_operation` do `dxos_ai_owner` sở hữu, mới được phép tạo hoặc
chuyển trạng thái bản ghi đó. Bản ghi ràng buộc tác nhân yêu cầu, ứng dụng
consumer được quy kết, profile ID/revision bất biến, mục đích và fingerprint của
snapshot thẩm quyền cùng payload. Quyền truy cập trực tiếp vào bảng và dispatch token
bị thu hồi khỏi các vai trò API, worker và catalog. Các operation key vẫn là những key
mà nền tảng đã xác định: định danh lượt Agent, định danh job/chunk embedding
và các key answer/query-embedding theo từng request. Một thao tác có khả năng đã
được gửi đi sẽ không bao giờ được gửi lại.

Các lệnh APP thông thường quy kết thao tác cho ứng dụng thực tế của chúng; các lệnh chỉ sử dụng PERSONAL
quy kết cho ứng dụng thư viện cá nhân thực sự đã đăng ký, không phụ thuộc vào ngữ cảnh UI.
Quá trình nhập dữ liệu chạy nền giữ nguyên định danh Core thực sự của worker cho tác nhân. Một thao tác
GENERATE `AGENT` liên ứng dụng quy kết cho ứng dụng thực sự đã đăng ký, hiện ở trạng thái
`Ready` và được cấu hình thông qua `AI_AGENT_PROCESSING_APP_ID`. Thiếu cấu hình
hoặc cấu hình không hợp lệ sẽ khiến thao tác model bị từ chối. Không tự tạo ra một
ứng dụng chưa đăng ký hoặc lựa chọn ứng dụng đó từ request JSON. Tên
`AI_AGENT_BILLING_APP_ID` đã ngừng sử dụng không được chấp nhận.

Consumer được quy kết chỉ xác định phạm vi rà soát truy vấn và audit: chính sách model phải
độc lập cấp quyền cho từng ứng dụng source thực tế và từng source/query PERSONAL.
Việc quy kết thao tác cho ứng dụng đó không bao giờ cấp quyền truy cập hoặc thay thế
classification của source/query bằng classification của ứng dụng, đồng thời cũng không cấp ngân sách.
Bộ đếm token chỉ mang tính quan sát và chỉ được ghi nhận đối với một thao tác thành công.
Mã không chắc chắn công khai là `MODEL_CALL_UNCERTAIN`, khác với
`MODEL_UNAVAILABLE`; các xung đột binding vẫn được giữ ở phạm vi nội bộ.
