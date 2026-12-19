import os
import csv
import json
import time
import requests
from datetime import datetime, timezone, timedelta

# ================= KONFIGURASI =================
QUEUE_FILE = "content_queue.csv"
LOG_FILE = "posted_log.json"
GRAPH_API_VERSION = "v27.0"
BASE_URL = f"https://graph.facebook.com/{GRAPH_API_VERSION}"

# Environment Variables (dari GitHub Secrets atau .env lokal)
IG_USER_ID = os.getenv("IG_USER_ID", "").strip()
IG_ACCESS_TOKEN = os.getenv("IG_ACCESS_TOKEN", "").strip()
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GITHUB_RAW_BASE_URL = os.getenv("GITHUB_RAW_BASE_URL", "").rstrip("/")
# Contoh GITHUB_RAW_BASE_URL:
# https://raw.githubusercontent.com/shirothecat-tech/snackcorner-auto-ig/main/assets/processed

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

DRY_RUN = os.getenv("DRY_RUN", "false").lower() == "true"
WIB = timezone(timedelta(hours=7))


# ================= HELPER FUNCTIONS =================
def send_telegram(message: str):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": message,
        "parse_mode": "HTML"
    }
    try:
        requests.post(url, json=payload, timeout=15)
    except Exception as e:
        print(f"[WARN] Gagal kirim Telegram: {e}")


def load_posted_log() -> list:
    if not os.path.exists(LOG_FILE):
        return []
    with open(LOG_FILE, "r", encoding="utf-8") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError:
            return []


def save_posted_log(log_data: list):
    with open(LOG_FILE, "w", encoding="utf-8") as f:
        json.dump(log_data, f, indent=2, ensure_ascii=False)


def get_next_post(posted_ids: set):
    if not os.path.exists(QUEUE_FILE):
        raise FileNotFoundError(f"File {QUEUE_FILE} tidak ditemukan.")

    with open(QUEUE_FILE, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            post_id = row.get("id", "").strip()
            if post_id and post_id not in posted_ids:
                return row
    return None


def verify_image_url(url: str) -> bool:
    try:
        resp = requests.head(url, timeout=15, allow_redirects=True)
        return resp.status_code == 200
    except Exception:
        return False


# ================= LLM COPYWRITER (GROQ) =================
def generate_caption(produk: str, pilar: str, konteks: str) -> str:
    if not GROQ_API_KEY:
        raise ValueError("GROQ_API_KEY belum diset.")

    prompt = f"""
Kamu adalah content creator kuliner autentik untuk akun Instagram bisnis jajan pasar & kue tradisional modern di Bogor (Snack Corner Indonesia).

Buatkan caption Instagram yang hangat, akrab, mudah dibaca, dan memancing interaksi berdasarkan data ini:
- Produk: {produk}
- Pilar konten: {pilar}
- Konteks dapur / fakta produk: {konteks}

ATURAN WAJIB:
1. Baris pertama HARUS berupa Hook yang kuat & bikin orang berhenti scroll.
2. Paragraf pendek-pendek (1-2 kalimat per paragraf) agar nyaman dibaca di HP.
3. JANGAN menulis resep dengan takaran lengkap (gram/sendok). Ceritakan filosofi bahan, teknik umum, atau suasana dapur/pengiriman subuh saja.
4. DILARANG menambahkan ajakan jualan, link Shopee, diskon, harga, atau nomor WhatsApp.
5. Akhiri dengan 1 pertanyaan ringan pemancing komentar (contoh: tim X vs tim Y, atau kebiasaan ngemil di kantor/arisan).
6. Tambahkan 5-8 hashtag lokal & relevan di baris paling bawah (contoh: #jajanpasarbogor #kuebasahbogor #kuetradisional #ceritadapur #snackcorner).
7. Jangan mengarang fakta hotel atau promo yang tidak tertulis di konteks.
8. Langsung tulis caption-nya tanpa kalimat pengantar apa pun.
""".strip()

    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": "openai/gpt-oss-120b",
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.7,
        "max_tokens": 1000
    }

    resp = requests.post(url, headers=headers, json=payload, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    return data["choices"][0]["message"]["content"].strip()


# ================= INSTAGRAM GRAPH API =================
def publish_single_image(image_url: str, caption: str) -> str:
    # 1. Buat media container
    create_url = f"{BASE_URL}/{IG_USER_ID}/media"
    res = requests.post(create_url, data={
        "image_url": image_url,
        "caption": caption,
        "access_token": IG_ACCESS_TOKEN
    }, timeout=30)
    res_data = res.json()
    if "id" not in res_data:
        raise RuntimeError(f"Gagal buat container single image: {res_data}")
    creation_id = res_data["id"]

    # Beri jeda singkat agar server Meta selesai mengambil gambar
    time.sleep(5)

    # 2. Publish media
    pub_url = f"{BASE_URL}/{IG_USER_ID}/media_publish"
    pub_res = requests.post(pub_url, data={
        "creation_id": creation_id,
        "access_token": IG_ACCESS_TOKEN
    }, timeout=30)
    pub_data = pub_res.json()
    if "id" not in pub_data:
        raise RuntimeError(f"Gagal publish single image: {pub_data}")
    return pub_data["id"]


def publish_carousel(image_urls: list, caption: str) -> str:
    # 1. Buat child container untuk setiap slide
    children_ids = []
    for idx, img_url in enumerate(image_urls, start=1):
        create_url = f"{BASE_URL}/{IG_USER_ID}/media"
        res = requests.post(create_url, data={
            "image_url": img_url,
            "is_carousel_item": "true",
            "access_token": IG_ACCESS_TOKEN
        }, timeout=30)
        res_data = res.json()
        if "id" not in res_data:
            raise RuntimeError(f"Gagal buat child container slide {idx}: {res_data}")
        children_ids.append(res_data["id"])
        time.sleep(2)

    # 2. Buat parent carousel container
    parent_url = f"{BASE_URL}/{IG_USER_ID}/media"
    parent_res = requests.post(parent_url, data={
        "media_type": "CAROUSEL",
        "children": ",".join(children_ids),
        "caption": caption,
        "access_token": IG_ACCESS_TOKEN
    }, timeout=30)
    parent_data = parent_res.json()
    if "id" not in parent_data:
        raise RuntimeError(f"Gagal buat parent carousel container: {parent_data}")
    creation_id = parent_data["id"]

    time.sleep(6)

    # 3. Publish carousel
    pub_url = f"{BASE_URL}/{IG_USER_ID}/media_publish"
    pub_res = requests.post(pub_url, data={
        "creation_id": creation_id,
        "access_token": IG_ACCESS_TOKEN
    }, timeout=30)
    pub_data = pub_res.json()
    if "id" not in pub_data:
        raise RuntimeError(f"Gagal publish carousel: {pub_data}")
    return pub_data["id"]


# ================= MAIN =================
def main():
    print(f"[{datetime.now(WIB).strftime('%Y-%m-%d %H:%M WIB')}] Memulai auto_ig_corner.py...")
    posted_log = load_posted_log()
    posted_ids = {item["id"] for item in posted_log}

    next_post = get_next_post(posted_ids)
    if not next_post:
        msg = "ℹ️ <b>Snack Corner IG:</b> Semua konten di <code>content_queue.csv</code> sudah tayang. Saatnya tambah stok baru!"
        print(msg)
        send_telegram(msg)
        return

    post_id = next_post["id"].strip()
    produk = next_post["produk"].strip()
    pilar = next_post["pilar"].strip()
    konteks = next_post["konteks_singkat"].strip()
    raw_images = [img.strip() for img in next_post["images"].split(";") if img.strip()]

    if not raw_images:
        raise ValueError(f"Kolom images kosong untuk post_id={post_id}")

    image_urls = [f"{GITHUB_RAW_BASE_URL}/{img_name}" for img_name in raw_images]

    print(f"-> Target posting: {post_id} | {produk} ({len(image_urls)} foto)")
    for u in image_urls:
        print(f"   URL: {u}")

    # Validasi URL hanya jika bukan dry-run tanpa base url
    if not DRY_RUN:
        if not IG_USER_ID or not IG_ACCESS_TOKEN or not GITHUB_RAW_BASE_URL:
            raise ValueError("IG_USER_ID, IG_ACCESS_TOKEN, atau GITHUB_RAW_BASE_URL belum lengkap!")
        for u in image_urls:
            if not verify_image_url(u):
                raise RuntimeError(f"URL gambar tidak bisa diakses publik (bukan 200 OK): {u}")

    caption = generate_caption(produk, pilar, konteks)
    print("\n--- HASIL CAPTION ---")
    print(caption)
    print("---------------------\n")

    if DRY_RUN:
        print("[DRY_RUN] Mode uji coba aktif. Tidak memposting ke Instagram.")
        return

    if len(image_urls) == 1:
        media_id = publish_single_image(image_urls[0], caption)
        post_type = "Single Image"
    else:
        media_id = publish_carousel(image_urls, caption)
        post_type = f"Carousel ({len(image_urls)} slide)"

    posted_log.append({
        "id": post_id,
        "produk": produk,
        "pilar": pilar,
        "type": post_type,
        "media_id": media_id,
        "posted_at_wib": datetime.now(WIB).strftime("%Y-%m-%d %H:%M:%S WIB")
    })
    save_posted_log(posted_log)

    success_msg = (
        f"✅ <b>Snack Corner IG Tayang!</b>\n"
        f"• <b>ID:</b> <code>{post_id}</code>\n"
        f"• <b>Produk:</b> {produk}\n"
        f"• <b>Format:</b> {post_type}\n"
        f"• <b>Media ID:</b> <code>{media_id}</code>"
    )
    print(success_msg)
    send_telegram(success_msg)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        err_msg = f"❌ <b>Snack Corner IG Error:</b>\n<code>{e}</code>"
        print(err_msg)
        send_telegram(err_msg)
        raise
