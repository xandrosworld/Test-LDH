# PDF Dataset Generator

Script tự động tạo **6 biến thể lỗi scan** cho mỗi file PDF gốc, phục vụ việc xây dựng bộ tài liệu huấn luyện IDP.

---

## Cài đặt (chỉ cần làm 1 lần)

```bash
pip install PyMuPDF Pillow
```

---

## Cách dùng

### Bước 1 — Mở file `generate_dataset.py`, sửa phần CẤU HÌNH

```python
# Thư mục gốc chứa các folder tài liệu
SRC_ROOT = Path(r"C:\đường\dẫn\đến\thư\mục\gốc")

# Thư mục output
DST_ROOT = Path(r"C:\đường\dẫn\đến\output")

# Các loại tài liệu cần xử lý → số file tối đa mỗi loại
FOLDER_QUOTA = {
    "BCTC 200":                     5,
    "ĐKKD":                        10,
    "Đăng ký phương tiện vận tải": 10,
    "GCN QSDD":                    10,
    # Thêm loại mới vào đây:
    # "Chứng nhận góp vốn":         8,
    # "Sổ cổ đông":                 8,
}
```

> **Lưu ý:** Tên folder trong `FOLDER_QUOTA` phải **khớp chính xác** với tên folder trong `SRC_ROOT`.

### Bước 2 — Chạy script

```bash
python generate_dataset.py
```

---

## Cấu trúc output

```
HS_Dataset/
├── BCTC 200/
│   ├── 01_100dpi/          ← 5 file
│   ├── 02_nghieng/         ← 5 file
│   ├── 03_chen_dau/        ← 5 file
│   ├── 04_nguoc_trang/     ← 5 file
│   ├── 05_soc_ngang/       ← 5 file
│   └── 06_watermark/       ← 5 file  →  tổng 30 file
├── ĐKKD/
│   └── ...                           →  tổng 60 file
└── ...
```

---

## 6 Biến thể

| # | Tên folder | Mô tả |
|---|-----------|-------|
| 1 | `01_100dpi` | Render lại ở 100 DPI — ảnh mờ, độ phân giải thấp |
| 2 | `02_nghieng` | Xoay mỗi trang 2°–8° ngẫu nhiên — giả đặt lệch khi scan |
| 3 | `03_chen_dau` | Thêm 3–7 vết dầu/bẩn nâu vàng — giả tài liệu bị bẩn |
| 4 | `04_nguoc_trang` | Xoay 180° trang 2, 4, 6,... — giả scan nhầm mặt giấy |
| 5 | `05_soc_ngang` | Thêm 5–15 sọc ngang xám — giả lỗi đầu đọc scan |
| 6 | `06_watermark` | In chữ "BẢN SAO" đỏ chéo 45° — watermark bán trong suốt |

---

## Xử lý số lượng file

| Tình huống | Hành động |
|------------|-----------|
| Folder có **ít hơn** quota | Lấy **hết** tất cả file |
| Folder có **đúng** quota | Lấy hết |
| Folder có **nhiều hơn** quota | Chọn **ngẫu nhiên** đủ quota |

---

## Tùy chỉnh nâng cao

- **Đổi chữ watermark:** Sửa `WATERMARK_TEXT = "BẢN SAO"` thành text mong muốn.
- **Cố định kết quả random:** Giữ nguyên `RANDOM_SEED = 42` (hoặc đổi số khác).
- **Thêm loại tài liệu mới:** Chỉ cần thêm 1 dòng vào `FOLDER_QUOTA`, không cần sửa code khác.
