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
