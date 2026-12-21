import csv
import json
import os
import time
import requests

# --- KONFIGURASI ---
IG_USER_ID = os.environ.get("IG_USER_ID", "").strip()
IG_ACCESS_TOKEN = os.environ.get("IG_ACCESS_TOKEN", "").strip()
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()

GITHUB_REPO = os.environ.get("GITHUB_REPO", "shirothecat-tech/snackcorner_auto_ig").strip()
GITHUB_BRANCH = os.environ.get("GITHUB_BRANCH", "main").strip()

BASE_URL = "https://graph.facebook.com/v21.0"
QUEUE_FILE = "content_queue.csv"
POSTED_LOG = "posted_log.json"
REELS_DIR = "assets/reels"

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = "llama-3.1-8b-instant"


def load_posted_log() -> set:
    if not os.path.isfile(POSTED_LOG):
        return set()
    try:
        with open(POSTED_LOG, "r", encoding="utf-8") as f:
            data = json.load(f)
            return set(data if isinstance(data, list) else [])
    except Exception:
        return set()


def save_posted_log(posted_ids: set):
    with open(POSTED_LOG, "w", encoding="utf-8") as f:
        json.dump(sorted(list(posted_ids)), f, indent=2, ensure_ascii=False)


def generate_caption(product_name: str, hook: str, base_note: str) -> str:
    if not GROQ_API_KEY:
        print("-> [INFO] GROQ_API_KEY kosong, memakai caption fallback.")
        fallback = hook or f"Sajian hangat dari {product_name} untuk menemani waktu santai Anda."
        return f"{fallback}\n\n#jajanthecorner #snackcorner #kuebasah #cemilanenak #bogor"

    prompt = (
        f"Buat caption Instagram Reels singkat dan hangat untuk akun @jajan.thecorner "
        f"(catering kue tradisional & baked goods estetik).\n"
        f"Nama produk/ID: {product_name}\n"
        f"Hook di layar video: {hook}\n"
        f"Catatan tambahan: {base_note}\n\n"
        f"Aturan:\n"
        f"- Awali dengan 1 kalimat pembuka (hook) yang menggugah selera.\n"
        f"- Lanjutkan 2-3 kalimat storytelling ringan (seperti teman ngobrol).\n"
        f"- Tutup dengan 1 pertanyaan santai untuk memancing komentar.\n"
        f"- Tambahkan 5-7 hashtag relevan di paling bawah.\n"
        f"- Langsung tulis caption saja tanpa kata pengantar."
    )

    try:
        res = requests.post(
            GROQ_URL,
            headers={
                "Authorization": f"Bearer {GROQ_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": GROQ_MODEL,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.7,
                "max_tokens": 350,
            },
            timeout=30,
        )
        res.raise_for_status()
        caption = res.json()["choices"][0]["message"]["content"].strip()
        return caption
    except Exception as e:
        print(f"-> [WARN] Gagal panggil Groq ({e}), pakai caption fallback.")
        fallback = hook or f"Sajian hangat dari {product_name} untuk menemani waktu santai Anda."
        return f"{fallback}\n\n#jajanthecorner #snackcorner #kuebasah #cemilanenak #bogor"


def build_raw_video_url(post_id: str) -> str:
    return f"https://raw.githubusercontent.com/{GITHUB_REPO}/{GITHUB_BRANCH}/{REELS_DIR}/{post_id}.mp4"


def publish_reel(video_url: str, caption: str) -> str:
    # 1. Buat container REELS
    create_url = f"{BASE_URL}/{IG_USER_ID}/media"
    print(f"-> Membuat container REELS dari: {video_url}")
    res = requests.post(
        create_url,
        data={
            "media_type": "REELS",
            "video_url": video_url,
            "caption": caption,
            "share_to_feed": "true",
            "access_token": IG_ACCESS_TOKEN,
        },
        timeout=30,
    )
    res_data = res.json()
    if "id" not in res_data:
        raise RuntimeError(f"Gagal buat container REELS: {res_data}")
    creation_id = res_data["id"]
    print(f"   Container ID: {creation_id}")

    # 2. Tunggu server Meta selesai memproses video
    status_url = f"{BASE_URL}/{creation_id}"
    for attempt in range(24):  # maksimal ~2 menit
        time.sleep(5)
        st = requests.get(
            status_url,
            params={"fields": "status_code", "access_token": IG_ACCESS_TOKEN},
            timeout=15,
        ).json()
        code = st.get("status_code")
        print(f"   [{attempt+1}] Status proses Meta: {code}")
        if code == "FINISHED":
            break
        if code == "ERROR":
            raise RuntimeError(f"Meta gagal memproses video Reels: {st}")
    else:
        raise RuntimeError("Timeout menunggu status FINISHED dari Meta.")

    # 3. Publish REELS
    pub_url = f"{BASE_URL}/{IG_USER_ID}/media_publish"
    pub_res = requests.post(
        pub_url,
        data={
            "creation_id": creation_id,
            "access_token": IG_ACCESS_TOKEN,
        },
        timeout=30,
    )
    pub_data = pub_res.json()
    if "id" not in pub_data:
        raise RuntimeError(f"Gagal publish REELS: {pub_data}")
    return pub_data["id"]


def main():
    if not IG_USER_ID or not IG_ACCESS_TOKEN:
        raise RuntimeError("IG_USER_ID atau IG_ACCESS_TOKEN belum diset di environment/secrets.")

    if not os.path.isfile(QUEUE_FILE):
        raise FileNotFoundError(f"File {QUEUE_FILE} tidak ditemukan.")

    posted_ids = load_posted_log()
    target_row = None

    with open(QUEUE_FILE, mode="r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            post_id = (row.get("id") or "").strip()
            if not post_id or post_id in posted_ids:
                continue

            reel_path = os.path.join(REELS_DIR, f"{post_id}.mp4")
            if not os.path.isfile(reel_path):
                print(f"[SKIP] File video belum ada: {reel_path}")
                continue

            target_row = row
            break

    if not target_row:
        print("Tidak ada antrean Reels baru yang siap diposting hari ini.")
        return

    post_id = target_row["id"].strip()
    hook = (target_row.get("hook") or "").strip()
    product_name = (target_row.get("title") or target_row.get("images") or post_id).strip()
    base_note = (target_row.get("caption") or "").strip()

    print(f"=== Memproses Reels: {post_id} ===")
    caption = generate_caption(product_name, hook, base_note)
    print(f"\n--- Caption ---\n{caption}\n---------------\n")

    video_url = build_raw_video_url(post_id)
    media_id = publish_reel(video_url, caption)
    print(f"[BERHASIL] Reels tayang! Media ID: {media_id}")

    posted_ids.add(post_id)
    save_posted_log(posted_ids)
    print(f"-> {post_id} dicatat ke {POSTED_LOG}.")


if __name__ == "__main__":
    main()
