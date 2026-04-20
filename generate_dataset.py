# -*- coding: utf-8 -*-
"""
╔══════════════════════════════════════════════════════════════╗
║              PDF DATASET GENERATOR — v1.0                   ║
║  Tạo 6 biến thể giả lỗi scan cho mỗi file PDF gốc          ║
╚══════════════════════════════════════════════════════════════╝

Yêu cầu cài đặt (chạy 1 lần):
    pip install PyMuPDF Pillow

Cách dùng:
    1. Sửa phần CẤU HÌNH bên dưới
    2. Chạy: python generate_dataset.py

Kết quả: Folder DST_ROOT chứa các sub-folder theo loại tài liệu,
         bên trong chia tiếp theo 6 biến thể.
"""

# ── Fix encoding cho Windows console ──────────────────────────
import sys, io as _io
sys.stdout = _io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.stderr = _io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

import io
import math
import random
import unicodedata
from pathlib import Path

import fitz                                          # PyMuPDF — đọc/render PDF
from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageFilter  # xử lý ảnh

# ══════════════════════════════════════════════════════════════
#  ★  CẤU HÌNH — CHỈ CẦN SỬA PHẦN NÀY  ★
# ══════════════════════════════════════════════════════════════

# Thư mục chứa các folder tài liệu gốc
SRC_ROOT = Path(r"c:\Users\DELL\Desktop\HS")

# Thư mục output (sẽ được tạo tự động)
DST_ROOT = Path(r"c:\Users\DELL\Desktop\HS_Dataset")

# Danh sách folder cần xử lý và số file tối đa lấy từ mỗi folder.
# • Nếu folder có ÍT HƠN quota → lấy hết.
# • Nếu folder có NHIỀU HƠN quota → chọn ngẫu nhiên đủ quota.
# Thêm/bớt folder tại đây, ví dụ: "Chứng nhận góp vốn": 8
FOLDER_QUOTA = {
    "BCTC 200":                     5,
    "ĐKKD":                        10,
    "Đăng ký phương tiện vận tải": 10,
    "GCN QSDD":                    10,
    # ── Thêm loại tài liệu mới vào đây ──
    # "Chứng nhận góp vốn":          8,
    # "Sổ cổ đông":                  8,
}

# Chữ hiển thị trong watermark
WATERMARK_TEXT = "BẢN SAO"

FONT_CANDIDATES = [
    "arial.ttf",
    r"C:\Windows\Fonts\arial.ttf",
    r"C:\Windows\Fonts\segoeui.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
]

# Seed ngẫu nhiên — đặt cùng số để kết quả chọn file luôn giống nhau
RANDOM_SEED = 42

# ══════════════════════════════════════════════════════════════
#  CORE HELPERS
# ══════════════════════════════════════════════════════════════

def pdf_to_images(pdf_path: Path, dpi: int = 150) -> list:
    """Chuyển mỗi trang PDF thành ảnh PIL RGB."""
    doc = fitz.open(str(pdf_path))
    images = []
    mat = fitz.Matrix(dpi / 72, dpi / 72)
    for page in doc:
        pix = page.get_pixmap(matrix=mat, alpha=False)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        images.append(img)
    doc.close()
    return images


def save_pdf(images: list, out_path: Path):
    """Lưu danh sách ảnh PIL thành 1 file PDF nhiều trang."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    imgs = [img.convert("RGB") for img in images]
    imgs[0].save(buf, format="PDF", save_all=True, append_images=imgs[1:])
    out_path.write_bytes(buf.getvalue())


def load_font(font_size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for font_path in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(font_path, font_size)
        except Exception:
            continue
    return ImageFont.load_default()


def draw_centered_text(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int],
                       text: str, font: ImageFont.ImageFont, fill: tuple[int, int, int, int]):
    bbox = draw.multiline_textbbox((0, 0), text, font=font, align="center", spacing=6)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    x = box[0] + (box[2] - box[0] - tw) / 2
    y = box[1] + (box[3] - box[1] - th) / 2
    draw.multiline_text((x, y), text, font=font, fill=fill, align="center", spacing=6)


def draw_text_on_arc(base: Image.Image, text: str, center: tuple[int, int], radius: int,
                     start_angle: float, end_angle: float,
                     font: ImageFont.ImageFont, fill: tuple[int, int, int, int]):
    draw = ImageDraw.Draw(base)
    chars = list(text)
    if not any(ch.strip() for ch in chars):
        return

    sample_box = draw.textbbox((0, 0), "A", font=font)
    space_advance = max(6, int((sample_box[2] - sample_box[0]) * 0.45))
    glyphs = []
    for ch in chars:
        if ch == " ":
            glyphs.append((ch, space_advance))
            continue
        bbox = draw.textbbox((0, 0), ch, font=font)
        cw = max(1, bbox[2] - bbox[0])
        glyphs.append((ch, cw + max(2, cw // 8)))

    arc_len = max(1.0, abs(math.radians(end_angle - start_angle)) * radius)
    total_advance = max(1.0, sum(advance for _, advance in glyphs))
    advance_scale = min(1.25, max(0.78, arc_len / total_advance))
    cursor = max(0.0, (arc_len - total_advance * advance_scale) / 2)
    direction = 1 if end_angle >= start_angle else -1

    for ch, advance in glyphs:
        mid_advance = cursor + (advance * advance_scale / 2)
        angle = start_angle + direction * math.degrees(mid_advance / max(radius, 1))
        cursor += advance * advance_scale
        if ch == " ":
            continue

        bbox = draw.textbbox((0, 0), ch, font=font)
        cw = bbox[2] - bbox[0]
        ch_h = bbox[3] - bbox[1]
        glyph = Image.new("RGBA", (cw + 12, ch_h + 12), (0, 0, 0, 0))
        gdraw = ImageDraw.Draw(glyph)
        gdraw.text((6, 6), ch, font=font, fill=fill)
        rotation = angle + 90 if direction > 0 else angle - 90
        rotated = glyph.rotate(rotation, expand=True, resample=Image.Resampling.BICUBIC)
        radians = math.radians(angle)
        x = int(center[0] + radius * math.cos(radians) - rotated.width / 2)
        y = int(center[1] + radius * math.sin(radians) - rotated.height / 2)
        base.alpha_composite(rotated, (x, y))


def draw_rough_ellipse(draw: ImageDraw.ImageDraw, bbox: tuple[int, int, int, int],
                       outline: tuple[int, int, int, int], width: int, jitter: int, passes: int):
    x0, y0, x1, y1 = bbox
    width_jitter = max(1, width // 5)
    for _ in range(passes):
        bx0 = x0 + random.randint(-jitter, jitter)
        by0 = y0 + random.randint(-jitter, jitter)
        bx1 = x1 + random.randint(-jitter, jitter)
        by1 = y1 + random.randint(-jitter, jitter)
        stroke = max(1, width + random.randint(-width_jitter, width_jitter))
        draw.ellipse((bx0, by0, bx1, by1), outline=outline, width=stroke)


def make_star_points(cx: int, cy: int, outer_radius: int, inner_radius: float) -> list[tuple[float, float]]:
    points = []
    for i in range(10):
        angle = math.radians(-90 + i * 36)
        radius = outer_radius if i % 2 == 0 else inner_radius
        points.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
    return points


def distress_alpha(image: Image.Image) -> Image.Image:
    w, h = image.size
    mask = Image.new("L", (w, h), 255)
    draw = ImageDraw.Draw(mask)

    for _ in range(max(8, (w * h) // 18000)):
        rx = random.randint(max(2, w // 150), max(6, w // 55))
        ry = random.randint(max(2, h // 150), max(6, h // 55))
        cx = random.randint(0, w)
        cy = random.randint(0, h)
        draw.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=random.randint(185, 245))

    for _ in range(max(4, w // 80)):
        x1 = random.randint(0, w)
        y1 = random.randint(0, h)
        x2 = x1 + random.randint(-max(6, w // 12), max(6, w // 12))
        y2 = y1 + random.randint(-max(6, h // 12), max(6, h // 12))
        draw.line((x1, y1, x2, y2), fill=random.randint(195, 240), width=random.randint(1, max(1, w // 180)))

    mask = mask.filter(ImageFilter.GaussianBlur(radius=max(0.35, w / 320)))
    alpha = ImageChops.multiply(image.getchannel("A"), mask)
    alpha = alpha.filter(ImageFilter.GaussianBlur(radius=max(0.18, w / 520)))
    distressed = image.copy()
    distressed.putalpha(alpha)
    return distressed


def make_circular_stamp(text: str, diameter: int) -> Image.Image:
    stamp = Image.new("RGBA", (diameter, diameter), (0, 0, 0, 0))
    draw = ImageDraw.Draw(stamp)
    red = (185, 28, 28, 190)
    outer = max(6, diameter // 34)
    inner = max(3, diameter // 64)
    pad = max(12, diameter // 11)

    draw_rough_ellipse(draw, (outer, outer, diameter - outer, diameter - outer), red, outer,
                       max(2, diameter // 70), 4)
    draw_rough_ellipse(draw, (pad, pad, diameter - pad, diameter - pad), red, inner,
                       max(2, diameter // 90), 3)

    dot_r = max(3, diameter // 50)
    ring_r = int(diameter * 0.355)
    cx = cy = diameter // 2
    for angle in (28, 90, 152, 208, 332):
        radians = math.radians(angle)
        dx = int(ring_r * math.cos(radians))
        dy = int(ring_r * math.sin(radians))
        draw.ellipse((cx + dx - dot_r, cy + dy - dot_r, cx + dx + dot_r, cy + dy + dot_r), fill=red)

    arc_font = load_font(max(11, diameter // 21))
    main_font = load_font(max(18, diameter // 10))
    sub_font = load_font(max(11, diameter // 20))
    draw_text_on_arc(stamp, "CONG TY CO PHAN QUOC TE", (cx, cy), int(diameter * 0.39),
                     198, 342, arc_font, red)
    draw_text_on_arc(stamp, "SAO Y BAN CHINH", (cx, cy), int(diameter * 0.39),
                     162, 18, arc_font, red)

    star_outer = max(14, diameter // 11)
    star_points = make_star_points(cx, cy - max(2, diameter // 24), star_outer, star_outer * 0.42)
    draw.polygon(star_points, outline=red, fill=(185, 28, 28, 72))
    core_r = max(12, diameter // 8)
    draw.ellipse((cx - core_r, cy - core_r, cx + core_r, cy + core_r),
                 outline=red, width=max(2, diameter // 90))

    draw_centered_text(draw, (diameter // 4, diameter // 2 + diameter // 12, diameter * 3 // 4, diameter * 3 // 4),
                       text, main_font, red)
    draw_centered_text(draw, (diameter // 4, diameter * 3 // 4 - diameter // 18, diameter * 3 // 4, diameter * 5 // 6),
                       "COPY", sub_font, red)

    stamp = distress_alpha(stamp)
    stamp = stamp.filter(ImageFilter.GaussianBlur(radius=max(0.28, diameter / 520)))
    stamp = stamp.rotate(random.uniform(-10, 10), expand=True, resample=Image.Resampling.BICUBIC)
    stamp = distress_alpha(stamp)
    return stamp


def sanitize_pdf_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text or "")
    stripped = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    stripped = stripped.replace("Đ", "D").replace("đ", "d")
    return " ".join(stripped.upper().split())


def get_pdf_label(text: str, fallback: str = "BAN SAO") -> str:
    cleaned = sanitize_pdf_text(text)
    if not cleaned or "?" in cleaned:
        return fallback
    return cleaned


def pdf_insert_rotated_text(page: fitz.Page, point: fitz.Point, text: str, fontsize: float,
                            angle: float, color: tuple[float, float, float],
                            opacity: float, fontname: str = "helv"):
    if not text:
        return
    page.insert_text(
        point,
        text,
        fontname=fontname,
        fontsize=fontsize,
        color=color,
        morph=(point, fitz.Matrix(angle)),
        fill_opacity=opacity,
        stroke_opacity=opacity,
        overlay=True,
    )


def pdf_insert_arc_text(page: fitz.Page, text: str, center: fitz.Point, radius: float,
                        start_angle: float, end_angle: float, fontsize: float,
                        color: tuple[float, float, float], opacity: float,
                        fontname: str = "helv"):
    text = sanitize_pdf_text(text)
    if not text:
        return

    font = fitz.Font(fontname)
    chars = list(text)
    widths = []
    for ch in chars:
        if ch == " ":
            widths.append(max(fontsize * 0.34, 4.0))
        else:
            widths.append(max(font.text_length(ch, fontsize=fontsize), fontsize * 0.24))

    total = sum(widths) or 1.0
    arc_len = abs(math.radians(end_angle - start_angle)) * radius
    scale = min(1.18, max(0.82, arc_len / total))
    cursor = max(0.0, (arc_len - total * scale) / 2)
    direction = 1 if end_angle >= start_angle else -1

    for ch, width in zip(chars, widths):
        mid = cursor + (width * scale / 2)
        angle = start_angle + direction * math.degrees(mid / max(radius, 1))
        cursor += width * scale
        if ch == " ":
            continue

        radians = math.radians(angle)
        x = center.x + radius * math.cos(radians) - (width * scale / 2)
        y = center.y + radius * math.sin(radians) + fontsize * 0.32
        rotation = angle + 90 if direction > 0 else angle - 90
        pdf_insert_rotated_text(page, fitz.Point(x, y), ch, fontsize, rotation, color, opacity, fontname=fontname)


def pdf_add_text_watermark(page: fitz.Page, text: str):
    text = get_pdf_label(text)
    if not text:
        return

    w = page.rect.width
    h = page.rect.height
    color = (0.72, 0.12, 0.12)
    fontsize = max(26.0, w / 9.8)
    angle = -33
    font = fitz.Font("helv")
    text_w = font.text_length(text, fontsize=fontsize)
    x_step = max(120.0, text_w * 0.95)
    y_step = max(90.0, fontsize * 2.5)
    y = -fontsize * 0.8
    while y < h + fontsize * 2:
        x = -text_w
        while x < w + text_w:
            pt = fitz.Point(x, y)
            pdf_insert_rotated_text(page, pt, text, fontsize, angle, color, 0.11)
            x += x_step
        y += y_step


def pdf_draw_rough_circle(page: fitz.Page, center: fitz.Point, radius: float,
                          width: float, color: tuple[float, float, float],
                          opacity: float, passes: int, jitter: float):
    for _ in range(passes):
        dx = random.uniform(-jitter, jitter)
        dy = random.uniform(-jitter, jitter)
        dr = random.uniform(-jitter, jitter)
        page.draw_circle(
            fitz.Point(center.x + dx, center.y + dy),
            max(2.0, radius + dr),
            color=color,
            width=max(0.7, width + random.uniform(-width * 0.22, width * 0.22)),
            stroke_opacity=max(0.12, opacity + random.uniform(-0.05, 0.04)),
            overlay=True,
        )


def pdf_add_selectable_stamp(page: fitz.Page, center: fitz.Point, diameter: float, text: str):
    color = (0.73, 0.13, 0.13)
    opacity = 0.56
    radius = diameter / 2
    outer_radius = radius - diameter * 0.035
    inner_radius = radius - diameter * 0.12
    outer_width = max(1.4, diameter * 0.018)
    inner_width = max(0.8, diameter * 0.007)

    pdf_draw_rough_circle(page, center, outer_radius, outer_width, color, opacity, 4, diameter * 0.01)
    pdf_draw_rough_circle(page, center, inner_radius, inner_width, color, opacity * 0.95, 3, diameter * 0.007)

    dot_radius = max(1.2, diameter * 0.013)
    orbit = diameter * 0.355
    for angle in (28, 90, 152, 208, 332):
        radians = math.radians(angle)
        px = center.x + orbit * math.cos(radians)
        py = center.y + orbit * math.sin(radians)
        page.draw_circle(
            fitz.Point(px, py),
            dot_radius,
            color=color,
            fill=color,
            width=0.5,
            stroke_opacity=opacity,
            fill_opacity=opacity,
            overlay=True,
        )

    pdf_insert_arc_text(page, "CONG TY CO PHAN QUOC TE", center, diameter * 0.39,
                        198, 342, max(7.0, diameter * 0.052), color, opacity * 0.92)
    pdf_insert_arc_text(page, "SAO Y BAN CHINH", center, diameter * 0.39,
                        162, 18, max(7.0, diameter * 0.052), color, opacity * 0.92)

    mid_text = get_pdf_label(text)
    pdf_insert_rotated_text(
        page,
        fitz.Point(center.x - diameter * 0.17, center.y + diameter * 0.11),
        mid_text,
        max(9.0, diameter * 0.082),
        0,
        color,
        opacity * 0.96,
    )
    pdf_insert_rotated_text(
        page,
        fitz.Point(center.x - diameter * 0.08, center.y + diameter * 0.23),
        "COPY",
        max(6.5, diameter * 0.045),
        0,
        color,
        opacity * 0.9,
    )
    hidden_rect = fitz.Rect(
        center.x - diameter * 0.33,
        center.y - diameter * 0.06,
        center.x + diameter * 0.33,
        center.y + diameter * 0.28,
    )
    page.insert_textbox(
        hidden_rect,
        f"CONG TY CO PHAN QUOC TE\nSAO Y BAN CHINH\n{mid_text} COPY",
        fontname="helv",
        fontsize=max(5.5, diameter * 0.034),
        align=1,
        color=color,
        fill_opacity=0.03,
        stroke_opacity=0.03,
        overlay=True,
    )


def apply_pdf_watermark_to_doc(doc: fitz.Document, text: str):
    for page in doc:
        rect = page.rect
        w, h = rect.width, rect.height
        pdf_add_text_watermark(page, text)

        diameter = max(110.0, min(w, h) * 0.24)
        cx = random.uniform(w * 0.32, w * 0.58)
        cy = random.uniform(h * 0.28, h * 0.54)
        pdf_add_selectable_stamp(page, fitz.Point(cx, cy), diameter, text)


# ══════════════════════════════════════════════════════════════
#  6 BIẾN THỂ
# ══════════════════════════════════════════════════════════════

# ── Biến thể 1: 100 DPI ───────────────────────────────────────
def variant_100dpi(pdf_path: Path, out_path: Path):
    """
    Render PDF ở 100 DPI (thấp hơn tiêu chuẩn 150-200 DPI).
    Kết quả: ảnh mờ, nhiễu nhẹ — giả lỗi máy scan độ phân giải thấp.
    """
    doc = fitz.open(str(pdf_path))
    images = []
    mat = fitz.Matrix(100 / 72, 100 / 72)       # 100 dpi
    for page in doc:
        pix = page.get_pixmap(matrix=mat, alpha=False)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        images.append(img)
    doc.close()
    save_pdf(images, out_path)
    print(f"    ✓ 100dpi  → {out_path.name}")


# ── Biến thể 2: Nghiêng (edge case) ──────────────────────────
def variant_nghieng(pdf_path: Path, out_path: Path):
    """
    Xoay mỗi trang ngẫu nhiên từ 2° đến 8° (trái hoặc phải).
    Giả lỗi đặt tài liệu lệch trên máy scan.
    """
    images = pdf_to_images(pdf_path)
    result = []
    for img in images:
        angle = random.uniform(2.0, 8.0) * random.choice([-1, 1])
        rotated = img.rotate(angle, expand=False, fillcolor=(255, 255, 255))
        result.append(rotated)
    save_pdf(result, out_path)
    print(f"    ✓ nghiêng → {out_path.name}")


# ── Biến thể 3: Chèn dầu ─────────────────────────────────────
def _draw_oil_stain(draw, cx, cy, rx, ry, color):
    """Vẽ 1 hình ellipse mờ giả vết dầu/bẩn."""
    draw.ellipse([(cx - rx, cy - ry), (cx + rx, cy + ry)], fill=color)


def variant_chen_dau(pdf_path: Path, out_path: Path):
    """
    Thêm 3-7 vết dầu màu nâu/vàng bán trong suốt lên trang.
    Mỗi vết được blur Gaussian để trông tự nhiên.
    Giả tài liệu bị dính dầu/bụi bẩn khi scan.
    """
    images = pdf_to_images(pdf_path)
    result = []
    for img in images:
        w, h = img.size
        overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        for _ in range(random.randint(3, 7)):
            cx = random.randint(int(w * 0.1), int(w * 0.9))
            cy = random.randint(int(h * 0.15), int(h * 0.85))
            rx = random.randint(20, 70)
            ry = random.randint(15, 50)
            r  = random.randint(90, 140)
            g  = random.randint(70, 110)
            b  = random.randint(10, 50)
            a  = random.randint(80, 150)
            _draw_oil_stain(draw, cx, cy, rx, ry, (r, g, b, a))
            # vết phụ nhỏ hơn cho tự nhiên
            _draw_oil_stain(draw,
                            cx + random.randint(-20, 20),
                            cy + random.randint(-15, 15),
                            rx // 2, ry // 2, (r - 20, g - 20, b, a - 30))
        overlay = overlay.filter(ImageFilter.GaussianBlur(radius=4))
        merged  = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
        result.append(merged)
    save_pdf(result, out_path)
    print(f"    ✓ chèn dầu→ {out_path.name}")


# ── Biến thể 4: Ngược trang 2, 4, 6, ... ────────────────────
def variant_nguoc_trang(pdf_path: Path, out_path: Path):
    """
    Xoay 180° các trang chẵn (trang 2, 4, 6, ...).
    Giả lỗi đặt ngược giấy khi scan trang sau của tài liệu 2 mặt.
    """
    images = pdf_to_images(pdf_path)
    result = []
    for idx, img in enumerate(images):
        page_no = idx + 1                          # đếm từ 1
        if page_no % 2 == 0:                       # trang chẵn
            img = img.rotate(180)
        result.append(img)
    save_pdf(result, out_path)
    print(f"    ✓ ngược trang → {out_path.name}")


# ── Biến thể 5: Sọc ngang ─────────────────────────────────────
def variant_soc_ngang(pdf_path: Path, out_path: Path):
    """
    Thêm 5-15 sọc ngang xám với độ dày và độ đậm ngẫu nhiên.
    Giả lỗi đầu đọc scan bị bẩn hoặc lỗi cơ học.
    """
    images = pdf_to_images(pdf_path)
    result = []
    for img in images:
        w, h = img.size
        overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw    = ImageDraw.Draw(overlay)
        for _ in range(random.randint(5, 15)):
            y         = random.randint(int(h * 0.05), int(h * 0.95))
            thickness = random.randint(2, 8)
            alpha     = random.randint(60, 180)
            shade     = random.randint(30, 100)
            draw.rectangle([(0, y), (w, y + thickness)],
                           fill=(shade, shade, shade, alpha))
        merged = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
        result.append(merged)
    save_pdf(result, out_path)
    print(f"    ✓ sọc ngang → {out_path.name}")


# ── Biến thể 6: Watermark ─────────────────────────────────────
def _make_watermark_layer(w: int, h: int, text: str) -> Image.Image:
    """Tạo watermark với lớp chữ đậm hơn và thêm dấu tròn đỏ phía trên."""
    wm = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    font = load_font(max(28, w // 10))
    probe = ImageDraw.Draw(Image.new("RGBA", (10, 10), (0, 0, 0, 0)))
    bbox = probe.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]

    txt_img = Image.new("RGBA", (tw + 48, th + 48), (0, 0, 0, 0))
    ImageDraw.Draw(txt_img).text((24, 24), text, font=font, fill=(175, 20, 20, 88))
    txt_img = txt_img.rotate(33, expand=True, resample=Image.Resampling.BICUBIC)

    tw2, th2 = txt_img.size
    x_step = max(140, int(tw2 * 0.95))
    y_step = max(120, int(th2 * 1.25))
    for y in range(-th2, h + th2, y_step):
        for x in range(-tw2, w + tw2, x_step):
            wm.paste(txt_img, (x, y), txt_img)

    stamp = make_circular_stamp(text, max(150, min(w, h) // 5))
    sw, sh = stamp.size
    x_min = max(0, int(w * 0.18) - sw // 2)
    x_max = max(x_min, min(max(w - sw, 0), int(w * 0.58)))
    y_min = max(0, int(h * 0.18))
    y_max = max(y_min, min(max(h - sh, 0), int(h * 0.58)))
    x = random.randint(x_min, x_max)
    y = random.randint(y_min, y_max)
    wm.paste(stamp, (x, y), stamp)
    return wm


def variant_watermark(pdf_path: Path, out_path: Path):
    """
    In chữ watermark (mặc định 'BẢN SAO') màu đỏ bán trong suốt,
    nghiêng 45°, lặp khắp trang.
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc = fitz.open(str(pdf_path))
    apply_pdf_watermark_to_doc(doc, WATERMARK_TEXT)
    doc.save(str(out_path), garbage=4, deflate=True)
    doc.close()
    print(f"    ✓ watermark → {out_path.name}")


# ══════════════════════════════════════════════════════════════
#  DANH SÁCH BIẾN THỂ (tên folder + hàm xử lý)
#  Thứ tự ở đây = thứ tự folder output
# ══════════════════════════════════════════════════════════════
VARIANTS: list[tuple[str, callable]] = [
    ("01_100dpi",       variant_100dpi),
    ("02_nghieng",      variant_nghieng),
    ("03_chen_dau",     variant_chen_dau),
    ("04_nguoc_trang",  variant_nguoc_trang),
    ("05_soc_ngang",    variant_soc_ngang),
    ("06_watermark",    variant_watermark),
]


# ══════════════════════════════════════════════════════════════
#  XỬ LÝ 1 FOLDER
# ══════════════════════════════════════════════════════════════
def process_folder(folder_name: str, quota: int):
    src_dir = SRC_ROOT / folder_name
    if not src_dir.exists():
        print(f"  [SKIP] Không tìm thấy: {src_dir}")
        return

    all_pdfs = sorted(src_dir.glob("*.pdf"))
    if not all_pdfs:
        print(f"  [SKIP] Không có PDF trong: {folder_name}")
        return

    if len(all_pdfs) > quota:
        selected = sorted(random.sample(all_pdfs, quota))
        print(f"  [RANDOM] Chọn {quota}/{len(all_pdfs)} file")
    else:
        selected = all_pdfs
        print(f"  [OK] Dùng hết {len(all_pdfs)} file")

    for variant_name, fn in VARIANTS:
        out_dir = DST_ROOT / folder_name / variant_name
        out_dir.mkdir(parents=True, exist_ok=True)
        print(f"\n  ── {variant_name} ──")
        for pdf in selected:
            out_file = out_dir / f"{pdf.stem}__{variant_name}.pdf"
            try:
                fn(pdf, out_file)
            except Exception as err:
                print(f"    [ERROR] {pdf.name}: {err}")


# ══════════════════════════════════════════════════════════════
#  MAIN
# ══════════════════════════════════════════════════════════════
def main():
    random.seed(RANDOM_SEED)
    DST_ROOT.mkdir(parents=True, exist_ok=True)

    print("=" * 62)
    print("  PDF DATASET GENERATOR")
    print(f"  Nguồn : {SRC_ROOT}")
    print(f"  Output: {DST_ROOT}")
    print("=" * 62)

    for folder_name, quota in FOLDER_QUOTA.items():
        print(f"\n{'─'*62}")
        print(f"  FOLDER: {folder_name}  (lấy tối đa {quota} file)")
        print(f"{'─'*62}")
        process_folder(folder_name, quota)

    # ── Thống kê ──────────────────────────────────────────────
    print("\n" + "=" * 62)
    print("  HOÀN THÀNH!")
    total = 0
    for folder_name in FOLDER_QUOTA:
        dst = DST_ROOT / folder_name
        if dst.exists():
            cnt = len(list(dst.rglob("*.pdf")))
            print(f"  • {folder_name:<36} {cnt:>4} file")
            total += cnt
    print(f"  {'─'*44}")
    print(f"  {'TỔNG':<36} {total:>4} file")
    print("=" * 62)


if __name__ == "__main__":
    main()
