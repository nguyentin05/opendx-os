# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""Deterministic synthetic PDF fixtures for parser quality tests.

The pages are raster images without a text layer, so Docling must run Tesseract
and TableFormer on them. Fonts come from the Noto Core package; tests skip rather
than pretend to pass when no Vietnamese-capable font is installed.
"""

from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

FONT_CANDIDATES = (
    "/usr/share/fonts/noto/NotoSerif-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSerif-Regular.ttf",
)


def vietnamese_font() -> str:
    for path in FONT_CANDIDATES:
        if Path(path).is_file():
            return path
    pytest.skip("requires a Vietnamese-capable font (fonts-noto-core)")


def scanned_table_pdf(
    header: list[str],
    rows: list[list[str]],
    *,
    title: str = "",
    caption: str = "",
    row_height: int = 150,
    font_size: int = 48,
    width: int = 1600,
) -> bytes:
    """Render a bordered table on one page with no text layer.

    Header cells may contain ``\\n`` to exercise a wrapped header. ``caption`` is
    drawn below the table as a plain paragraph.
    """
    font = ImageFont.truetype(vietnamese_font(), font_size)
    line_height = font_size + 12
    top = 40 + (font_size + 20 if title else 0)
    bottom = top + row_height * (len(rows) + 1)
    captions = caption.split("\n") if caption else []
    image = Image.new("RGB", (width, bottom + 40 + len(captions) * line_height), "white")
    draw = ImageDraw.Draw(image)
    if title:
        draw.text((60, 50), title, font=font, fill="black")
    left, right = 60, width - 60
    column_width = (right - left) / len(header)
    for index in range(len(header) + 1):
        x = left + index * column_width
        draw.line((x, top, x, bottom), "black", 3)
    for index in range(len(rows) + 2):
        y = top + index * row_height
        draw.line((left, y, right, y), "black", 3)
    for row_index, cells in enumerate([header, *rows]):
        for column, cell in enumerate(cells):
            for line_index, line in enumerate(cell.split("\n")):
                draw.text(
                    (left + column * column_width + 20,
                     top + row_index * row_height + 24 + line_index * line_height),
                    line, font=font, fill="black",
                )
    for index, line in enumerate(captions):
        draw.text((60, bottom + 40 + index * line_height), line, font=font, fill="black")
    raw = BytesIO()
    image.save(raw, format="PDF", resolution=200)
    return raw.getvalue()
