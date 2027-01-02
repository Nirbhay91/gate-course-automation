"""Local IndicF5 inference; audio and reference text stay on the machine."""
from __future__ import annotations
import os
import re
import subprocess
import wave
from pathlib import Path

SAMPLE_RATE = 24000

def run(*args: str) -> None:
    subprocess.run(args, check=True)

def audio_seconds(path: Path) -> float:
    return float(subprocess.check_output(
        ["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(path)],
        text=True).strip())

def normalize_wav(source: Path, target: Path) -> None:
    run("ffmpeg","-nostdin","-v","error","-y","-i",str(source),"-vn","-ac","1","-ar",str(SAMPLE_RATE),"-c:a","pcm_s16le",str(target))

def split_text(text: str, max_chars: int=220) -> list[str]:
    """Keep sentence boundaries when possible, then split at spaces."""
    if max_chars < 40:
        raise ValueError("max_chars must be >=40")
    out, current = [], ""
    for sentence in re.split(r"(?<=[.!?।])\s+", text.strip()):
        for word in sentence.split():
            if len(word)>max_chars:
                raise ValueError("One spoken token exceeds the model chunk limit")
            candidate = (current+" "+word).strip()
            if len(candidate)>max_chars:
                out.append(current)
                current = word
            else:
                current = candidate
    if current: out.append(current)
    return out

class LocalVoice:
    """Load an audited, local copy of IndicF5 once for a complete lesson."""
    def __init__(self, model_dir: Path, reference: Path, reference_transcript: Path, *, offline: bool=True):
        for p in (model_dir,reference,reference_transcript):
            if not p.exists():
                raise FileNotFoundError(p)
        if not model_dir.is_dir():
            raise ValueError("model_dir must be a local model directory")
        self.reference=reference.resolve()
        self.transcript=reference_transcript.read_text(encoding="utf-8").strip()
        if not self.transcript: raise ValueError("Reference transcript must match actual spoken audio")
        seconds=audio_seconds(self.reference)
        if not 3<=seconds<=60:
            raise ValueError("Use a clean 3–60 second single-speaker reference")
        # Set before importing Transformers. Users must pre-cache required model/vocoder
        # assets during a deliberate setup run. This does not call any inference API.
        if offline:
            os.environ["HF_HUB_OFFLINE"]="1"
            os.environ["TRANSFORMERS_OFFLINE"]="1"
        try:
            from transformers import AutoModel
            import numpy as np
            import soundfile as sf
        except ImportError as exc:
            raise RuntimeError("Install the local IndicF5 environment from README, then retry") from exc
        self.np,self.sf=np,sf
        resolved=model_dir.resolve()
        # Official IndicF5 code resolves its vocabulary by repository ID.
        # Loading the HF snapshot by ID preserves that lookup (including offline).
        from .checkpoint import model_snapshot
        revision=model_snapshot(resolved)
        if revision:
            self.model=AutoModel.from_pretrained("ai4bharat/IndicF5",revision=revision,
                trust_remote_code=True,local_files_only=True,low_cpu_mem_usage=False,_fast_init=False)
        else:
            self.model=AutoModel.from_pretrained(str(resolved),trust_remote_code=True,local_files_only=offline)
        self.model.eval()

    def make(self,text: str,out: Path) -> None:
        arrays=[]
        for chunk in split_text(text):
            audio=self.model(chunk,ref_audio_path=str(self.reference),ref_text=self.transcript)
            audio=self.np.asarray(audio).reshape(-1)
            if audio.dtype==self.np.int16:
                audio=audio.astype(self.np.float32)/32768.0
            else:
                audio=audio.astype(self.np.float32)
            if not audio.size or not self.np.isfinite(audio).all():
                raise RuntimeError("Local model produced empty or invalid audio")
            arrays.append(self.np.clip(audio,-1,1))
            arrays.append(self.np.zeros(int(.12*SAMPLE_RATE),dtype=self.np.float32))
        result=self.np.concatenate(arrays[:-1])
        self.sf.write(str(out),result,SAMPLE_RATE,subtype="PCM_16")

def recorded_audio(directory: Path,index: int,destination: Path) -> None:
    candidates=[directory/f"scene_{index:03d}{s}" for s in (".wav",".mp3",".m4a",".flac")]
    present=[p for p in candidates if p.is_file()]
    if len(present)!=1:
        raise ValueError(f"Provide exactly one recording for scene_{index:03d} (.wav, .mp3, .m4a or .flac)")
    normalize_wav(present[0],destination)
