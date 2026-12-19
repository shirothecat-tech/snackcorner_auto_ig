import os
import csv
from PIL import Image, ImageEnhance, ImageFilter

RAW_DIR = "assets/raw"
PROCESSED_DIR = "assets/processed"
QUEUE_FILE = "content_queue.csv"


def enhance_food_photo(img: Image.Image) -> Image.Image:
    """Optimasi ringan pencahayaan, warna, dan ketajaman tanpa memotong foto."""
    img = ImageEnhance.Brightness(img).enhance(1.07)
    img = ImageEnhance.Contrast(img).enhance(1.12)
    img = ImageEnhance.Color(img).enhance(1.18)
    img = img.filter(ImageFilter.UnsharpMask(radius=1.5, percent=120, threshold=3))
    return img


def process_all():
    os.makedirs(PROCESSED_DIR, exist_ok=True)

    with open(QUEUE_FILE, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            raw_images = [img.strip() for img in row["images"].split(";") if img.strip()]

            for img_name in raw_images:
                raw_path = os.path.join(RAW_DIR, img_name)
                proc_path = os.path.join(PROCESSED_DIR, img_name)

                if not os.path.exists(raw_path):
                    print(f"[SKIP] File belum ada: {raw_path}")
                    continue

                with Image.open(raw_path) as img:
                    img = img.convert("RGB")
                    # Resize maksimal lebar 1080px saja (proporsional, tanpa crop)
                    if img.width > 1080:
                        ratio = 1080 / img.width
                        new_height = int(img.height * ratio)
                        img = img.resize((1080, new_height), Image.Resampling.LANCZOS)

                    img = enhance_food_photo(img)
                    img.save(proc_path, format="JPEG", quality=92, optimize=True)
                    print(f"[OK] Berhasil di-enhance -> {proc_path}")


if __name__ == "__main__":
    process_all()
