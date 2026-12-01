---
title: Mô hình dữ liệu phòng ban và ứng dụng
description: Mỗi bản cài đặt chỉ phục vụ một tổ chức, với cơ chế cô lập theo ứng dụng và phòng ban.
diataxis: explanation
status: active
last_reviewed: 2026-11-13
source_reviewed: 2026-11-13
---


# ADR 0005: Mô hình dữ liệu phòng ban và ứng dụng

- **Trạng thái:** Đã chấp thuận
- **Ngày:** 2026-11-13
- **Nguồn quyết định:** [Issue #9](https://github.com/nguyentin05/opendx-os/issues/9), mô hình đã được chủ sở hữu cung cấp và thống nhất, cùng với sự chấp thuận tiếp theo để giải quyết issue đó.
- **Thay thế một phần:** Cách bố trí thực thể dùng chung/workspace trong ADR 0001, cách bố trí định danh nhân viên/phòng ban trong ADR 0002 và cách bố trí workspace/work item Core trong ADR 0003. Các ranh giới kiến trúc ba tầng, quyền sở hữu thuộc tính miền nghiệp vụ, capability tùy chọn và các nguyên tắc kiểm soát đồng thời vẫn tiếp tục được áp dụng.

## Bối cảnh {#context}

Mỗi bản cài đặt OpenDX-OS chỉ phục vụ một tổ chức. Một ứng dụng xác định ngữ cảnh nghiệp vụ, trong khi một phòng ban xác định một đơn vị tổ chức; đây là hai khía cạnh độc lập. Đặc tả hợp đồng trước đây dựa trên workspace đã gộp chung cơ chế phân tách tổ chức, việc công bố ứng dụng và phạm vi phòng ban, trong khi SQL mới hơn đã sử dụng người dùng ở phạm vi toàn tổ chức và các bản ghi có gắn nhãn ứng dụng. Việc SQL sai lệch so với kiến trúc, tự nó, không phải là một quyết định kiến trúc; ADR này ghi nhận mô hình mục tiêu đã được thống nhất và các nghĩa vụ tương thích đi kèm.

## Quyết định {#decision}

### Nhân hệ thống Tier 1 và hướng phụ thuộc {#tier-1-kernel-and-dependency-direction}

`core` chứa định danh phổ quát (`users`), các định nghĩa vai trò và thông tin thành viên (`roles`, `user_roles`), registry ứng dụng/capability (`apps`, `capabilities`, `app_capabilities`), tệp, nhật ký kiểm toán chỉ cho phép ghi nối tiếp và outbox lưu trữ bền vững. Vai trò có thể do một ứng dụng hoặc một capability sở hữu; các vai trò nền tảng có thể do nền tảng sở hữu. Core không bao giờ phụ thuộc vào bảng của capability Tier 2 hoặc bảng miền nghiệp vụ, workflow nghiệp vụ hay dịch vụ thuộc Tier 3.

Tham chiếu `core.files.app_id -> core.apps.app_id` là tham chiếu đến một định danh trong registry của nhân hệ thống, không phải là sự phụ thuộc vào schema miền nghiệp vụ của ứng dụng. Các định danh trong registry ứng dụng/capability là dữ liệu nền tảng tổng quát; chúng không cho phép tạo các nhánh xử lý runtime được hardcode riêng cho từng ứng dụng. Các bảng capability/miền nghiệp vụ có thể tham chiếu ngược đến định danh Core đã được phê duyệt.

Keycloak xác thực danh tính. Trạng thái hiện tại của `core.users` và thông tin thành viên trong `core.user_roles` là nguồn có thẩm quyền quyết định quyền truy cập nghiệp vụ; các claim về vai trò nghiệp vụ trong JWT không thể ghi đè quyết định từ chối truy cập hiện tại trong DB. Việc quản trị vai trò sử dụng một ranh giới DB được phân quyền và kiểm toán. Các luồng API, File Service và Hasura phải thống nhất sử dụng nguồn thẩm quyền này trước khi được tuyên bố là đã hoàn tất chuyển đổi runtime. Quyết định này không lựa chọn phương thức tích hợp Hasura cụ thể và cũng không khẳng định middleware JWT hiện có đã triển khai cơ chế đó.

### Định danh ứng dụng và phòng ban độc lập {#independent-application-and-department-identity}

`app_id` xác định ứng dụng đã tạo ra một bản ghi. `org_unit_id` xác định một phòng ban do `cap_hr` quản lý; đây không phải là định danh thay thế cho tenant và cũng không được suy ra từ định danh ứng dụng. Một ứng dụng có thể phục vụ nhiều phòng ban; một phòng ban có thể sử dụng nhiều ứng dụng.

Dữ liệu Tier 2 có hai dạng:

- Dữ liệu chủ dùng chung ở phạm vi toàn tổ chức không có `app_id`, ví dụ `cap_hr.org_units` và thông tin nhân sự/thành viên phòng ban.
- Dữ liệu được tạo ra trong quá trình ứng dụng sử dụng một capability có mang `app_id`, ví dụ work item hoặc dữ liệu đo từ xa có nguồn gốc từ ứng dụng. Dữ liệu capability có nguồn gốc từ hệ thống cần có chính sách truy xuất nguồn gốc riêng, được xác định rõ ràng; ADR này không cho phép tạo `app_id` giả.

Các bản ghi miền nghiệp vụ của ứng dụng vẫn nằm trong `domain.*`, với vòng đời nghiệp vụ/phiên bản độc lập và quyền truy cập được kiểm soát bởi manifest. Các bản ghi capability/miền nghiệp vụ có gắn nhãn phòng ban chỉ tham chiếu đến `cap_hr` khi capability đó được khai báo và khả dụng. Core không bổ sung khóa ngoại `org_unit_id` trỏ đến `cap_hr` chỉ nhằm hỗ trợ quyền truy cập theo phạm vi phòng ban.

### Loại bỏ workspace; đưa dữ liệu tùy chọn vào capability {#remove-workspaces-place-optional-data-in-capabilities}

Mô hình cài đặt mục tiêu không có workspace hoặc `workspace_id`. Việc loại bỏ cơ chế cô lập/presets/claims dựa trên workspace phải được thực hiện thông qua một đợt migration có phối hợp, không phải bằng cách bỏ qua các trường cũ trong một thành phần sử dụng dữ liệu. Định danh người dùng là `core.users`; thông tin nhân sự, phòng ban và chức vụ thuộc về `cap_hr`. Work item thuộc về `cap_work`, không thuộc Core. Tài sản vật lý/dữ liệu đo từ xa vẫn là dữ liệu capability tùy chọn. Các thuộc tính của ứng dụng tiếp tục thuộc về những cấu trúc miền nghiệp vụ do ứng dụng sở hữu như đã mô tả trong ADR 0002.

### Phạm vi vai trò {#role-scope}

Mỗi vai trò của ứng dụng khai báo phạm vi bản ghi của chính người dùng, phạm vi phòng ban của chính người dùng hoặc phạm vi toàn tổ chức. Chỉ có tư cách thành viên không đồng nghĩa với việc được cấp quyền truy cập tất cả các hàng/cột, cũng không cấp quyền truy cập vào các vai trò ứng dụng không liên quan hoặc ACL của tài nguyên riêng tư. Phạm vi bản ghi của chính người dùng sử dụng thông tin chủ sở hữu được ghi nhận từ nguồn có thẩm quyền, không sử dụng user ID do bên gọi cung cấp. Phạm vi phòng ban của chính người dùng xác định tư cách thành viên nhân sự hiện tại của người dùng đã xác thực từ `cap_hr`; nếu capability phòng ban không khả dụng hoặc bị vô hiệu hóa, hoặc không thể xác định tư cách thành viên, hệ thống sẽ từ chối quyền truy cập phụ thuộc vào phòng ban. Phạm vi toàn tổ chức chỉ áp dụng trong phạm vi ứng dụng/tài nguyên mà vai trò được cấp quyền, không mở rộng sang mọi ứng dụng hoặc tài liệu PRIVATE.

Các giá trị mặc định và quyền được cấp khi thực hiện thao tác thay đổi dữ liệu phải xác thực mối liên kết giữa ứng dụng/phòng ban/chủ sở hữu ở phía máy chủ; dữ liệu đầu vào `org_unit_id` hoặc `app_id` tùy ý không thể mở rộng quyền hạn. Cách tuần tự hóa manifest, các điều kiện SQL và cách xử lý khi chuyển phòng ban cụ thể cần có các đặc tả hợp đồng được phối hợp trước khi triển khai; ADR này không tự ý tạo những trường đó trong parser hiện tại.

## Các phương án đã xem xét {#alternatives-considered}

### Workspace tương đương phòng ban — bị bác bỏ {#workspace-equals-department-rejected}

Phương án này sẽ giữ được tên các trường cũ, nhưng phòng ban là cơ cấu tổ chức dùng chung, không phải tenant. Cách làm này gắn sai việc công bố ứng dụng và định danh với phòng ban, khiến các ứng dụng phục vụ nhiều phòng ban trở nên khó triển khai và làm trùng lặp dữ liệu ở phạm vi toàn tổ chức. Việc thay đổi phòng ban không được làm thay đổi một tổ chức hoặc định nghĩa lại định danh ứng dụng.

### Workspace tương đương ứng dụng — bị bác bỏ {#workspace-equals-application-rejected}

Phương án này sẽ mô phỏng ngữ cảnh ứng dụng bằng các khóa registry hiện có, nhưng lại gộp định danh ứng dụng với phạm vi tổ chức và không cho phép phòng ban duy trì tư cách là một khía cạnh độc lập. Dữ liệu nhân sự dùng chung và dữ liệu chủ của capability sẽ bị gán quyền sở hữu riêng cho từng ứng dụng một cách không cần thiết.

### Một tổ chức với các khía cạnh ứng dụng/phòng ban độc lập — được lựa chọn {#one-organization-with-independent-appdepartment-dimensions-selected}

Phương án này phù hợp với ranh giới của bản cài đặt và hỗ trợ nhiều ứng dụng trong một phòng ban cũng như nhiều phòng ban trong một ứng dụng, đồng thời vẫn duy trì nguyên tắc quyền sở hữu của capability. Phương án yêu cầu cập nhật tất cả các thành phần sử dụng mô hình workspace trước đây và không thể hoàn thành chỉ bằng cách đổi tên một cột.

## Hệ quả và phạm vi công việc tiếp theo {#consequences-and-follow-up-scope}

Kiến trúc đã được chấp thuận; mức độ tuân thủ của migration/runtime mới chỉ hoàn thiện một phần. Tại mốc mã nguồn được ghi nhận là `70271c335e58714301d502f0547d9eb76c8b05e8`, SQL đã khởi tạo `core.files`, `cap_hr` và `cap_work`, nhưng File Service/OCR/auth, manifest, logic registry của Operator và tài liệu vẫn còn các giả định từ mô hình workspace trước đây.

Công việc tiếp theo về đặc tả hợp đồng/runtime phải rà soát và cập nhật:

- Các đặc tả hợp đồng dữ liệu/bảo mật và những yêu cầu cô lập S01; phạm vi theo hàng/relationship/cột của ứng dụng/phòng ban thay thế các bước kiểm tra phân tách tenant theo workspace mà không làm suy yếu quyền truy cập.
- Cơ chế tuần tự hóa manifest và registry, planner/DDL/quyền Hasura của Operator, việc công bố/gỡ bỏ ứng dụng, các ứng dụng mẫu và fixture.
- Xác minh danh tính/các preset phiên làm việc, nguồn thẩm quyền vai trò dựa trên DB, File Service/scanner/OCR và các thay đổi về ngữ cảnh/cache của UI.
- Cấp phát capability tùy chọn, các quyền DB theo nguyên tắc đặc quyền tối thiểu và xử lý quan hệ phụ thuộc giữa ứng dụng/capability.
- Định danh kiểm toán/sự kiện/biên nhận, migration các bản ghi được giữ lại, hash nguồn/trạng thái quét và rollback sau khi dữ liệu được ghi theo định dạng mới.

Phải bảo toàn dữ liệu cũ và chặn việc chuyển đổi cho đến khi có các ánh xạ workspace-to-installation/app/department rõ ràng. Tuyệt đối không tự động gộp nhiều tổ chức vào một bản cài đặt. Nội dung đặc tả hợp đồng đã được chấp thuận và mã nguồn đang hoạt động phải được gắn nhãn là legacy/partial cho đến khi các bản cập nhật có phối hợp vượt qua những bước kiểm tra tích hợp thực tế. Issue chỉ liên quan đến tài liệu này không hoàn tất các công việc tiếp theo đó, không cài đặt schema mới và cũng không xác lập cơ chế phân quyền runtime.

ADR 0006 đưa ra quyết định độc lập về logic nghiệp vụ phức tạp của ứng dụng. ADR 0007 độc lập định nghĩa các chính sách về tài nguyên/nguồn RAG và xử lý mô hình; cả hai đều không được xem là đã triển khai hoặc được chấp thuận chỉ bởi ADR này.

