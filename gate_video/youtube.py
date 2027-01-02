"""First-party YouTube uploads with explicit content approval and duplicate protection."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import time

from .topic import sha256_file

SCOPES=["https://www.googleapis.com/auth/youtube.upload","https://www.googleapis.com/auth/youtube.readonly"]

def authorize(client_file:Path,token_file:Path)->None:
    from google_auth_oauthlib.flow import InstalledAppFlow
    if token_file.exists():
        raise FileExistsError("Token file already exists; move it to a private backup before reauthorization")
    flow=InstalledAppFlow.from_client_secrets_file(str(client_file),SCOPES)
    credentials=flow.run_local_server(port=0)
    token_file.parent.mkdir(parents=True,exist_ok=True)
    fd=os.open(token_file,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f:f.write(credentials.to_json())
    print("OAuth token saved locally. Keep it private; never commit it.")

def credentials(token_file:Path|None):
    from google.oauth2.credentials import Credentials
    if token_file:
        return Credentials.from_authorized_user_file(str(token_file),SCOPES)
    names=("YOUTUBE_CLIENT_ID","YOUTUBE_CLIENT_SECRET","YOUTUBE_REFRESH_TOKEN")
    values=[os.environ.get(n) for n in names]
    if not all(values):
        raise ValueError("Supply --token-file or configure existing YOUTUBE_* secrets with upload + readonly scopes")
    return Credentials(token=None,refresh_token=values[2],token_uri="https://oauth2.googleapis.com/token",
                       client_id=values[0],client_secret=values[1],scopes=SCOPES)

def approved_video(manifest_path:Path,approved_sha:str,approved_manifest_sha:str)->tuple[dict,Path]:
    if not re.fullmatch(r"[0-9a-f]{64}",approved_manifest_sha) or sha256_file(manifest_path)!=approved_manifest_sha:
        raise ValueError("Manifest metadata differs from reviewed SHA-256")
    manifest=json.loads(manifest_path.read_text(encoding="utf-8"))
    if not re.fullmatch(r"[0-9a-f]{64}",approved_sha):
        raise ValueError("Approval must be the 64-character SHA-256 printed by build")
    # Keep the upload restricted to the MP4 in the approved build directory.
    if manifest.get("video")!="video.mp4":
        raise ValueError("Unexpected manifest video path")
    video=manifest_path.parent/"video.mp4"
    if not video.is_file() or manifest.get("video_sha256")!=approved_sha or sha256_file(video)!=approved_sha:
        raise ValueError("Video bytes differ from the reviewed SHA-256. Rebuild/review before uploading.")
    return manifest,video

def upload(manifest_path:Path,approved_sha:str,approved_manifest_sha:str,privacy:str,audience:str,expected_channel:str,
           ledger_root:Path,token_file:Path|None=None)->dict:
    if privacy not in ("private","unlisted","public") or audience not in ("general","kids"):
        raise ValueError("Choose an explicit privacy and audience")
    if not re.fullmatch(r"UC[A-Za-z0-9_-]{22}",expected_channel):
        raise ValueError("Provide the exact YouTube channel ID (UC...)")
    manifest,video=approved_video(manifest_path,approved_sha,approved_manifest_sha)
    ledger_root.mkdir(parents=True,exist_ok=True)
    record=ledger_root/f"{expected_channel}_{approved_sha}.json"
    if record.exists():
        previous=json.loads(record.read_text(encoding="utf-8"))
        if previous.get("status")=="complete":
            print("This exact video was already uploaded:",previous["url"])
            return previous
        raise RuntimeError("Previous attempt is pending or uncertain. Check YouTube Studio before any manual recovery; do not resubmit.")
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload
    service=build("youtube","v3",credentials=credentials(token_file),cache_discovery=False)
    # Guard against uploading to another channel even if the token authenticates.
    mine=service.channels().list(part="id",mine=True,maxResults=50).execute()
    channel_ids=[i.get("id") for i in mine.get("items",[])]
    if channel_ids!=[expected_channel]:
        raise ValueError("OAuth did not resolve exactly the expected channel. Reauthorize the intended channel.")
    snippet={"title":manifest["title"],"description":manifest["description"],"tags":manifest["tags"],"categoryId":"27"}
    status={"privacyStatus":privacy,"selfDeclaredMadeForKids":audience=="kids",
            "containsSyntheticMedia":bool(manifest.get("synthetic_voice",False))}
    media=MediaFileUpload(str(video),mimetype="video/mp4",chunksize=8*1024*1024,resumable=True)
    req=service.videos().insert(part="snippet,status",body={"snippet":snippet,"status":status},media_body=media)
    # Reserve before any network upload. If the process dies, don't silently duplicate it.
    fd=os.open(record,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f:
        json.dump({"status":"pending","sha256":approved_sha,"privacy":privacy,"channel":expected_channel},f)
        f.flush();os.fsync(f.fileno())
    retries=0;result=None
    try:
        while result is None:
            try:
                progress,result=req.next_chunk()
                retries=0
                if progress: print(f"Uploaded {int(progress.progress()*100)}%")
            except HttpError as exc:
                # Retry only transient HTTP errors on the SAME resumable request.
                if exc.resp.status not in (429,500,502,503,504) or retries>=5:raise
                retries+=1;time.sleep(min(30,2**retries))
        vid=result.get("id")
        if not vid:raise RuntimeError("No video ID returned")
        receipt={"status":"complete","video_id":vid,"url":f"https://www.youtube.com/watch?v={vid}",
                 "sha256":approved_sha,"privacy_requested":privacy,"channel":expected_channel}
        tmp=record.with_suffix(".tmp")
        tmp.write_text(json.dumps(receipt,indent=2)+"\n",encoding="utf-8")
        os.chmod(tmp,0o600);tmp.replace(record)
        print("YouTube accepted upload:",receipt["url"],"(processing may still be in progress)")
        return receipt
    except Exception:
        # Keep pending ledger. The API may have accepted the bytes despite an error.
        print("Upload outcome may be uncertain. Verify YouTube Studio; pending ledger retained.")
        raise
