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

REEL_DURATION = 18  # durasi dalam detik
FPS = 30
FADE_OUT_DURATION = 2.0

# Gunakan font bawaan Windows; ganti jika file font berbeda
FONT_PATH = "C:/Windows/Fonts/arialbd.ttf"
WATERMARK_TEXT = "@jajan.thecorner"



def get_audio_files():
    if not os.path.isdir(AUDIO_DIR):
        return []
    return [
        os.path.join(AUDIO_DIR, f)
        for f in os.listdir(AUDIO_DIR)
        if f.lower().endswith(".mp3")
    ]


def escape_ffmpeg_text(text: str) -> str:
    text = text.replace("\\", "\\\\")
    text = text.replace(":", "\\:")
    text = text.replace("'", "\\'")
    text = text.replace("%", "\\%")
    return text


def get_fg_size(image_path: str, target_width: int = 1080, max_height: int = 1350):
    with Image.open(image_path) as img:
        w, h = img.size
    new_w = target_width
    new_h = int(round(h * (target_width / w)))
    if new_h > max_height:
        new_h = max_height
        new_w = int(round(w * (max_height / h)))
    new_w -= new_w % 2
    new_h -= new_h % 2
    return new_w, new_h


def render_reel(image_path: str, output_path: str, chosen_audio: str = "", hook_text: str = ""):
    total_frames = REEL_DURATION * FPS
    fade_start = REEL_DURATION - FADE_OUT_DURATION

    fg_w, fg_h = get_fg_size(image_path)
    print(f"   Ukuran proporsional: {fg_w}x{fg_h}")

    # Latar belakang 9:16 blur + gelap, di atasnya:
    # 1. Slow zoom-in halus dari 1.06 -> 1.16 selama 18 detik
    # 2. Subtle rotation mengayun lembut (-2 derajat sampai +2 derajat)
    base_filter = (
        f"[0:v]scale=1080:1920:force_original_aspect_ratio=increase,"
        f"crop=1080:1920,boxblur=25:5,eq=brightness=-0.12[bg];"
        f"[0:v]scale={fg_w}:{fg_h},"
        f"zoompan=z='min(1.06+0.10*(on/{total_frames}),1.16)':d={total_frames}:"
        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={fg_w}x{fg_h}:fps={FPS},"
        f"rotate='(2*sin(2*PI*t/{REEL_DURATION}))*PI/180':ow={fg_w}:oh={fg_h}:fillcolor=none[fg];"
        f"[bg][fg]overlay=(W-w)/2:(H-h)/2"
    )

    font_escaped = FONT_PATH.replace(":", "\\:")

    # Filter tambahan untuk hook teks di bagian atas
    text_filters = ""
    if hook_text:
        wrapped = "\n".join(textwrap.wrap(hook_text.strip(), width=28))
        safe_text = escape_ffmpeg_text(wrapped)
        text_filters += (
            f",drawtext=fontfile='{font_escaped}':text='{safe_text}':"
            f"fontcolor=white:fontsize=54:line_spacing=14:"
            f"x=(w-text_w)/2:y=260:"
            f"box=1:boxcolor=black@0.45:boxborderw=24:"
            f"alpha='if(lt(t,0.4),t/0.4,1)'"
        )

    # Filter watermark tipis di bagian bawah
    if WATERMARK_TEXT:
        safe_wm = escape_ffmpeg_text(WATERMARK_TEXT)
        text_filters += (
            f",drawtext=fontfile='{font_escaped}':text='{safe_wm}':"
            f"fontcolor=white@0.60:fontsize=30:"
            f"x=(w-text_w)/2:y=h-220"
        )

    filter_complex = f"{base_filter}{text_filters}[v]"

    cmd = ["ffmpeg", "-y", "-loop", "1", "-i", image_path]

    if chosen_audio:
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
    if audio_files:
        random.shuffle(audio_files)
    audio_idx = 0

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

            chosen_audio = ""
            if audio_files:
                chosen_audio = audio_files[audio_idx % len(audio_files)]
                audio_idx += 1

            print(f"\n-> Merender {post_id} dari {first_img}...")
            if hook_text:
                print(f"   Hook layar: {hook_text}")
            render_reel(image_path, output_path, chosen_audio=chosen_audio, hook_text=hook_text)
            print(f"   [OK] Tersimpan di {output_path}")

    print("\nSelesai! Semua Reel siap di folder assets/reels/.")


if __name__ == "__main__":
    main()
