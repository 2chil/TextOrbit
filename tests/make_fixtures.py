#!/usr/bin/env python3
"""Generate synthetic OCR fixtures for TextOrbit tests.

Outputs (in tests/fixtures/):
  sample-en.png   1200x630 English invoice text on white
  sample-ko.png   1200x630 Korean document text on white
  sample-dark.png 1200x630 light text on a dark background (tests auto-inversion)
  sample-scan.pdf 2-page image-only (scanned) PDF: page 1 English, page 2 Korean
  sample-text.pdf 1-page digital PDF with a real embedded text layer
"""
import pathlib
from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parent
OUT = ROOT / "fixtures"
OUT.mkdir(parents=True, exist_ok=True)

LATIN_BOLD = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
LATIN_REG = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"
KOREAN = "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf"


def load_font(path, size):
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.truetype(LATIN_REG, size)


def render_page(size, lines, bg=(255, 254, 250), ink=(18, 22, 26), justify="left", pad=90):
    """lines: list of (text, font_path, font_size, gap_after)."""
    w, h = size
    img = Image.new("RGB", size, bg)
    d = ImageDraw.Draw(img)
    y = pad
    for text, fpath, fsize, gap in lines:
        font = load_font(fpath, fsize)
        if justify == "center":
            tw = d.textlength(text, font=font)
            x = (w - tw) / 2
        else:
            x = pad
        d.text((x, y), text, font=font, fill=ink)
        y += fsize + gap
    return img


def build_pngs():
    en_lines = [
        ("INVOICE", LATIN_BOLD, 66, 34),
        ("Invoice No: 2026-128", LATIN_REG, 46, 24),
        ("Date: December 20, 2026", LATIN_REG, 46, 24),
        ("Total amount: $148.50", LATIN_BOLD, 50, 24),
        ("Payment status: Paid in full", LATIN_REG, 46, 30),
        ("Thank you for your business.", LATIN_REG, 44, 0),
    ]
    render_page((1200, 630), en_lines).save(OUT / "sample-en.png")

    ko_lines = [
        ("한글 인식 테스트 문서입니다.", KOREAN, 54, 36),
        ("서울특별시 강남구 테헤란로 123", KOREAN, 46, 30),
        ("주문 번호: 2026-0042", KOREAN, 46, 30),
        ("이미지를 텍스트로 변환합니다.", KOREAN, 46, 30),
        ("업로드 없이 브라우저에서 처리됩니다.", KOREAN, 46, 30),
        ("오늘 날짜는 2026년 12월 20일입니다.", KOREAN, 46, 0),
    ]
    render_page((1200, 700), ko_lines).save(OUT / "sample-ko.png")


def build_dark_png():
    dark_lines = [
        ("Dark mode screenshot test", LATIN_BOLD, 56, 34),
        ("Text on a dark background is inverted for OCR", LATIN_REG, 42, 30),
        ("Invoice 2026-9001", LATIN_REG, 46, 26),
        ("Total: $64.00", LATIN_BOLD, 48, 0),
    ]
    render_page((1200, 630), dark_lines, bg=(15, 23, 42), ink=(248, 250, 252)).save(OUT / "sample-dark.png")


def build_text_pdf():
    # A digital PDF that already has a real text layer (no OCR needed).
    from reportlab.pdfgen import canvas
    from reportlab.lib.pagesizes import letter
    c = canvas.Canvas(str(OUT / "sample-text.pdf"), pagesize=letter)
    c.setFont("Helvetica-Bold", 24)
    c.drawString(72, 700, "Digital PDF with a text layer")
    c.setFont("Helvetica", 14)
    c.drawString(72, 660, "This PDF already contains selectable text.")
    c.drawString(72, 638, "TextOrbit reads it directly instead of running OCR.")
    c.save()


def build_pdf():
    page1 = render_page(
        (1240, 1600),
        [
            ("QUARTERLY REPORT", LATIN_BOLD, 68, 30),
            ("Quarter 4 - 2026", LATIN_BOLD, 50, 44),
            ("Revenue: $42,000", LATIN_REG, 48, 26),
            ("Customers: 1,280", LATIN_REG, 48, 26),
            ("The team shipped three new features.", LATIN_REG, 46, 26),
            ("Read every page on your device.", LATIN_REG, 46, 0),
        ],
    )
    page2 = render_page(
        (1240, 1600),
        [
            ("분기 보고서 요약", KOREAN, 66, 36),
            ("2026년 4분기 실적", KOREAN, 50, 44),
            ("매출: 42,000,000원", KOREAN, 48, 26),
            ("고객 수: 1,280명", KOREAN, 48, 26),
            ("모든 문서는 기기 안에서 안전하게 처리됩니다.", KOREAN, 46, 26),
            ("업로드 없이 브라우저에서 처리됩니다.", KOREAN, 46, 0),
        ],
    )
    # Image-only pages -> a "scanned" PDF without an embedded text layer.
    page1.save(OUT / "sample-scan.pdf", "PDF", resolution=150.0, save_all=True, append_images=[page2])


if __name__ == "__main__":
    build_pngs()
    build_dark_png()
    build_pdf()
    build_text_pdf()
    for p in sorted(OUT.iterdir()):
        print(p.name, p.stat().st_size)
