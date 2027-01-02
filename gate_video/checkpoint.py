"""Opt-in, private, content-addressed scene checkpoints (one writer per job).

Only rendered clips and review assets are copied. No reference, token, model,
transcript or standalone narration is persisted here.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import uuid

from .topic import sha256_file
from .speech import audio_seconds


def model_snapshot(model_dir: Path) -> str | None:
    path = model_dir.resolve()
    if (path.parent.name == "snapshots"
            and path.parent.parent.name == "models--ai4bharat--IndicF5"
            and re.fullmatch(r"[0-9a-f]{40}", path.name)):
        return path.name
    return None


def job_key(topic_path, backend, model_dir, reference, ref_text, recordings, quality, fps):
    """Changes in input bytes, model, renderer or settings require a new job."""
    source = Path(__file__).parent
    identity = {
        "schema": 1, "topic": sha256_file(topic_path), "backend": backend,
        "quality": quality, "fps": fps,
        "generator": {p.name: sha256_file(p) for p in sorted(source.glob("*.py"))
                      if p.name not in ("youtube.py", "__main__.py")},
    }
    if backend == "indicf5":
        snapshot = model_snapshot(model_dir)
        # Official HF snapshots are immutable revisions. Other local models
        # require content hashing, not just their directory name.
        model = {"snapshot": snapshot} if snapshot else {
            p.relative_to(model_dir).as_posix(): sha256_file(p)
            for p in sorted(model_dir.rglob("*")) if p.is_file()
        }
        if not model:
            raise ValueError("Empty local model directory")
        identity.update(model=model, reference=sha256_file(reference),
                        transcript=sha256_file(ref_text))
    else:
        identity["recordings"] = {
            p.name: sha256_file(p) for p in sorted(recordings.iterdir())
            if p.is_file() and re.fullmatch(r"scene_\d+\.(wav|mp3|m4a|flac)", p.name)
        }
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()


def atomic_copy(source: Path, target: Path) -> None:
    """Write a temporary sibling, verify bytes, then promote it."""
    temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    try:
        with source.open("rb") as inp, temporary.open("wb") as out:
            shutil.copyfileobj(inp, out)
            out.flush()
            os.fsync(out.fileno())
        if sha256_file(source) != sha256_file(temporary):
            raise OSError(f"Checkpoint copy verification failed: {target.name}")
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def atomic_json(target: Path, data: dict) -> None:
    temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("w", encoding="utf-8") as out:
            json.dump(data, out, sort_keys=True)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def decode_clip(clip: Path) -> float:
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(clip),
                    "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-"],
                   check=True, capture_output=True)
    duration = audio_seconds(clip)
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Invalid scene duration")
    return duration


class CheckpointStore:
    def __init__(self, root: Path, slug: str, key: str):
        self.key = key
        self.path = root.resolve() / slug / key
        self.path.mkdir(parents=True, exist_ok=True)

    def paths(self, index):
        return self.path / f"scene-{index:03d}.mp4", self.path / f"scene-{index:03d}.json"

    def restore(self, index: int, destination: Path) -> float | None:
        clip, marker = self.paths(index)
        try:
            data = json.loads(marker.read_text(encoding="utf-8"))
            if data["job"] != self.key or data["index"] != index or data["schema"] != 1:
                return None
            if clip.stat().st_size != data["bytes"]:
                return None
            atomic_copy(clip, destination)
            if sha256_file(destination) != data["sha256"]:
                destination.unlink(missing_ok=True)
                return None
            return decode_clip(destination)
        except (FileNotFoundError, ValueError, KeyError, TypeError, subprocess.CalledProcessError):
            destination.unlink(missing_ok=True)
            return None

    def save_scene(self, index: int, clip: Path) -> float:
        duration = decode_clip(clip)
        target, marker = self.paths(index)
        # The marker is the commit point. An interrupted save cannot be mistaken
        # for a verified clip; stale marker hashes will fail validation.
        atomic_copy(clip, target)
        atomic_json(marker, {"schema": 1, "job": self.key, "index": index,
                             "sha256": sha256_file(clip), "bytes": clip.stat().st_size,
                             "duration": duration})
        return duration

    def save_final(self, manifest: Path) -> Path:
        final = self.path / "final"
        final.mkdir(exist_ok=True)
        assets = ("video.mp4", "captions.srt", "manifest.json")
        for name in assets:
            atomic_copy(manifest.parent / name, final / name)
        atomic_json(final / "complete.json",
                    {"schema": 1, "job": self.key,
                     "sha256": {name: sha256_file(final / name) for name in assets}})
        return final

    def restore_final(self, destination: Path) -> Path | None:
        final = self.path / "final"
        assets = ("video.mp4", "captions.srt", "manifest.json")
        try:
            info = json.loads((final / "complete.json").read_text(encoding="utf-8"))
            if info["schema"] != 1 or info["job"] != self.key:
                return None
            for name in assets:
                if sha256_file(final / name) != info["sha256"][name]:
                    return None
            manifest = json.loads((final / "manifest.json").read_text(encoding="utf-8"))
            if manifest["video_sha256"] != info["sha256"]["video.mp4"]:
                return None
            for name in assets:
                atomic_copy(final / name, destination / name)
                if sha256_file(destination / name) != info["sha256"][name]:
                    return None
            return destination / "manifest.json"
        except (FileNotFoundError, ValueError, KeyError, TypeError):
            return None
