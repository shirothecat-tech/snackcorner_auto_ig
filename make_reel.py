import csv
import os
import random
import subprocess
import textwrap
from PIL import Image


QUEUE_FILE = "content_queue.csv"
PROCESSED_DIR = "assets/processed"
AUDIO_DIR = "assets/audio"
REELS_DIR = "assets/reels"

REEL_DURATION = 9  # durasi dalam detik (8-10 detik)
FPS = 30
FADE_OUT_DURATION = 1.5

# Gunakan font bawaan Windows; ganti jika file font berbeda
FONT_PATH = "C:/Windows/Fonts/arialbd.ttf"


def get_audio_files():
    if not os.path.isdir(AUDIO_DIR):
        return []
    return [
        os.path.join(AUDIO_DIR, f)
        for f in os.listdir(AUDIO_DIR)
        if f.lower().endswith(".mp3")
    ]


def escape_ffmpeg_text(text: str) -> str:
    # Escape karakter khusus untuk filter drawtext FFmpeg
    text = text.replace("\\", "\\\\")
    text = text.replace(":", "\\:")
    text = text.replace("'", "\\'")
    text = text.replace("%", "\\%")
    return text


def get_fg_size(image_path: str, target_width: int = 1080, max_height: int = 1350):
    with Image.open(image_path) as img:
        w, h = img.size
    # Hitung tinggi proporsional sesuai rasio asli foto
    new_w = target_width
    new_h = int(round(h * (target_width / w)))
    # Jika foto terlalu tinggi (vertikal), batasi agar tetap rapi di frame 9:16
    if new_h > max_height:
        new_h = max_height
        new_w = int(round(w * (max_height / h)))
    # Pastikan genap (wajib untuk codec libx264)
    new_w -= new_w % 2
    new_h -= new_h % 2
    return new_w, new_h


def render_reel(image_path: str, output_path: str, audio_files: list, hook_text: str = ""):
    total_frames = REEL_DURATION * FPS
    fade_start = REEL_DURATION - FADE_OUT_DURATION

    fg_w, fg_h = get_fg_size(image_path)
    print(f"   Ukuran proporsional: {fg_w}x{fg_h}")

    # Latar belakang 9:16 blur + gelap, di atasnya foto utama dengan slow zoom-in proporsional
    base_filter = (
        f"[0:v]scale=1080:1920:force_original_aspect_ratio=increase,"
        f"crop=1080:1920,boxblur=25:5,eq=brightness=-0.12[bg];"
        f"[0:v]scale={fg_w}:{fg_h},"
        f"zoompan=z='min(zoom+0.00055,1.12)':d={total_frames}:"
        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={fg_w}x{fg_h}:fps={FPS}[fg];"
        f"[bg][fg]overlay=(W-w)/2:(H-h)/2"
    )


    if hook_text:
        wrapped = "\n".join(textwrap.wrap(hook_text.strip(), width=28))
        safe_text = escape_ffmpeg_text(wrapped)
        font_escaped = FONT_PATH.replace(":", "\\:")
        drawtext = (
            f",drawtext=fontfile='{font_escaped}':text='{safe_text}':"
            f"fontcolor=white:fontsize=54:line_spacing=14:"
            f"x=(w-text_w)/2:y=260:"
            f"box=1:boxcolor=black@0.45:boxborderw=24:"
            f"alpha='if(lt(t,0.4),t/0.4,1)'"
        )
        filter_complex = f"{base_filter}{drawtext}[v]"
    else:
        filter_complex = f"{base_filter}[v]"

    cmd = ["ffmpeg", "-y", "-loop", "1", "-i", image_path]

    if audio_files:
        chosen_audio = random.choice(audio_files)
        print(f"   Musik: {os.path.basename(chosen_audio)}")
        cmd += ["-i", chosen_audio]
        cmd += [
            "-filter_complex", filter_complex,
            "-af", f"afade=t=out:st={fade_start}:d={FADE_OUT_DURATION}",
            "-map", "[v]",
            "-map", "1:a",
            "-shortest",
        ]
    else:
        print("   [INFO] Tidak ada file .mp3 di assets/audio, render tanpa suara.")
        cmd += [
            "-filter_complex", filter_complex,
            "-map", "[v]",
        ]

    cmd += [
        "-t", str(REEL_DURATION),
        "-c:v", "libx264",
        "-c:a", "aac",
        "-b:a", "128k",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        output_path,
    ]

    subprocess.run(cmd, check=True)


def main():
    os.makedirs(REELS_DIR, exist_ok=True)
    audio_files = get_audio_files()

    if not os.path.isfile(QUEUE_FILE):
        print(f"[ERROR] File {QUEUE_FILE} tidak ditemukan.")
        return

    print(f"Ditemukan {len(audio_files)} file musik di {AUDIO_DIR}.")

    with open(QUEUE_FILE, mode="r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            post_id = (row.get("id") or "").strip()
            images_raw = (row.get("images") or "").strip()
            hook_text = (row.get("hook") or "").strip()
            if not post_id or not images_raw:
                continue

            first_img = images_raw.split(";")[0].strip()
            image_path = os.path.join(PROCESSED_DIR, first_img)
            output_path = os.path.join(REELS_DIR, f"{post_id}.mp4")

            if os.path.isfile(output_path):
                print(f"[SKIP] {output_path} sudah ada.")
                continue

            if not os.path.isfile(image_path):
                print(f"[SKIP] Foto {image_path} tidak ditemukan.")
                continue

            print(f"\n-> Merender {post_id} dari {first_img}...")
            if hook_text:
                print(f"   Hook layar: {hook_text}")
            render_reel(image_path, output_path, audio_files, hook_text=hook_text)
            print(f"   [OK] Tersimpan di {output_path}")

    print("\nSelesai! Semua Reel siap di folder assets/reels/.")


if __name__ == "__main__":
    main()
