"""Validate lesson JSON and construct a deterministic build contract."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

MAX_SCENES = 80
KINDS = {"text", "array", "code", "compare", "flow"}

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for part in iter(lambda: stream.read(1 << 20), b""):
            h.update(part)
    return h.hexdigest()

def read_topic(path: Path) -> dict:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Lesson must be a JSON object")
    title = raw.get("title", "")
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 100:
        raise ValueError("title must contain 1–100 characters")
    scenes = raw.get("scenes", raw.get("slides"))
    if not isinstance(scenes, list) or not 1 <= len(scenes) <= MAX_SCENES:
        raise ValueError(f"Provide 1–{MAX_SCENES} scenes")
    slug = raw.get("slug", path.stem)
    if not isinstance(slug, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}", slug):
        raise ValueError("slug must be filesystem-safe")
    orientation = raw.get("orientation", "portrait" if "slides" in raw else "landscape")
    if orientation not in ("landscape", "portrait"):
        raise ValueError("orientation must be landscape or portrait")
    description = raw.get("description", "")
    tags = raw.get("tags", [])
    if not isinstance(description, str) or len(description.encode("utf-8")) > 5000:
        raise ValueError("description must be at most 5,000 UTF-8 bytes")
    if not isinstance(tags, list) or not all(isinstance(t, str) and t for t in tags) or sum(len(t)+2 for t in tags) > 500:
        raise ValueError("tags must be strings within the YouTube tag budget")
    target = raw.get("target_seconds")
    if target is not None and (not isinstance(target, (int,float)) or isinstance(target,bool) or not 1 <= target <= 1800):
        raise ValueError("target_seconds must be numeric (1–1800)")
    normalized = []
    for index, scene in enumerate(scenes, 1):
        if not isinstance(scene, dict):
            raise ValueError(f"Scene {index}: expected object")
        heading, narration = scene.get("heading"), scene.get("narration")
        if not isinstance(heading, str) or not heading.strip() or not isinstance(narration, str) or not narration.strip():
            raise ValueError(f"Scene {index}: heading and narration required")
        body = scene.get("body", "")
        if isinstance(body, str):
            body = [line.strip() for line in body.splitlines() if line.strip()]
        if not isinstance(body, list) or not all(isinstance(x,str) for x in body):
            raise ValueError(f"Scene {index}: body must be text or list of text")
        visual = scene.get("visual", {"kind":"text"})
        if not isinstance(visual, dict) or visual.get("kind","text") not in KINDS:
            raise ValueError(f"Scene {index}: unsupported visual kind")
        steps = visual.get("steps", [])
        if not isinstance(steps,list) or len(steps)>24 or not all(isinstance(s,dict) for s in steps):
            raise ValueError(f"Scene {index}: invalid visual steps")
        for step in steps or [{}]:
            v = {**visual, **step}
            weight = step.get("weight",1)
            if not isinstance(weight,(int,float)) or not 0<weight<=100:
                raise ValueError(f"Scene {index}: invalid step weight")
            if v.get("kind") == "array":
                values = v.get("values")
                if not isinstance(values,list) or not 1<=len(values)<=16 or not all(isinstance(n,(str,int,float)) and not isinstance(n,bool) for n in values):
                    raise ValueError(f"Scene {index}: 1–16 array values required")
                pointers = v.get("pointers",{})
                if not isinstance(pointers,dict) or any(not isinstance(k,str) or not isinstance(i,int) or not 0<=i<len(values) for k,i in pointers.items()):
                    raise ValueError(f"Scene {index}: pointer out of array")
                prefix = v.get("prefix",0)
                if not isinstance(prefix,int) or not 0<=prefix<=len(values):
                    raise ValueError(f"Scene {index}: invalid prefix length")
            if v.get("kind") == "code" and (not isinstance(v.get("lines"), list) or not 1<=len(v["lines"])<=20 or not all(isinstance(l,str) for l in v["lines"])):
                raise ValueError(f"Scene {index}: code lines must be a list of 1–20 strings")
            if v.get("kind") == "compare":
                cols, rows = v.get("columns"), v.get("rows")
                if not isinstance(cols,list) or not 2<=len(cols)<=4 or not all(isinstance(c,str) for c in cols) or not isinstance(rows,list) or not 1<=len(rows)<=6 or any(not isinstance(row,list) or len(row)!=len(cols) or not all(isinstance(c,str) for c in row) for row in rows):
                    raise ValueError(f"Scene {index}: malformed comparison")
            if v.get("kind") == "flow" and (not isinstance(v.get("nodes"),list) or not 1<=len(v["nodes"])<=5 or not all(isinstance(n,str) for n in v["nodes"])):
                raise ValueError(f"Scene {index}: flow requires 1–5 labels")
        normalized.append({**scene, "body":body,"visual":visual})
    return {**raw,"slug":slug,"orientation":orientation,"scenes":normalized}
