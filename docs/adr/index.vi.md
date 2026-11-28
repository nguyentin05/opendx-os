---
title: Hồ sơ quyết định kiến trúc
description: Các quyết định đã được chấp thuận và đang được đề xuất, kèm theo trạng thái và ngày ban hành.
diataxis: explanation
audience: [platform-developer, security-reviewer]
status: active
owner: platform
last_reviewed: 2026-11-23
---


# Hồ sơ quyết định kiến trúc

Một ADR ghi lại lý do đưa ra một quyết định. Khi quyết định thay đổi, hãy tạo một ADR mới và nêu rõ ADR cũ bị thay thế, thay vì chỉnh sửa lại ADR cũ.

| ADR | Tiêu đề | Trạng thái | Ngày |
| --- | --- | --- | --- |
| [0001](0001-three-tier-composable-architecture.vi.md) | Kiến trúc kết hợp theo ba tầng | Đã chấp thuận; quy tắc một bảng đã được ADR 0008 thay thế một phần | 2026-11-05 |
| [0002](0002-semantic-schema-governance-and-cross-app-data-sync.vi.md) | Tính thuần khiết của schema Core và đồng bộ dữ liệu liên ứng dụng theo ngữ nghĩa | Đã chấp thuận; các ví dụ về workspace đã được ADR 0005 thay thế; chưa triển khai | 2026-11-05 |
| [0003](0003-modular-capability-schema-separation-for-iot-data.vi.md) | Tách biệt schema của nhân Core và schema dữ liệu của capability | Đã chấp thuận; các ví dụ về workspace đã được ADR 0005 thay thế | 2026-11-05 |
| [0004](0004-kubernetes-crd-operator.vi.md) | Operator Kubernetes CRD với định nghĩa ứng dụng ở phạm vi cluster | Đã chấp thuận; các điều khoản về workspace đã được ADR 0005 thay thế | 2026-11-11 |
| [0005](0005-department-and-application-data-model.vi.md) | Mô hình dữ liệu phòng ban và ứng dụng | Đã chấp thuận | 2026-11-13 |
| [0006](0006-where-application-business-logic-lives.vi.md) | Vị trí lưu trữ logic nghiệp vụ của ứng dụng | Đã chấp thuận | 2026-11-15 |
| [0007](0007-keycloak-authenticates-platform-authorizes.vi.md) | Keycloak xác thực, nền tảng phân quyền | Đã chấp thuận | 2026-11-13 |
| [0008](0008-an-application-declares-several-tables.vi.md) | Một ứng dụng khai báo nhiều bảng | Đã chấp thuận | 2026-11-14 |
| [0009](0009-native-rag-identity-and-source-boundaries.vi.md) | Định danh và ranh giới nguồn dữ liệu của RAG gốc | Đã chấp thuận; đã triển khai một phần; D10, quy tắc reservation/settlement và quy tắc applied-migration đã được ADR 0010 thay thế | 2026-11-13 |
| [0010](0010-model-operations-without-monetary-admission.vi.md) | Các thao tác mô hình không cần ghi nhận nghĩa vụ thanh toán | Đã chấp thuận | 2026-11-23 |

## Đọc các quyết định cũ

ADR 0001–0004 được soạn thảo khi nền tảng vẫn sử dụng cơ chế phân tách theo workspace.

Lập luận cốt lõi của các ADR này vẫn còn giá trị, nhưng tên bảng và ví dụ có thể sử dụng mô hình cũ. Mô hình hiện tại được xác định trong ADR 0005 và [đặc tả hợp đồng dữ liệu](../reference/data-contracts/index.vi.md).
