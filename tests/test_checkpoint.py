"""Exercise interrupted builds and resumption using small real FFmpeg clips."""
from pathlib import Path
import json
import shutil
import tempfile
import unittest
from unittest.mock import patch
import wave

from gate_video.cli import build_lesson
from gate_video.checkpoint import CheckpointStore, job_key, model_snapshot
from gate_video.render import make_scene_clip
from gate_video.topic import sha256_file


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
class CheckpointTests(unittest.TestCase):
    def test_resume_corruption_final_recovery_and_changed_inputs(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            lesson = root / "lesson.json"
            lesson.write_text(json.dumps({"title":"Resume test", "orientation":"landscape",
                "scenes":[{"heading":f"Scene {i}","narration":f"Scene {i}",
                           "visual":{"kind":"text"}} for i in (1,2,3)]}))
            recordings = root / "recordings"
            recordings.mkdir()
            for i in (1,2,3):
                with wave.open(str(recordings/f"scene_{i:03d}.wav"),"wb") as audio:
                    audio.setnchannels(1)
                    audio.setsampwidth(2)
                    audio.setframerate(24000)
                    audio.writeframes(b"\0\0"*12000)
            persistent = root / "drive"

            def build(name, quality=360):
                return build_lesson(lesson,root/name,"recorded",None,None,None,
                                    recordings,quality,24,checkpoint_root=persistent)

            call_indexes=[]
            def interrupted(*args,**kwargs):
                call_indexes.append(args[2])
                if args[2] == 2:
                    raise RuntimeError("simulated runtime reset")
                return make_scene_clip(*args,**kwargs)

            with patch("gate_video.cli.make_scene_clip",side_effect=interrupted):
                with self.assertRaisesRegex(RuntimeError,"simulated runtime reset"):
                    build("session1")
            self.assertEqual(call_indexes,[0,1,2])
            job=next((persistent/"lesson").iterdir())
            self.assertTrue((job/"scene-001.json").is_file())
            self.assertTrue((job/"scene-002.json").is_file())
            self.assertFalse((job/"scene-003.json").exists())
            shutil.rmtree(root/"session1")

            # Simulate a corrupt Drive copy, then a fresh VM.
            (job/"scene-002.mp4").write_bytes(b"corrupt")
            with patch("gate_video.cli.make_scene_clip",wraps=make_scene_clip) as render:
                manifest=build("session2")
            self.assertEqual([c.args[2] for c in render.call_args_list],[1,2])
            self.assertEqual(json.loads(manifest.read_text())["scene_count"],3)
            final=job/"final"
            self.assertEqual(sha256_file(final/"video.mp4"),sha256_file(manifest.parent/"video.mp4"))
            self.assertEqual(set(p.name for p in final.iterdir()),
                             {"video.mp4","captions.srt","manifest.json","complete.json"})
            self.assertEqual(set(p.suffix for p in job.rglob("*") if p.is_file()),{".mp4",".json",".srt"})
            with patch("gate_video.cli.make_scene_clip",side_effect=AssertionError("must not rerender")):
                recovered=build("session3")
            self.assertEqual(sha256_file(recovered),sha256_file(manifest))

            # Missing final, valid scenes: reassemble without speech/render.
            (final/"captions.srt").write_text("corrupt")
            with patch("gate_video.cli.make_scene_clip",side_effect=AssertionError("must not rerender")):
                repaired=build("session4")
            self.assertIn("Scene 1",(repaired.parent/"captions.srt").read_text())
            before=job_key(lesson,"recorded",None,None,None,recordings,360,24)
            self.assertNotEqual(before,job_key(lesson,"recorded",None,None,None,recordings,720,24))
            (recordings/"scene_001.wav").write_bytes(b"different recording")
            self.assertNotEqual(before,job_key(lesson,"recorded",None,None,None,recordings,360,24))

    def test_snapshot_recognition(self):
        root=Path("/tmp/cache/models--ai4bharat--IndicF5/snapshots")
        self.assertEqual(model_snapshot(root/("a"*40)),"a"*40)
        self.assertIsNone(model_snapshot(root/"main"))

if __name__=="__main__":
    unittest.main()
