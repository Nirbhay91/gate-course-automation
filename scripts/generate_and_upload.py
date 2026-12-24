import asyncio
import json
import os
import sys
import textwrap
from pathlib import Path

import edge_tts
from PIL import Image, ImageDraw, ImageFont
from moviepy.editor import AudioFileClip, ImageClip, concatenate_videoclips

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

WIDTH, HEIGHT = 1080, 1920
BG_COLOR = (18, 22, 34)       # Dark slate background
CARD_COLOR = (30, 36, 54)     # Subtle card color
ACCENT_COLOR = (0, 212, 170)  # Teal accent
TEXT_COLOR = (245, 247, 250)
SUB_COLOR = (200, 210, 225)


def load_font(size: int, bold: bool = False):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def make_slide_image(heading: str, body: str, slide_idx: int, total: int, out_path: str):
    img = Image.new("RGB", (WIDTH, HEIGHT), BG_COLOR)
    draw = ImageDraw.Draw(img)

    # Top progress bar
    progress_w = int((WIDTH - 120) * (slide_idx / total))
    draw.rectangle([60, 110, WIDTH - 60, 126], fill=(50, 58, 82))
    draw.rectangle([60, 110, 60 + progress_w, 126], fill=ACCENT_COLOR)

    # Badge
    badge_font = load_font(38, bold=True)
    draw.text((60, 160), "GATE CSE  |  OPERATING SYSTEMS", fill=ACCENT_COLOR, font=badge_font)

    # Card
    draw.rounded_rectangle([60, 320, WIDTH - 60, 1520], radius=36, fill=CARD_COLOR)

    # Heading
    h_font = load_font(68, bold=True)
    wrapped_h = textwrap.fill(heading, width=18)
    draw.multiline_text((110, 460), wrapped_h, fill=TEXT_COLOR, font=h_font, spacing=18)

    # Divider line
    draw.rectangle([110, 720, 420, 730], fill=ACCENT_COLOR)

    # Body text
    b_font = load_font(50, bold=False)
    lines = []
    for raw_line in body.split("\n"):
        lines.extend(textwrap.wrap(raw_line, width=26) or [""])
    wrapped_b = "\n".join(lines)
    draw.multiline_text((110, 810), wrapped_b, fill=SUB_COLOR, font=b_font, spacing=24)

    # Footer
    f_font = load_font(36, bold=True)
    draw.text((110, 1620), f"Slide {slide_idx} / {total}", fill=(140, 150, 175), font=f_font)

    img.save(out_path)


async def generate_tts(text: str, voice: str, out_path: str):
    communicate = edge_tts.Communicate(text=text, voice=voice, rate="+8%")
    await communicate.save(out_path)


def upload_to_youtube(video_path: str, title: str, description: str, tags: list):
    client_id = os.environ.get("YOUTUBE_CLIENT_ID")
    client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET")
    refresh_token = os.environ.get("YOUTUBE_REFRESH_TOKEN")

    if not all([client_id, client_secret, refresh_token]):
        print("YouTube credentials missing in environment variables. Skipping upload.")
        return

    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )

    youtube = build("youtube", "v3", credentials=creds)

    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": "27",  # Education
        },
        "status": {
            "privacyStatus": "unlisted",  # Safe review before making Public
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(video_path, chunksize=-1, resumable=True, mimetype="video/mp4")
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    print("Uploading video to YouTube...")
    response = request.execute()
    print(f"Upload successful! Video ID: {response['id']}")


async def main():
    topic_file = sys.argv[1] if len(sys.argv) > 1 else "topics/lesson1.json"
    with open(topic_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    out_dir = Path("build")
    out_dir.mkdir(exist_ok=True)

    voice = data.get("voice", "hi-IN-MadhurNeural")
    slides = data["slides"]
    clips = []

    for i, slide in enumerate(slides, start=1):
        img_path = str(out_dir / f"slide_{i}.png")
        aud_path = str(out_dir / f"slide_{i}.mp3")

        make_slide_image(slide["heading"], slide["body"], i, len(slides), img_path)
        await generate_tts(slide["narration"], voice, aud_path)

        audio_clip = AudioFileClip(aud_path)
        img_clip = ImageClip(img_path).set_duration(audio_clip.duration + 0.3)
        clip = img_clip.set_audio(audio_clip)
        clips.append(clip)

    final_video = concatenate_videoclips(clips, method="compose")
    output_mp4 = str(out_dir / "gate_short.mp4")

    final_video.write_videofile(
        output_mp4,
        fps=24,
        codec="libx264",
        audio_codec="aac",
        threads=2,
        preset="veryfast",
    )

    upload_to_youtube(
        video_path=output_mp4,
        title=data["title"],
        description=data["description"],
        tags=data.get("tags", []),
    )


if __name__ == "__main__":
    asyncio.run(main())
