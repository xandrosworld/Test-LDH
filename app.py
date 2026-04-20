# -*- coding: utf-8 -*-
"""
PDF Dataset Generator — Web App
Chạy: python app.py
Mở trình duyệt: http://localhost:5000
"""

import io
import math
import os
import random
import threading
import unicodedata
import uuid
import zipfile
from pathlib import Path

import fitz
from flask import Flask, jsonify, render_template_string, request, send_file, Response
from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageFilter

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024  # 500 MB

# ── Job store (in-memory) ─────────────────────────────────────
jobs: dict[str, dict] = {}
jobs_lock = threading.Lock()


# ══════════════════════════════════════════════════════════════
#  PDF TRANSFORMATIONS
# ══════════════════════════════════════════════════════════════

def pdf_to_images(pdf_bytes: bytes, dpi: int = 150):
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    images = []
    mat = fitz.Matrix(dpi / 72, dpi / 72)
    for page in doc:
        pix = page.get_pixmap(matrix=mat, alpha=False)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        images.append(img)
    doc.close()
    return images


def images_to_pdf_bytes(images: list) -> bytes:
    buf = io.BytesIO()
    imgs = [img.convert("RGB") for img in images]
    imgs[0].save(buf, format="PDF", save_all=True, append_images=imgs[1:])
    return buf.getvalue()


FONT_CANDIDATES = [
    "arial.ttf",
    r"C:\Windows\Fonts\arial.ttf",
    r"C:\Windows\Fonts\segoeui.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
]


def load_font(font_size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for fp in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(fp, font_size)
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


def make_text_watermark_layer(w: int, h: int, text: str) -> Image.Image:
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
    return wm


def make_star_points(cx: int, cy: int, outer_radius: int, inner_radius: float) -> list[tuple[float, float]]:
    points = []
    for i in range(10):
        angle = math.radians(-90 + i * 36)
        radius = outer_radius if i % 2 == 0 else inner_radius
        points.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
    return points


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


def apply_pdf_watermark(pdf_bytes: bytes, text: str = "BẢN SAO") -> bytes:
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    for page in doc:
        rect = page.rect
        w, h = rect.width, rect.height
        pdf_add_text_watermark(page, text)

        diameter = max(110.0, min(w, h) * 0.24)
        cx = random.uniform(w * 0.32, w * 0.58)
        cy = random.uniform(h * 0.28, h * 0.54)
        pdf_add_selectable_stamp(page, fitz.Point(cx, cy), diameter, text)

    out = doc.tobytes(garbage=4, deflate=True)
    doc.close()
    return out


# ── Biến thể 1: 100 DPI ──────────────────────────────────────
def apply_100dpi(pdf_bytes: bytes) -> bytes:
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    images = []
    mat = fitz.Matrix(100 / 72, 100 / 72)
    for page in doc:
        pix = page.get_pixmap(matrix=mat, alpha=False)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        images.append(img)
    doc.close()
    return images_to_pdf_bytes(images)


# ── Biến thể 2: Nghiêng ───────────────────────────────────────
def apply_nghieng(pdf_bytes: bytes) -> bytes:
    images = pdf_to_images(pdf_bytes)
    result = []
    for img in images:
        angle = random.uniform(2.0, 8.0) * random.choice([-1, 1])
        result.append(img.rotate(angle, expand=False, fillcolor=(255, 255, 255)))
    return images_to_pdf_bytes(result)


# ── Biến thể 3: Chèn dầu ─────────────────────────────────────
def apply_chen_dau(pdf_bytes: bytes) -> bytes:
    images = pdf_to_images(pdf_bytes)
    result = []
    for img in images:
        w, h = img.size
        overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        for _ in range(random.randint(3, 7)):
            cx = random.randint(int(w * 0.1), int(w * 0.9))
            cy = random.randint(int(h * 0.15), int(h * 0.85))
            rx, ry = random.randint(20, 70), random.randint(15, 50)
            r, g = random.randint(90, 140), random.randint(70, 110)
            b, a = random.randint(10, 50), random.randint(80, 150)
            draw.ellipse([(cx-rx, cy-ry), (cx+rx, cy+ry)], fill=(r, g, b, a))
            draw.ellipse([(cx-rx//2+random.randint(-15,15),
                           cy-ry//2+random.randint(-10,10)),
                          (cx+rx//2, cy+ry//2)],
                         fill=(max(0,r-20), max(0,g-20), b, max(0,a-30)))
        overlay = overlay.filter(ImageFilter.GaussianBlur(radius=4))
        merged = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
        result.append(merged)
    return images_to_pdf_bytes(result)


# ── Biến thể 4: Ngược trang chẵn ─────────────────────────────
def apply_nguoc_trang(pdf_bytes: bytes) -> bytes:
    images = pdf_to_images(pdf_bytes)
    result = []
    for i, img in enumerate(images):
        if (i + 1) % 2 == 0:
            img = img.rotate(180)
        result.append(img)
    return images_to_pdf_bytes(result)


# ── Biến thể 5: Sọc ngang ─────────────────────────────────────
def apply_soc_ngang(pdf_bytes: bytes) -> bytes:
    images = pdf_to_images(pdf_bytes)
    result = []
    for img in images:
        w, h = img.size
        overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        for _ in range(random.randint(5, 15)):
            y = random.randint(int(h * 0.05), int(h * 0.95))
            t = random.randint(2, 8)
            a = random.randint(60, 180)
            s = random.randint(30, 100)
            draw.rectangle([(0, y), (w, y + t)], fill=(s, s, s, a))
        merged = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
        result.append(merged)
    return images_to_pdf_bytes(result)


# ── Biến thể 6: Watermark ─────────────────────────────────────
def apply_watermark(pdf_bytes: bytes, text: str = "BẢN SAO") -> bytes:
    return apply_pdf_watermark(pdf_bytes, text)


# ══════════════════════════════════════════════════════════════
#  VARIANT REGISTRY
# ══════════════════════════════════════════════════════════════
VARIANTS = [
    ("01_100dpi",      "100 DPI (mờ)",         apply_100dpi),
    ("02_nghieng",     "Bị nghiêng",            apply_nghieng),
    ("03_chen_dau",    "Chèn vết dầu",          apply_chen_dau),
    ("04_nguoc_trang", "Ngược trang 2,4,6,...", apply_nguoc_trang),
    ("05_soc_ngang",   "Sọc ngang",             apply_soc_ngang),
    ("06_watermark",   "Watermark",             apply_watermark),
]


# ══════════════════════════════════════════════════════════════
#  JOB PROCESSOR (chạy background thread)
# ══════════════════════════════════════════════════════════════
def run_job(job_id: str, files_data: list[tuple[str, bytes]]):
    """files_data: list of (original_filename, pdf_bytes)"""
    with jobs_lock:
        jobs[job_id]["status"] = "running"
        jobs[job_id]["total"]  = len(files_data) * len(VARIANTS)
        jobs[job_id]["done"]   = 0
        jobs[job_id]["log"]    = []

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for fname, pdf_bytes in files_data:
            stem = Path(fname).stem
            for var_key, var_label, var_fn in VARIANTS:
                try:
                    out_bytes = var_fn(pdf_bytes)
                    arc_name  = f"{stem}/{stem}__{var_key}.pdf"
                    zf.writestr(arc_name, out_bytes)
                    msg = f"✓  {stem}  →  {var_label}"
                except Exception as e:
                    msg = f"✗  {stem}  [{var_label}]  lỗi: {e}"

                with jobs_lock:
                    jobs[job_id]["done"] += 1
                    jobs[job_id]["log"].append(msg)

    zip_buf.seek(0)
    with jobs_lock:
        jobs[job_id]["status"]  = "done"
        jobs[job_id]["zip_data"] = zip_buf.read()


# ══════════════════════════════════════════════════════════════
#  ROUTES
# ══════════════════════════════════════════════════════════════
@app.route("/")
def index():
    return render_template_string(HTML_PAGE)


@app.route("/api/process", methods=["POST"])
def api_process():
    uploaded = request.files.getlist("files")
    if not uploaded:
        return jsonify({"error": "Chưa có file nào được upload"}), 400

    files_data = []
    for f in uploaded:
        if not f.filename.lower().endswith(".pdf"):
            return jsonify({"error": f"'{f.filename}' không phải PDF"}), 400
        files_data.append((f.filename, f.read()))

    job_id = str(uuid.uuid4())
    with jobs_lock:
        jobs[job_id] = {"status": "queued", "done": 0, "total": 0, "log": []}

    t = threading.Thread(target=run_job, args=(job_id, files_data), daemon=True)
    t.start()

    return jsonify({"job_id": job_id})


@app.route("/api/status/<job_id>")
def api_status(job_id):
    with jobs_lock:
        job = jobs.get(job_id)
    if not job:
        return jsonify({"error": "Job không tồn tại"}), 404

    pct = int(job["done"] / job["total"] * 100) if job["total"] else 0
    return jsonify({
        "status":   job["status"],
        "done":     job["done"],
        "total":    job["total"],
        "percent":  pct,
        "log":      job["log"][-30:],   # 30 dòng gần nhất
    })


@app.route("/api/download/<job_id>")
def api_download(job_id):
    with jobs_lock:
        job = jobs.get(job_id)
    if not job or job["status"] != "done":
        return jsonify({"error": "Job chưa hoàn thành"}), 400

    zip_bytes = job["zip_data"]
    return send_file(
        io.BytesIO(zip_bytes),
        mimetype="application/zip",
        as_attachment=True,
        download_name="pdf_dataset.zip",
    )


# ══════════════════════════════════════════════════════════════
#  HTML PAGE
# ══════════════════════════════════════════════════════════════
HTML_PAGE = r"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>PDF Dataset Generator</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap" rel="stylesheet">
<style>
  :root {
    --bg:       #0d0f14;
    --card:     #151820;
    --card2:    #1c1f2b;
    --border:   #2a2d3e;
    --accent:   #6366f1;
    --accent2:  #818cf8;
    --success:  #22c55e;
    --danger:   #ef4444;
    --warn:     #f59e0b;
    --text:     #e2e8f0;
    --muted:    #64748b;
    --radius:   14px;
  }
  *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: 'Inter', sans-serif;
    background: var(--bg);
    color: var(--text);
    min-height: 100vh;
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 40px 20px 80px;
  }

  /* ── Header ───────────────────────────────────────────────── */
  .header {
    text-align: center;
    margin-bottom: 40px;
  }
  .header .badge {
    display: inline-block;
    background: linear-gradient(135deg, #6366f1 0%, #8b5cf6 100%);
    color: #fff;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 2px;
    text-transform: uppercase;
    padding: 4px 14px;
    border-radius: 20px;
    margin-bottom: 16px;
  }
  .header h1 {
    font-size: clamp(24px, 5vw, 40px);
    font-weight: 700;
    background: linear-gradient(135deg, #e2e8f0 0%, #818cf8 100%);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    background-clip: text;
    margin-bottom: 10px;
  }
  .header p { color: var(--muted); font-size: 15px; }

  /* ── Main card ────────────────────────────────────────────── */
  .card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 32px;
    width: 100%;
    max-width: 760px;
    margin-bottom: 20px;
  }
  .card-title {
    font-size: 13px;
    font-weight: 600;
    letter-spacing: 1px;
    text-transform: uppercase;
    color: var(--muted);
    margin-bottom: 20px;
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .card-title::before {
    content: '';
    display: inline-block;
    width: 3px; height: 14px;
    background: var(--accent);
    border-radius: 2px;
  }

  /* ── Drop zone ────────────────────────────────────────────── */
  #drop-zone {
    border: 2px dashed var(--border);
    border-radius: 12px;
    padding: 48px 24px;
    text-align: center;
    cursor: pointer;
    transition: all .25s;
    background: var(--card2);
    position: relative;
  }
  #drop-zone.hover {
    border-color: var(--accent);
    background: rgba(99,102,241,.08);
  }
  #drop-zone .icon {
    font-size: 48px;
    margin-bottom: 12px;
    line-height: 1;
  }
  #drop-zone h3 { font-size: 17px; font-weight: 600; margin-bottom: 6px; }
  #drop-zone p  { color: var(--muted); font-size: 14px; }
  #drop-zone .browse {
    display: inline-block;
    margin-top: 16px;
    padding: 8px 22px;
    background: var(--accent);
    color: #fff;
    border-radius: 8px;
    font-size: 14px;
    font-weight: 500;
    cursor: pointer;
    transition: background .2s, transform .15s;
  }
  #drop-zone .browse:hover { background: var(--accent2); transform: translateY(-1px); }
  #file-input { display: none; }

  /* ── File list ────────────────────────────────────────────── */
  #file-list { margin-top: 20px; display: flex; flex-direction: column; gap: 10px; }
  .file-item {
    display: flex;
    align-items: center;
    gap: 12px;
    background: var(--card2);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 12px 16px;
    animation: slideIn .2s ease;
  }
  @keyframes slideIn {
    from { opacity: 0; transform: translateY(-8px); }
    to   { opacity: 1; transform: translateY(0); }
  }
  .file-item .file-icon { font-size: 22px; flex-shrink: 0; }
  .file-item .file-info { flex: 1; overflow: hidden; }
  .file-item .file-name {
    font-size: 14px; font-weight: 500;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }
  .file-item .file-size { font-size: 12px; color: var(--muted); margin-top: 2px; }
  .file-item .remove-btn {
    background: none; border: none; color: var(--muted);
    cursor: pointer; font-size: 18px; padding: 4px 6px;
    border-radius: 6px; transition: color .15s, background .15s;
    flex-shrink: 0;
  }
  .file-item .remove-btn:hover { color: var(--danger); background: rgba(239,68,68,.1); }

  /* ── Variant badges ───────────────────────────────────────── */
  .variants-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
    gap: 10px;
  }
  .variant-chip {
    display: flex;
    align-items: center;
    gap: 10px;
    background: var(--card2);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 12px 14px;
    font-size: 13px;
  }
  .variant-chip .num {
    font-size: 11px; font-weight: 700;
    background: rgba(99,102,241,.2);
    color: var(--accent2);
    border-radius: 6px;
    padding: 2px 8px;
    flex-shrink: 0;
  }

  /* ── Action button ────────────────────────────────────────── */
  #process-btn {
    width: 100%;
    padding: 16px;
    background: linear-gradient(135deg, #6366f1, #8b5cf6);
    color: #fff;
    border: none;
    border-radius: 12px;
    font-size: 16px;
    font-weight: 600;
    cursor: pointer;
    transition: opacity .2s, transform .15s, box-shadow .2s;
    box-shadow: 0 4px 24px rgba(99,102,241,.35);
    margin-top: 24px;
    letter-spacing: .3px;
  }
  #process-btn:hover:not(:disabled) {
    opacity: .9; transform: translateY(-2px);
    box-shadow: 0 8px 32px rgba(99,102,241,.5);
  }
  #process-btn:disabled { opacity: .4; cursor: not-allowed; transform: none; }

  /* ── Progress ─────────────────────────────────────────────── */
  #progress-section { display: none; }
  .progress-header {
    display: flex; align-items: center; justify-content: space-between;
    margin-bottom: 12px;
  }
  .progress-label { font-size: 14px; font-weight: 500; }
  .progress-pct   { font-size: 14px; color: var(--accent2); font-weight: 600; }
  .progress-bar-wrap {
    background: var(--card2);
    border-radius: 99px;
    height: 10px;
    overflow: hidden;
    border: 1px solid var(--border);
  }
  .progress-bar-fill {
    height: 100%;
    background: linear-gradient(90deg, #6366f1, #8b5cf6);
    border-radius: 99px;
    transition: width .4s ease;
    width: 0%;
    box-shadow: 0 0 10px rgba(99,102,241,.6);
  }
  .progress-stats {
    display: flex; gap: 20px;
    margin-top: 10px; font-size: 13px; color: var(--muted);
  }
  #log-box {
    background: #0a0c10;
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 16px;
    height: 200px;
    overflow-y: auto;
    font-family: monospace;
    font-size: 12.5px;
    margin-top: 16px;
    line-height: 1.7;
  }
  #log-box .log-ok   { color: #22c55e; }
  #log-box .log-err  { color: #ef4444; }

  /* ── Download section ─────────────────────────────────────── */
  #download-section { display: none; }
  .download-card {
    background: linear-gradient(135deg, rgba(99,102,241,.15), rgba(139,92,246,.1));
    border: 1px solid rgba(99,102,241,.4);
    border-radius: 14px;
    padding: 28px;
    text-align: center;
  }
  .download-card .check { font-size: 48px; margin-bottom: 12px; }
  .download-card h3 { font-size: 20px; font-weight: 700; margin-bottom: 6px; }
  .download-card p  { color: var(--muted); font-size: 14px; margin-bottom: 24px; }
  #download-btn {
    display: inline-flex; align-items: center; gap: 10px;
    padding: 14px 36px;
    background: linear-gradient(135deg, #22c55e, #16a34a);
    color: #fff; border: none; border-radius: 10px;
    font-size: 15px; font-weight: 600; cursor: pointer;
    transition: transform .15s, box-shadow .2s;
    box-shadow: 0 4px 20px rgba(34,197,94,.3);
    text-decoration: none;
  }
  #download-btn:hover { transform: translateY(-2px); box-shadow: 0 8px 28px rgba(34,197,94,.4); }
  #new-btn {
    display: inline-block; margin-top: 14px;
    color: var(--muted); font-size: 13px; cursor: pointer;
    text-decoration: underline; background: none; border: none;
    transition: color .15s;
  }
  #new-btn:hover { color: var(--text); }

  /* ── Scrollbar ────────────────────────────────────────────── */
  ::-webkit-scrollbar { width: 6px; }
  ::-webkit-scrollbar-track { background: transparent; }
  ::-webkit-scrollbar-thumb { background: var(--border); border-radius: 3px; }
</style>
</head>
<body>

<!-- Header -->
<div class="header">
  <div class="badge">IDP Tool</div>
  <h1>PDF Dataset Generator</h1>
  <p>Upload PDF → tự động tạo 6 biến thể lỗi scan → tải về ZIP</p>
</div>

<!-- Upload Card -->
<div class="card" id="upload-section">
  <div class="card-title">Chọn file PDF</div>

  <div id="drop-zone">
    <div class="icon">📄</div>
    <h3>Kéo thả file vào đây</h3>
    <p>Hoặc bấm nút bên dưới để chọn file<br>
       <small style="color:#475569">Hỗ trợ nhiều file cùng lúc • Chỉ nhận file .pdf</small>
    </p>
    <label class="browse" for="file-input">Chọn file PDF</label>
    <input type="file" id="file-input" multiple accept=".pdf">
  </div>

  <div id="file-list"></div>

  <button id="process-btn" disabled onclick="startProcess()">
    ⚡  Bắt đầu xử lý
  </button>
</div>

<!-- Variant info -->
<div class="card">
  <div class="card-title">6 biến thể sẽ được tạo</div>
  <div class="variants-grid">
    <div class="variant-chip"><span class="num">01</span>100 DPI — ảnh mờ</div>
    <div class="variant-chip"><span class="num">02</span>Bị nghiêng 2°–8°</div>
    <div class="variant-chip"><span class="num">03</span>Chèn vết dầu/bẩn</div>
    <div class="variant-chip"><span class="num">04</span>Ngược trang 2,4,6,…</div>
    <div class="variant-chip"><span class="num">05</span>Sọc ngang</div>
    <div class="variant-chip"><span class="num">06</span>Watermark "BẢN SAO"</div>
  </div>
</div>

<!-- Progress Card -->
<div class="card" id="progress-section">
  <div class="card-title">Đang xử lý…</div>
  <div class="progress-header">
    <span class="progress-label" id="progress-label">Chuẩn bị…</span>
    <span class="progress-pct" id="progress-pct">0%</span>
  </div>
  <div class="progress-bar-wrap">
    <div class="progress-bar-fill" id="progress-bar"></div>
  </div>
  <div class="progress-stats">
    <span id="progress-count">0 / 0 biến thể</span>
  </div>
  <div id="log-box"></div>
</div>

<!-- Download Card -->
<div class="card" id="download-section">
  <div class="download-card">
    <div class="check">✅</div>
    <h3>Xử lý hoàn tất!</h3>
    <p id="download-summary">Tất cả biến thể đã được tạo thành công.</p>
    <a id="download-btn">⬇️  Tải về ZIP</a>
    <br>
    <button class="new-btn" id="new-btn" onclick="resetApp()">← Xử lý file mới</button>
  </div>
</div>

<script>
// ─── State ────────────────────────────────────────────────────
let selectedFiles = [];
let currentJobId  = null;
let pollTimer     = null;
let logOffset     = 0;

// ─── Drop zone ────────────────────────────────────────────────
const dropZone  = document.getElementById('drop-zone');
const fileInput = document.getElementById('file-input');

dropZone.addEventListener('dragover', e => { e.preventDefault(); dropZone.classList.add('hover'); });
dropZone.addEventListener('dragleave', ()  => dropZone.classList.remove('hover'));
dropZone.addEventListener('drop', e => {
  e.preventDefault(); dropZone.classList.remove('hover');
  addFiles([...e.dataTransfer.files]);
});
fileInput.addEventListener('change', () => { addFiles([...fileInput.files]); fileInput.value=''; });

function addFiles(files) {
  const pdfs = files.filter(f => f.name.toLowerCase().endsWith('.pdf'));
  if (pdfs.length < files.length) alert(`Bỏ qua ${files.length - pdfs.length} file không phải PDF.`);
  pdfs.forEach(f => {
    if (!selectedFiles.find(x => x.name === f.name && x.size === f.size))
      selectedFiles.push(f);
  });
  renderFileList();
}

function removeFile(idx) {
  selectedFiles.splice(idx, 1);
  renderFileList();
}

function fmtSize(bytes) {
  if (bytes < 1024)       return bytes + ' B';
  if (bytes < 1048576)    return (bytes/1024).toFixed(1) + ' KB';
  return (bytes/1048576).toFixed(1) + ' MB';
}

function renderFileList() {
  const list = document.getElementById('file-list');
  const btn  = document.getElementById('process-btn');
  list.innerHTML = '';
  selectedFiles.forEach((f, i) => {
    list.innerHTML += `
      <div class="file-item">
        <span class="file-icon">📋</span>
        <div class="file-info">
          <div class="file-name">${f.name}</div>
          <div class="file-size">${fmtSize(f.size)}</div>
        </div>
        <button class="remove-btn" onclick="removeFile(${i})" title="Xoá">✕</button>
      </div>`;
  });
  btn.disabled = selectedFiles.length === 0;
  btn.textContent = selectedFiles.length
    ? `⚡  Xử lý ${selectedFiles.length} file  →  ${selectedFiles.length * 6} biến thể`
    : '⚡  Bắt đầu xử lý';
}

// ─── Process ──────────────────────────────────────────────────
async function startProcess() {
  if (!selectedFiles.length) return;

  document.getElementById('process-btn').disabled = true;
  document.getElementById('progress-section').style.display = 'block';
  document.getElementById('download-section').style.display = 'none';
  document.getElementById('log-box').innerHTML = '';
  logOffset = 0;

  const formData = new FormData();
  selectedFiles.forEach(f => formData.append('files', f));

  let res, data;
  try {
    res  = await fetch('/api/process', { method: 'POST', body: formData });
    data = await res.json();
  } catch (err) {
    alert('Lỗi kết nối: ' + err); return;
  }
  if (data.error) { alert(data.error); return; }

  currentJobId = data.job_id;
  pollTimer    = setInterval(pollStatus, 800);
}

async function pollStatus() {
  if (!currentJobId) return;
  let data;
  try {
    const res = await fetch(`/api/status/${currentJobId}`);
    data = await res.json();
  } catch { return; }

  // Progress bar
  const pct = data.percent || 0;
  document.getElementById('progress-bar').style.width = pct + '%';
  document.getElementById('progress-pct').textContent  = pct + '%';
  document.getElementById('progress-count').textContent = `${data.done} / ${data.total} biến thể`;
  document.getElementById('progress-label').textContent =
    data.status === 'done' ? 'Hoàn tất!' : 'Đang xử lý…';

  // Log
  const logBox = document.getElementById('log-box');
  const newLines = data.log.slice(logOffset);
  if (newLines.length) {
    newLines.forEach(line => {
      const div = document.createElement('div');
      div.className = line.startsWith('✓') ? 'log-ok' : 'log-err';
      div.textContent = line;
      logBox.appendChild(div);
    });
    logOffset = data.log.length;
    logBox.scrollTop = logBox.scrollHeight;
  }

  if (data.status === 'done') {
    clearInterval(pollTimer);
    showDownload(data.done, data.total);
  }
}

function showDownload(done, total) {
  document.getElementById('download-section').style.display = 'block';
  document.getElementById('download-summary').textContent =
    `Đã tạo ${done} biến thể từ ${selectedFiles.length} file gốc.`;
  const btn = document.getElementById('download-btn');
  btn.href = `/api/download/${currentJobId}`;
  btn.setAttribute('download', 'pdf_dataset.zip');
  btn.scrollIntoView({ behavior: 'smooth', block: 'center' });
}

function resetApp() {
  currentJobId = null;
  selectedFiles = [];
  logOffset     = 0;
  if (pollTimer) clearInterval(pollTimer);
  renderFileList();
  document.getElementById('progress-section').style.display = 'none';
  document.getElementById('download-section').style.display = 'none';
  document.getElementById('process-btn').disabled = true;
  window.scrollTo({ top: 0, behavior: 'smooth' });
}
</script>
</body>
</html>
"""

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    print("=" * 55)
    print("  PDF Dataset Generator — Web App")
    print(f"  Mở trình duyệt: http://localhost:{port}")
    print("=" * 55)
    app.run(debug=False, host="0.0.0.0", port=port, threaded=True)
