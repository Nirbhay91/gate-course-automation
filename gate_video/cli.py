"""Build and upload are deliberately separate commands."""
from __future__ import annotations

import argparse
from datetime import datetime,timezone
import json
import math
import re
import subprocess
from pathlib import Path
import shutil
import uuid

from .topic import read_topic,sha256_file
from .speech import LocalVoice,recorded_audio,audio_seconds,run
from .render import concat_file,make_scene_clip,write_captions
from .checkpoint import CheckpointStore,job_key

def build_lesson(topic_path:Path,output_root:Path,backend:str,model_dir:Path|None,reference:Path|None,
                 ref_text:Path|None,recordings:Path|None,quality:int,fps:int,allow_model_download:bool=False,
                 checkpoint_root:Path|None=None)->Path:
    topic=read_topic(topic_path)
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise RuntimeError("Install FFmpeg + ffprobe first")
    if backend=="indicf5":
        if not all((model_dir,reference,ref_text)):
            raise ValueError("Local voice needs --model-dir, --reference, --reference-transcript")
        if not model_dir.is_dir() or not reference.is_file() or not ref_text.is_file():
            raise ValueError("Model, reference, and exact transcript must exist")
        voice=None  # Load only when a missing scene needs speech.
    elif backend=="recorded":
        if recordings is None or not recordings.is_dir():
            raise ValueError("Recorded voice requires --recordings")
        voice=None
    else:raise ValueError("Unknown voice backend")
    stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")+"-"+uuid.uuid4().hex[:8]
    build=output_root.resolve()/topic["slug"]/stamp
    work=build/"work"
    work.mkdir(parents=True,exist_ok=False)
    scenes=topic["scenes"]
    store=None
    if checkpoint_root is not None:
        key=job_key(topic_path,backend,model_dir,reference,ref_text,recordings,quality,fps)
        store=CheckpointStore(checkpoint_root,topic["slug"],key)
        print(f"Private checkpoints: {store.path}",flush=True)
        if (ready:=store.restore_final(build)) is not None:
            shutil.rmtree(work)
            print(f"Recovered verified final: {ready}",flush=True)
            return ready
    clips=[];durations=[]
    for i,scene in enumerate(scenes,1):
        if store:
            cached=work/f"cached-{i:03d}.mp4"
            duration=store.restore(i,cached)
            if duration is not None:
                print(f"Reusing scene {i}/{len(scenes)}",flush=True)
                clips.append(cached);durations.append(duration)
                continue
        print(f"Building scene {i}/{len(scenes)}: {scene['heading']}",flush=True)
        audio=work/f"narration_{i:03d}.wav"
        if backend=="indicf5":
            if voice is None:
                voice=LocalVoice(model_dir,reference,ref_text,offline=not allow_model_download)
            voice.make(scene["narration"],audio)
        else:recorded_audio(recordings,i,audio)
        clip=make_scene_clip(topic,scene,i-1,len(scenes),audio,work,quality,fps)
        duration=store.save_scene(i,clip) if store else audio_seconds(clip)
        if store:print(f"Checkpoint saved: scene {i}/{len(scenes)}",flush=True)
        clips.append(clip);durations.append(duration)
    playlist=work/"clips.ffconcat"
    concat_file(playlist,clips)
    video=build/"video.mp4"
    # Loudnorm can emit non-finite samples for entirely silent/-inf fixtures.
    measure=subprocess.run(["ffmpeg","-nostdin","-hide_banner","-f","concat","-safe","0","-i",str(playlist),
                            "-vn","-af","volumedetect","-f","null","-"],capture_output=True,text=True,check=True)
    peak=re.search(r"max_volume: ([+-]?(?:\d+(?:\.\d+)?|inf)) dB",measure.stderr)
    audio_filter="loudnorm=I=-16:TP=-1.5:LRA=11"
    if peak and float(peak.group(1)) < -75:
        print("WARNING: input audio is nearly silent. Review recordings before publishing.")
        audio_filter="volume=1"
    run("ffmpeg","-nostdin","-v","error","-y","-f","concat","-safe","0","-i",str(playlist),
        "-map","0:v:0","-map","0:a:0","-c:v","copy","-af",audio_filter,
        "-c:a","aac","-ar","48000","-ac","1","-b:a","160k","-movflags","+faststart",str(video))
    captions=build/"captions.srt"
    write_captions(scenes,durations,captions)
    # Embed a selectable subtitle track as well as the standalone SRT.
    muxed=build/"with_captions.mp4"
    run("ffmpeg","-nostdin","-v","error","-y","-i",str(video),"-i",str(captions),
        "-map","0:v:0","-map","0:a:0","-map","1:s:0","-c:v","copy","-c:a","copy",
        "-c:s","mov_text","-metadata:s:s:0","language=hin","-movflags","+faststart",str(muxed))
    muxed.replace(video)
    # Decode the complete output before a manifest can mark it ready.
    run("ffmpeg","-nostdin","-v","error","-i",str(video),"-map","0:v:0","-map","0:a:0","-f","null","-")
    duration=audio_seconds(video)
    description=topic.get("description","")
    if backend=="indicf5":
        description=description.rstrip()+"\n\nNarration generated locally from the creator's own authorized voice recording."
        if len(description.encode("utf-8"))>5000:raise ValueError("Description plus voice disclosure too long")
    manifest={"schema":1,"title":topic["title"],"description":description,"tags":topic.get("tags",[]),
              "video":"video.mp4","captions":"captions.srt","video_sha256":sha256_file(video),
              "topic_sha256":sha256_file(topic_path),"synthetic_voice":backend=="indicf5",
              "target_seconds":topic.get("target_seconds"),"duration_seconds":duration,
              "orientation":topic["orientation"],"scene_count":len(scenes),
              "caption_timing":"estimated phrases; review before publication"}
    p=build/"manifest.json"
    p.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    if topic.get("target_seconds") and abs(duration-topic["target_seconds"])>topic["target_seconds"]*.1:
        print(f"WARNING: actual duration {duration:.1f}s differs from target {topic['target_seconds']}s. Review narration pace/length.")
    if store:
        print(f"Verified final saved: {store.save_final(p)}",flush=True)
    # Final files are enough for delivery; intermediates contain private generated speech.
    shutil.rmtree(work)
    print(f"Video ready for review: {video}\nManifest: {p}\nVideo SHA-256 to approve: {manifest['video_sha256']}\nManifest SHA-256 to approve: {sha256_file(p)}\nActual duration: {duration:.1f}s")
    return p

def parser()->argparse.ArgumentParser:
    p=argparse.ArgumentParser(description="Self-hosted course video builder — no paid voice or upload APIs")
    sub=p.add_subparsers(dest="command",required=True)
    b=sub.add_parser("build",help="Render a lesson locally (never uploads)")
    b.add_argument("--topic",type=Path,required=True)
    b.add_argument("--output-root",type=Path,default=Path("build"))
    b.add_argument("--voice-backend",choices=("indicf5","recorded"),default="indicf5")
    b.add_argument("--model-dir",type=Path)
    b.add_argument("--reference",type=Path)
    b.add_argument("--reference-transcript",type=Path)
    b.add_argument("--recordings",type=Path)
    b.add_argument("--quality",type=int,choices=(360,720,1080),default=1080)
    b.add_argument("--fps",type=int,choices=(24,30),default=24)
    b.add_argument("--allow-model-download",action="store_true",help="Setup only: permit downloading model dependencies; inference remains local")
    b.add_argument("--checkpoint-root",type=Path,help="Opt-in private persistent directory; stores verified rendered scenes and final assets")
    a=sub.add_parser("authorize",help="Authorize official YouTube API on your own computer")
    a.add_argument("--client-file",type=Path,required=True);a.add_argument("--token-file",type=Path,required=True)
    u=sub.add_parser("upload",help="Upload one reviewed build via official YouTube API")
    u.add_argument("--manifest",type=Path,required=True)
    u.add_argument("--approve-sha256",required=True)
    u.add_argument("--approve-manifest-sha256",required=True)
    u.add_argument("--privacy",choices=("private","unlisted","public"),required=True)
    u.add_argument("--audience",choices=("general","kids"),required=True)
    u.add_argument("--expected-channel-id",required=True)
    u.add_argument("--ledger-root",type=Path,default=Path("build/.uploads"))
    u.add_argument("--token-file",type=Path)
    return p

def main(argv=None):
    args=parser().parse_args(argv)
    if args.command=="build":
        build_lesson(args.topic,args.output_root,args.voice_backend,args.model_dir,args.reference,
                     args.reference_transcript,args.recordings,args.quality,args.fps,args.allow_model_download,args.checkpoint_root)
    elif args.command=="authorize":
        from .youtube import authorize
        authorize(args.client_file,args.token_file)
    elif args.command=="upload":
        from .youtube import upload
        upload(args.manifest,args.approve_sha256,args.approve_manifest_sha256,args.privacy,args.audience,args.expected_channel_id,
               args.ledger_root,args.token_file)
    return 0
