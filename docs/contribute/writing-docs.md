---
title: Soạn thảo tài liệu
description: Các loại tài liệu theo Diataxis, front matter, điều hướng và các bước kiểm tra tài liệu.
diataxis: how-to
audience: [platform-developer]
status: active
owner: platform
last_reviewed: 2026-11-16
---

# Soạn thảo tài liệu

Tài liệu là một phần của sản phẩm. Tài liệu được xây dựng bằng MkDocs Material từ thư mục `docs/`, được kiểm tra trong CI và được xuất bản từ nhánh `main`.

## Chọn loại tài liệu

Mỗi trang thuộc một loại tài liệu theo Diataxis:

| Loại | Sử dụng cho | Ví dụ |
| --- | --- | --- |
| `tutorial` | Hướng dẫn trải nghiệm đầu tiên theo từng bước với kết quả cuối cùng đã xác định | [Khởi chạy hệ thống cục bộ](../get-started/local-stack.vi.md) |
| `how-to` | Các bước thực hiện một tác vụ cụ thể | [Thêm ứng dụng](../guides/adding-an-app.vi.md) |
| `reference` | Hành vi bắt buộc, các trường, route và đặc tả hợp đồng | [Lược đồ Manifest](../reference/manifest/schema.vi.md) |
| `explanation` | Giải thích lý do hệ thống được thiết kế theo cấu trúc hiện tại | [Ba tầng kiến trúc](../architecture/tiers.vi.md) |

Không kết hợp cả bốn loại trong cùng một trang. Thay vào đó, hãy liên kết đến trang chuẩn tương ứng với các loại còn lại, thay vì sao chép nội dung của chúng.

## Thêm front matter

Mỗi trang được xuất bản phải bắt đầu bằng phần sau:

```yaml
---
title: Data contracts
description: One sentence that explains what the page covers.
diataxis: reference
audience: [app-author, platform-developer]
status: active
owner: platform
last_reviewed: 2026-11-16
---
```

| Trường | Các giá trị được phép |
| --- | --- |
| `diataxis` | `tutorial`, `how-to`, `reference`, `explanation` |
| `status` | `draft`, `proposed`, `active`, `deprecated`, `historical` |
| `audience` | `evaluator`, `operator`, `app-author`, `platform-developer`, `security-reviewer` |
| `owner` | Nhóm hoặc vai trò chịu trách nhiệm về trang |
| `last_reviewed` | `YYYY-MM-DD` |

Các trang có trạng thái `draft`, `proposed`, `deprecated` và `historical` sẽ hiển thị banner do `docs/status_banner.py` tạo ra. Không khẳng định những khả năng vượt quá mức mà phần triển khai thực tế hỗ trợ.

## Thêm trang vào điều hướng

Thêm mọi trang được xuất bản vào `nav` trong `mkdocs.yml`. Trang không thể truy cập thông qua hệ thống điều hướng sẽ khiến quá trình kiểm tra tài liệu thất bại. Các trang công khai tuyệt đối không được liên kết đến `docs/_internal/`; hãy đặt lịch sử, bằng chứng thô và kế hoạch trong thư mục này. Trên website tiếng Việt, `extra.nav_vi` trong `mkdocs.yml` dùng để dịch tiêu đề điều hướng; hãy thêm một mục tương ứng cho mỗi tiêu đề mới.

## Dịch một trang

Website hỗ trợ hai ngôn ngữ. Tiếng Việt là ngôn ngữ mặc định tại thư mục gốc của website và tiếng Anh được cung cấp tại đường dẫn `/en/`. Các trang tiếng Anh là nguồn thông tin chuẩn.

- Bản dịch được đặt cạnh trang nguồn với tên `page.vi.md` và giữ nguyên front matter, đồng thời bổ sung trường `source_reviewed`: ngày `last_reviewed` của trang nguồn tại thời điểm dịch. Các liên kết vẫn sử dụng đường dẫn tương đối dựa trên tên tệp tiếng Anh.
- Trang chưa có bản dịch sẽ hiển thị nội dung tiếng Anh kèm một thông báo ngắn.
- Khi `last_reviewed` của trang nguồn mới hơn `source_reviewed`, bản dịch sẽ hiển thị thông báo "có thể đã lỗi thời" kèm liên kết đến trang tiếng Anh.

`docs/i18n.py` triển khai cơ chế này: `mkdocs.yml` dùng để build website tiếng Việt, còn `mkdocs.en.yml` kế thừa cấu hình này, loại trừ các tệp `*.vi.md` và được build vào thư mục `en/` sau lần build chính. Giữ cho hai danh sách `exclude_docs` giống hệt nhau, ngoại trừ `*.vi.md` và trang đích chỉ dành cho tiếng Việt `/index.html`.

## Sử dụng các tính năng của website

| Tính năng | Cách sử dụng |
| --- | --- |
| Tooltip bảng thuật ngữ | Thêm `*[TERM]: Meaning` vào `docs/_snippets/abbreviations.md`; nội dung này sẽ được bổ sung vào mọi trang |
| Chú thích mã | Kết thúc một dòng mã bằng `# (1)!` và thêm danh sách được đánh số ngay sau khối mã |
| Các tab được liên kết | Sử dụng các khối `=== "Docker Compose"`; khi chọn một tab, mọi tab có cùng nhãn cũng sẽ chuyển theo |
| Sơ đồ | Sử dụng các khối mã có hàng rào với ngôn ngữ `mermaid` |
| Trang đích | `docs/index.html` là trang tĩnh chỉ dành cho tiếng Việt tại thư mục gốc của website; `/en/` chuyển hướng đến trang này |

Thẻ xem trước trên mạng xã hội cần thư viện Cairo. Nếu không có thư viện này, hãy build với `DOCS_SOCIAL=false`. Quá trình build cũng tạo tệp `llms.txt` dành cho các AI agent.

## Tìm kiếm

Chức năng tìm kiếm sử dụng [Algolia DocSearch](https://docsearch.algolia.com/). Trình thu thập dữ liệu của Algolia lập chỉ mục website đã xuất bản hằng tuần; kết quả được lọc theo ngôn ngữ đang xem thông qua facet `lang`. `extra.algolia` trong `mkdocs.yml` chứa application ID, search-only key và tên index; `docs/overrides/main.html` tích hợp nút tìm kiếm. Nếu không có `extra.algolia`, website sẽ không có chức năng tìm kiếm. Bản xem trước cục bộ tìm kiếm trên index đã xuất bản và liên kết kết quả đến máy chủ cục bộ. `mkdocs serve` không tự tải lại các thay đổi trong `docs/overrides/`; hãy khởi động lại lệnh này.

## Viết liên kết

- Sử dụng liên kết tương đối giữa các trang, bao gồm cả phần mở rộng `.md`.
- Liên kết đến trang chuẩn, không liên kết đến một bản sao của cùng một mục nội dung.
- Các tệp trong repository nằm ngoài `docs/` không thuộc website; hãy ghi tên chúng theo kiểu code thay vì tạo liên kết.
- Sau khi di chuyển một trang, hãy thêm quy tắc chuyển hướng trong `mkdocs.yml` và cập nhật các tham chiếu trong `AGENTS.md`, tệp `README.md` ở thư mục gốc và `contracts/`.

## Chạy các bước kiểm tra

```bash
python3 -m venv .venv-docs
. .venv-docs/bin/activate
pip install -r requirements-docs.txt
mkdocs serve      # http://127.0.0.1:8000/opendx-os/ and /opendx-os/en/
mkdocs build --strict
python3 -m unittest tests.test_docs -v
vale sync && vale docs   # prose lint, https://vale.sh
```

Đặt `DOCS_SKIP_EN=1` để chỉ build website tiếng Việt trong quá trình chỉnh sửa. `tests/test_docs.py` kiểm tra front matter, điều hướng, liên kết tương đối, việc loại trừ nội dung nội bộ, bản dịch, mức độ bao phủ ADR và các thuật ngữ mô hình dữ liệu đã lỗi thời. Xem [Xác minh](verification.vi.md) để biết quy ước về trạng thái bằng chứng.

