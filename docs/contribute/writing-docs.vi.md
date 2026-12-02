---
title: Viết tài liệu
description: Kiểu trang Diataxis, front matter, điều hướng và kiểm tra tài liệu.
diataxis: how-to
status: active
last_reviewed: 2026-11-30
source_reviewed: 2026-11-30
---

# Viết tài liệu

Tài liệu là một phần của sản phẩm. Tài liệu được build bằng MkDocs Material từ
`docs/`, kiểm tra trong CI và công bố từ `main`.

## Chọn kiểu trang {#choose-a-page-type}

Mỗi trang chỉ thuộc một kiểu Diataxis:

| Type | Use it for | Example |
| --- | --- | --- |
| `tutorial` | Kinh nghiệm bắt đầu có hướng dẫn và trạng thái kết thúc đã biết | [Cài đặt](../get-started/installation.md) |
| `how-to` | Các bước hoàn thành một tác vụ cụ thể | [Yêu cầu](../tasks/use/requests.md) |
| `reference` | Hành vi bắt buộc, trường, route và hợp đồng | [Schema manifest](../reference/manifest/schema.md) |
| `explanation` | Vì sao hệ thống có hình dạng hiện tại | [Ba Tier](../concepts/architecture/tiers.md) |

Không trộn các kiểu trong cùng một trang. Với một kiểu khác, hãy liên kết tới
trang chuẩn thay vì sao chép nội dung.

## Thêm front matter {#add-front-matter}

Mọi trang được công bố bắt đầu bằng:

```yaml
---
title: Data contracts
description: One sentence that explains what the page covers.
diataxis: reference
status: active
last_reviewed: 2026-11-16
---
```

| Field | Allowed values |
| --- | --- |
| `diataxis` | `tutorial`, `how-to`, `reference`, `explanation` |
| `status` | `draft`, `proposed`, `active`, `deprecated`, `historical` |
| `last_reviewed` | `YYYY-MM-DD` |

Các trang `draft`, `proposed`, `deprecated` và `historical` nhận banner từ
`docs/status_banner.py`. Không tuyên bố nhiều hơn phần triển khai hỗ trợ.

## Thêm trang vào điều hướng {#add-the-page-to-navigation}

Thêm mọi trang được công bố vào `nav` trong `mkdocs.yml`. Một trang không thể
truy cập từ điều hướng sẽ thất bại trong docs test. Ngoại lệ là ADR: chỉ các
quyết định nền tảng xuất hiện trong `nav`, còn mọi ADR phải được liên kết từ
`adr/index.md` (được liệt kê trong `not_in_nav` để strict build không cảnh báo).
`docs/` chỉ chứa các trang đã công bố: giữ kế hoạch và bằng chứng thô ngoài thư
mục này, và công bố phương pháp benchmark cùng kết quả trong
[Hiệu năng](../reference/performance.md). Trên trang
tiếng Việt, `extra.nav_vi` trong `mkdocs.yml` dịch tiêu đề điều hướng; hãy thêm
một mục cho mọi tiêu đề mới.

## Dịch một trang {#translate-a-page}

Tài liệu là song ngữ. Tiếng Việt là ngôn ngữ mặc định, được phục vụ dưới
`/opendx-os/docs/`, còn tiếng Anh được phục vụ dưới `/opendx-os/docs/en/`. Các
trang tiếng Anh là nguồn chân lý. `docs/index.md` là trang chủ tài liệu.

- Bản dịch nằm cạnh source dưới dạng `page.vi.md` và giữ cùng front matter,
  cộng `source_reviewed`: ngày `last_reviewed` của source tại thời điểm dịch.
  Liên kết vẫn tương đối với tên tệp tiếng Anh.
- Trang không có bản dịch hiển thị text tiếng Anh kèm thông báo ngắn.
- Khi `last_reviewed` của source mới hơn `source_reviewed`, bản dịch hiển thị
  thông báo “may be outdated” liên kết tới trang tiếng Anh.

`docs/i18n.py` triển khai cơ chế này: `mkdocs.yml` build trang tiếng Việt và
`mkdocs.en.yml` kế thừa nó, loại trừ `*.vi.md` và được build vào `en/` sau build
chính. Giữ hai danh sách `exclude_docs` giống nhau, chỉ khác ở `*.vi.md`.

## Sử dụng các tính năng của site {#use-the-site-features}

| Feature | How |
| --- | --- |
| Tooltips glossary | Thêm `*[TERM]: Meaning` vào `docs/_snippets/abbreviations.md`; snippet này được nối vào mọi trang |
| Chú thích code | Kết thúc dòng code bằng `# (1)!` và thêm danh sách đánh số ngay sau block |
| Tab liên kết | Các block `=== "Docker Compose"`; chọn một tab sẽ chuyển mọi tab có cùng nhãn |
| Sơ đồ | Fenced block ` ```mermaid ` |
| Trang landing | `docs/index.html` là trang static chỉ tiếng Việt tại site root (`/opendx-os/`), ngoài MkDocs build; xem [Công bố site](#publish-the-site) |

Thẻ xem trước mạng xã hội cần thư viện Cairo. Nếu thiếu, build bằng
`DOCS_SOCIAL=false`. Build cũng ghi `llms.txt` cho AI agent.

## Công bố site {#publish-the-site}

`.github/workflows/docs.yml` build tài liệu tiếng Việt vào `site/docs/` (site
tiếng Anh nằm trong `site/docs/en/`), sau đó chạy
`scripts/assemble-docs-site.py site`. Script sao chép landing page và
`docs/assets/` vào site root và ghi trang redirect tại `site/<path>/` cho mỗi
trang tài liệu, để URL của các trang trước khi tài liệu chuyển vào `/docs/` vẫn
hoạt động. Tái tạo bố cục công bố tại máy bằng hai lệnh sau:

```bash
mkdocs build --strict -d site/docs
python3 scripts/assemble-docs-site.py site
python3 -m http.server -d site    # then open http://127.0.0.1:8000/
```

Local server phục vụ site tại `/`, không phải `/opendx-os/`, nên liên kết logo tới
landing page không resolve tại đó.

## Tìm kiếm {#search}

Tính năng tìm kiếm là [Algolia DocSearch](https://docsearch.algolia.com/). Crawler
của Algolia lập chỉ mục site công bố hàng tuần; kết quả được lọc theo ngôn ngữ
đang đọc qua facet `lang`. `extra.algolia` trong `mkdocs.yml` chứa application ID,
search-only key và index name, còn `docs/overrides/main.html` gắn nút tìm kiếm.
Nếu thiếu `extra.algolia`, site không có tìm kiếm. Xem trước tại máy tìm trong
index đã công bố và liên kết kết quả tới local host. `mkdocs serve` không tải lại
thay đổi trong `docs/overrides/`; hãy khởi động lại.

## Viết liên kết {#write-links}

- Dùng liên kết tương đối giữa các trang, gồm phần mở rộng `.md`.
- Liên kết tới trang chuẩn, không tới section trùng lặp.
- Tệp kho ngoài `docs/` không thuộc site; nêu tên chúng bằng code style thay vì
  liên kết.
- Sau khi di chuyển một trang, thêm redirect trong `mkdocs.yml` và cập nhật tham
  chiếu trong `AGENTS.md`, README gốc `README.md` và `contracts/`.

## Chạy kiểm tra {#run-the-checks}

```bash
python3 -m venv .venv-docs
. .venv-docs/bin/activate
pip install -r requirements-docs.txt
mkdocs serve      # http://127.0.0.1:8000/opendx-os/docs/ and /opendx-os/docs/en/
mkdocs build --strict
python3 -m unittest tests.test_docs -v
vale sync && vale docs   # prose lint, https://vale.sh
```

Đặt `DOCS_SKIP_EN=1` để build chỉ site tiếng Việt khi đang phát triển.
`tests/test_docs.py` kiểm tra front matter, điều hướng, liên kết tương đối,
liên kết landing page và site assembly, bản dịch, độ bao phủ ADR và các thuật ngữ
của data model lỗi thời. Xem [Xác minh](verification.md) để biết trạng thái bằng
chứng.
