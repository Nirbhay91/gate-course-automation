"""Compatibility entry point. Previous auto-upload behavior is intentionally removed."""
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from gate_video.cli import main

if __name__ == "__main__":
    # Explicit subcommands; do not upload just because a render completed.
    if len(sys.argv)>1 and sys.argv[1] in ("build","authorize","upload"):
        raise SystemExit(main(sys.argv[1:]))
    raise SystemExit("Use: python -m gate_video build --topic topics/lesson1.json ... ; then review and use the separate upload command.")
