---
title: Quản trị schema theo ngữ nghĩa
description: Đảm bảo tính thuần khiết của schema Core và đồng bộ dữ liệu liên ứng dụng theo ngữ nghĩa.
diataxis: explanation
status: active
last_reviewed: 2026-11-20
source_reviewed: 2026-11-20
---

# ADR 0002: Tính thuần khiết của schema Core và đồng bộ dữ liệu liên ứng dụng theo ngữ nghĩa

- **Trạng thái:** Đã chấp thuận; chưa triển khai. Manifest hiện chưa có trường `semanticType`; xem [các khái niệm ngữ nghĩa](../concepts/data/semantic-concepts.md).
- **Ngày:** 2026-11-05

> **Đã được thay thế một phần:** [ADR 0005](0005-department-and-application-data-model.md) thay thế cơ chế cô lập theo workspace và cách bố trí các thực thể dùng chung bằng mô hình một tổ chức. Các nguyên tắc kiến trúc không bị ảnh hưởng vẫn tiếp tục có hiệu lực; những ví dụ bên dưới chỉ mang tính lịch sử nếu có nội dung mâu thuẫn với ADR 0005.

## Bối cảnh {#context}

Trong kiến trúc open-core kết hợp dành cho doanh nghiệp, các thực thể dữ liệu gốc (chẳng hạn như `core.employees`) có nguy cơ bị suy thoái về mặt kiến trúc khi các thuộc tính đặc thù của miền nghiệp vụ bị đưa vào Tier 1 quá sớm:

1. **Phình to số lượng cột và mô hình phản mẫu bảng rộng, thưa dữ liệu (Column Bloat & Wide Sparse Table Anti-Pattern):** Việc thêm trực tiếp các trường đặc thù của miền nghiệp vụ (ví dụ: `skill_level` cho bảo trì hoặc `work_shift` cho chấm công) vào `core.employees` khiến schema Core nhanh chóng phình to với nhiều cột thưa dữ liệu khi các ứng dụng mới (đào tạo, y tế, tuyển dụng) được bổ sung.
2. **Xung đột ngữ nghĩa do đối chiếu tên chuỗi (Semantic Collision via String-Matching):** Việc cố gắng suy luận các trường dùng chung chỉ bằng cách đối chiếu tên cột (`col_name == 'skill_level'`) có thể gây ra những sai lệch nghiêm trọng về ngữ nghĩa (ví dụ: chứng chỉ kỹ thuật về máy móc của kỹ thuật viên bị nhầm lẫn với thứ hạng thể thao giải trí của nhân viên).

## Quyết định {#decision}

Chúng tôi thiết lập nguyên tắc nghiêm ngặt về tính thuần khiết của schema Core, đồng thời áp dụng mô hình quản trị schema theo ngữ nghĩa với 3 kịch bản:

### 1. Đảm bảo tính thuần khiết nghiêm ngặt của dữ liệu gốc Core (Tier 1) {#1-strict-core-master-purity-tier-1}

`core.employees` chỉ lưu trữ dữ liệu gốc định danh tổ chức mang tính phổ quát:

```sql
CREATE TABLE core.employees (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES core.workspaces(id),
    full_name TEXT NOT NULL CHECK (length(trim(full_name)) > 0),
    email TEXT NOT NULL CHECK (length(trim(email)) > 0),
    department TEXT NOT NULL CHECK (length(trim(department)) > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (workspace_id, id),
    UNIQUE (workspace_id, email)
);
```

Không cho phép đưa các thuộc tính đặc thù của miền nghiệp vụ vào các thực thể dữ liệu gốc thuộc Tier 1.

### 2. Cô lập theo ngữ cảnh thông qua việc duyệt các mối quan hệ {#2-contextual-isolation-via-relationship-traversal}

Các ứng dụng truy cập những thực thể Core dùng chung với cơ chế cô lập mối quan hệ theo ngữ cảnh:

- `role_maintenance` đọc `core.employees` và chỉ duyệt theo mối quan hệ `employee -> domain.maintenance_records`.
- `role_timesheet` đọc `core.employees` và chỉ duyệt theo mối quan hệ `employee -> domain.timesheet_entries`.

Nghiêm cấm việc duyệt các mối quan hệ xuyên miền nghiệp vụ trong metadata phân quyền của Hasura.

### 3. Quản trị theo ba kịch bản đối với các thuộc tính miền nghiệp vụ (Tier 3) {#3-three-scenario-governance-for-domain-attributes-tier-3}

Khi các ứng dụng Tier 3 định nghĩa những thuộc tính đặc thù của miền nghiệp vụ, `dxos-operator` sẽ đánh giá theo ba kịch bản:

- **Kịch bản 1 (Các thuộc tính độc lập):**
  Các ứng dụng quản lý những thuộc tính riêng biệt trong các bảng `domain.*` được cô lập của mình. Không có sự phụ thuộc lẫn nhau và không phát sinh chi phí đồng bộ.

- **Kịch bản 2 (Liên kết khái niệm dùng chung thông qua kiểu ngữ nghĩa):**
  Khi hai ứng dụng cùng sử dụng một khái niệm doanh nghiệp có nguồn dữ liệu có thẩm quyền (ví dụ: chứng chỉ kỹ thuật chính thức):
  1. Cả hai manifest liên kết các cột tương ứng với một URI **`semanticType` toàn cục** (ví dụ: `urn:dxos:concept:hr:technical_certification`).
  2. Hệ thống thực thi hợp đồng **Một bên ghi / Nhiều bên đọc (Single-Writer / Multi-Reader)**: một ứng dụng được đăng ký là **chủ thể chịu trách nhiệm ghi dữ liệu (Write Owner)** có thẩm quyền, trong khi các ứng dụng khác được đăng ký là **bản sao chỉ đọc (Read Replicas)**.
  3. Các bản cập nhật từ Owner phát sinh những sự kiện mang tính transaction vào `core.outbox_events`. Các workflow của Kestra phân phối sự kiện đến các bản sao chỉ đọc của những thành phần đăng ký nhận sự kiện (subscriber) để cập nhật dữ liệu một cách bất đồng bộ.

- **Kịch bản 3 (Dừng ngay khi phát hiện xung đột schema):**
  Nếu hai ứng dụng khai báo cùng một `semanticType` nhưng có kiểu dữ liệu không tương thích, hoặc nếu cả hai ứng dụng cùng cố gắng nhận quyền **Write Owner** đối với một khái niệm ngữ nghĩa, `dxos-operator` sẽ dừng ngay trong quá trình `plan` / `reconcile` (**Fail-Fast**). Không có schema xung đột nào được phép đưa vào môi trường thực thi.

## Hệ quả {#consequences}

- `core.employees` luôn duy trì trạng thái thuần khiết, tối giản và không bị ảnh hưởng khi có thêm các ứng dụng mới trong tương lai.
- Các ứng dụng có thể phát triển schema miền nghiệp vụ một cách độc lập mà không có nguy cơ xảy ra lỗi hỏng dữ liệu do xung đột ghi.
- Dữ liệu nghiệp vụ dùng chung được đồng bộ một cách đáng tin cậy thông qua cơ chế phân phối sự kiện tường minh, thay vì sử dụng trigger cơ sở dữ liệu thiếu linh hoạt hoặc suy đoán dựa trên tên cột.
