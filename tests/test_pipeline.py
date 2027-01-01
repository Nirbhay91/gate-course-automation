from pathlib import Path
import json
import shutil
import subprocess
import tempfile
import unittest
import sys
import types
from unittest.mock import Mock, patch
import wave

from gate_video.topic import read_topic,sha256_file
from gate_video.render import render_scene
from gate_video.speech import split_text
from gate_video.youtube import approved_video, upload
from gate_video.cli import build_lesson

ROOT=Path(__file__).resolve().parents[1]

class PipelineTests(unittest.TestCase):
    def test_existing_and_new_lesson(self):
        original=read_topic(ROOT/"topics/lesson1.json")
        self.assertEqual(original["orientation"],"portrait")
        self.assertEqual(len(original["scenes"]),5)
        new=read_topic(ROOT/"topics/remove_duplicates_10min.json")
        self.assertEqual(new["orientation"],"landscape")
        self.assertEqual(len(new["scenes"]),27)
        count=0
        for topic in (original,new):
            for i,s in enumerate(topic["scenes"]):
                for step in s["visual"].get("steps") or [{}]:
                    im=render_scene(topic,s,i,len(topic["scenes"]),{**s["visual"],**step},quality=720)
                    self.assertEqual(im.size,(1280,720) if topic["orientation"]=="landscape" else (720,1280))
                    count+=1
        self.assertGreater(count,32)
    def test_split(self):
        words=" ".join(["This is the example."]*40)
        chunks=split_text(words,90)
        self.assertTrue(all(0<len(c)<=90 for c in chunks))
        self.assertEqual(" ".join(chunks),words)
    def test_reject_bad_pointer(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/"bad.json"
            path.write_text(json.dumps({"title":"Test","scenes":[{"heading":"x","narration":"x","visual":{"kind":"array","values":[1],"pointers":{"i":2}}}]}))
            with self.assertRaises(ValueError):read_topic(path)
    def test_approval_hashes(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)
            v=path/"video.mp4"
            v.write_bytes(b"test")
            sha=sha256_file(v)
            p=path/"manifest.json"
            p.write_text(json.dumps({"video":"video.mp4","video_sha256":sha,"title":"Test"}))
            msha=sha256_file(p)
            self.assertEqual(approved_video(p,sha,msha)[1],v)
            v.write_bytes(b"different")
            with self.assertRaises(ValueError):approved_video(p,sha,msha)
            v.write_bytes(b"test")
            p.write_text(json.dumps({"video":"video.mp4","video_sha256":sha,"title":"Changed"}))
            with self.assertRaises(ValueError):approved_video(p,sha,msha)
    def test_upload_safeguards_with_mocked_api(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            video=root/"video.mp4";video.write_bytes(b"fixture only")
            sha=sha256_file(video)
            manifest=root/"manifest.json"
            manifest.write_text(json.dumps({"video":"video.mp4","video_sha256":sha,
                "title":"Mock","description":"Testing only","tags":[],"synthetic_voice":True}))
            msha=sha256_file(manifest)
            expected="UC"+"a"*22
            service=Mock()
            server=service.channels.return_value.list.return_value
            request=service.videos.return_value.insert.return_value
            request.next_chunk.return_value=(None,{"id":"mock-video"})
            discovery=types.ModuleType("googleapiclient.discovery");discovery.build=Mock(return_value=service)
            http=types.ModuleType("googleapiclient.http");http.MediaFileUpload=Mock()
            errors=types.ModuleType("googleapiclient.errors");errors.HttpError=type("HttpError",(Exception,),{})
            modules={"googleapiclient.discovery":discovery,"googleapiclient.http":http,"googleapiclient.errors":errors}
            with patch.dict(sys.modules,modules), patch("gate_video.youtube.credentials",return_value=object()):
                server.execute.return_value={"items":[{"id":"UC"+"b"*22}]}
                with self.assertRaises(ValueError):
                    upload(manifest,sha,msha,"unlisted","general",expected,root/"ledger")
                service.videos.assert_not_called()
                server.execute.return_value={"items":[{"id":expected}]}
                result=upload(manifest,sha,msha,"public","general",expected,root/"ledger")
                self.assertEqual(result["video_id"],"mock-video")
                body=service.videos.return_value.insert.call_args.kwargs["body"]
                self.assertEqual(body["status"]["privacyStatus"],"public")
                self.assertTrue(body["status"]["containsSyntheticMedia"])
                self.assertEqual(upload(manifest,sha,msha,"public","general",expected,root/"ledger"),result)
                service.videos.return_value.insert.assert_called_once()
    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg not installed")
    def test_recorded_voice_smoke(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            lesson=root/"mini.json"
            lesson.write_text(json.dumps({"title":"Smoke test","orientation":"landscape","scenes":[
              {"heading":"First","body":["Read each element"],"narration":"First example.","visual":{"kind":"array","values":[1,1,2],"prefix":1,"pointers":{"i":0},"steps":[{"pointers":{"i":0}},{"pointers":{"j":2},"prefix":2}]}},
              {"heading":"Second","body":["Return the count"],"narration":"Second example.","visual":{"kind":"code","lines":["return i + 1;"]}}]}))
            rec=root/"recordings";rec.mkdir()
            for i in (1,2):
                with wave.open(str(rec/f"scene_{i:03d}.wav"),"wb") as f:
                    f.setnchannels(1);f.setsampwidth(2);f.setframerate(24000);f.writeframes(b"\0\0"*24000)
            manifest=build_lesson(lesson,root/"build","recorded",None,None,None,rec,360,24)
            obj=json.loads(manifest.read_text())
            self.assertFalse(obj["synthetic_voice"])
            self.assertTrue(1.8<=obj["duration_seconds"]<=2.3,obj)
            _,video=approved_video(manifest,obj["video_sha256"],sha256_file(manifest))
            streams=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-of","json",str(video)]))["streams"]
            self.assertEqual({s["codec_type"] for s in streams},{"video","audio","subtitle"})
            self.assertTrue((manifest.parent/"captions.srt").is_file())
            self.assertIn("First example.",(manifest.parent/"captions.srt").read_text())

if __name__=="__main__":
    unittest.main()
