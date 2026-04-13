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
import random
from pathlib import Path

import fitz                                          # PyMuPDF — đọc/render PDF
from PIL import Image, ImageDraw, ImageFont, ImageFilter  # xử lý ảnh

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
    """Tạo layer watermark chữ nghiêng 45°, lặp khắp trang."""
    wm   = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(wm)

    font_size = max(40, w // 8)
    font = None
    for font_path in ["arial.ttf", r"C:\Windows\Fonts\arial.ttf",
                      r"C:\Windows\Fonts\segoeui.ttf"]:
        try:
            font = ImageFont.truetype(font_path, font_size)
            break
        except Exception:
            continue
    if font is None:
        font = ImageFont.load_default()

    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]

    # vẽ text vào canvas phụ rồi xoay
    txt_img = Image.new("RGBA", (tw + 20, th + 20), (0, 0, 0, 0))
    ImageDraw.Draw(txt_img).text((10, 10), text, font=font, fill=(180, 0, 0, 120))
    txt_img = txt_img.rotate(45, expand=True)

    tw2, th2 = txt_img.size
    for y in range(-th2, h + th2, th2 + 60):
        for x in range(-tw2, w + tw2, tw2 + 60):
            wm.paste(txt_img, (x, y), txt_img)
    return wm


def variant_watermark(pdf_path: Path, out_path: Path):
    """
    In chữ watermark (mặc định 'BẢN SAO') màu đỏ bán trong suốt,
    nghiêng 45°, lặp khắp trang.
    """
    images = pdf_to_images(pdf_path)
    result = []
    for img in images:
        w, h      = img.size
        wm_layer  = _make_watermark_layer(w, h, WATERMARK_TEXT)
        merged    = Image.alpha_composite(img.convert("RGBA"), wm_layer).convert("RGB")
        result.append(merged)
    save_pdf(result, out_path)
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
