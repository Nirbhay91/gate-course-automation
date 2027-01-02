"""Static and helper-contract tests; no Colab, credentials, or model download."""
import ast
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from gate_video.topic import read_topic

ROOT = Path(__file__).resolve().parents[1]
NOTEBOOK = ROOT / "notebooks" / "gate_video_colab.ipynb"

class ColabNotebookTests(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
        self.code = ["".join(c["source"]) for c in self.doc["cells"] if c["cell_type"] == "code"]
        self.helpers = {"json": json, "hashlib": hashlib, "zipfile": zipfile}
        exec(next(c for c in self.code if c.startswith("# 5 —")), self.helpers)

    def test_cells_compile_and_are_not_preexecuted(self):
        self.assertEqual(self.doc["nbformat"], 4)
        self.assertEqual(self.doc["metadata"]["accelerator"], "GPU")
        self.assertEqual(len(self.code), 9)
        for cell in self.doc["cells"]:
            if cell["cell_type"] == "code":
                ast.parse("".join(cell["source"]))
                self.assertEqual(cell["outputs"], [])
                self.assertIsNone(cell["execution_count"])
        self.assertIn('TOPIC_NAME = "remove_duplicates_10min.json"', self.code[0])
        self.assertIn("BUILD FULL VIDEO", self.code[6])
        self.assertNotIn("gate_video upload", "\n".join(self.code))
        self.assertIn("SAVE PRIVATE SCENES", self.code[0])
        self.assertIn("drive.mount", self.code[0])
        self.assertIn("CSPathshalaPrivate", self.code[0])
        self.assertIn("--checkpoint-root", self.code[4])
        self.assertIn("elif CHECKPOINT_ROOT is not None", self.code[4])
        self.assertIn("transformers==4.49.0", self.code[1])
        self.assertIn("TORCHDYNAMO_DISABLE", self.code[0])

    def test_preview_is_valid_and_does_not_modify_full_topic(self):
        full = ROOT / "topics" / "remove_duplicates_10min.json"
        before = full.read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            path = self.helpers["make_preview"](full, Path(tmp) / "preview.json")
            lesson = read_topic(path)
            self.assertEqual(len(lesson["scenes"]), 2)
            self.assertTrue(lesson["slug"].startswith("preview-"))
            self.assertTrue(lesson["title"].startswith("PREVIEW ONLY"))
            self.assertNotIn("target_seconds", lesson)
        self.assertEqual(full.read_bytes(), before)

    def test_package_only_verified_review_assets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            build = root / "topic" / "build"
            build.mkdir(parents=True)
            video = build / "video.mp4"
            video.write_bytes(b"fixture video")
            (build / "captions.srt").write_text("captions")
            (build / "reference.wav").write_bytes(b"private; never archive")
            manifest = build / "manifest.json"
            data = {"video": "video.mp4", "captions": "captions.srt",
                    "video_sha256": hashlib.sha256(video.read_bytes()).hexdigest(),
                    "synthetic_voice": True}
            manifest.write_text(json.dumps(data))
            path, result = self.helpers["verified_manifest"](root)
            self.assertEqual(path, manifest)
            self.assertEqual(result, data)
            archive = self.helpers["package_review"](path, root / "review.zip")
            with zipfile.ZipFile(archive) as z:
                self.assertEqual(sorted(z.namelist()), ["captions.srt", "manifest.json", "video.mp4"])
            video.write_bytes(b"changed video")
            with self.assertRaises(RuntimeError):
                self.helpers["verified_manifest"](root)

if __name__ == "__main__":
    unittest.main()
