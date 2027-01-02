# Gate / DSA Course Video Automation

Build educational videos on **your own machine** or an interactive **Google Colab**
cloud VM, with your recorded voice or speech generated from your authorized
reference sample. Generate
original diagrams, Java code panels, animated array/pointer states and MP4
exports. Upload the reviewed file directly to YouTube using the official data
API; no vidIQ, ElevenLabs, cloud TTS/inference service or paid publishing API is
needed. CPU/GPU compute, storage, internet for software downloads and YouTube
authorization are still required.

## Safety and ownership

This repository is public. **Never commit voice recordings, reference
transcripts, OAuth secrets/token files, generated videos, model caches or
credentials.** Store them in private folders outside the checkout. Only clone
your voice or that of someone who explicitly authorized it. The model runs
inside the selected machine (a private local computer or an ephemeral Colab VM);
the speech sample is not submitted to a hosted voice inference API. Colab is a
third-party cloud environment, so it is not equivalent to local-only privacy.

This upgrade replaces the old repeated cron-based workflow with owner-only,
manual dispatch on the trusted default branch and a dedicated self-hosted
runner. Build does **not** upload. Upload is a separate, explicit step with
reviewed video and manifest SHA-256, destination channel, privacy and audience. Retain your prior
YouTube upload IDs; nothing in the build command changes a channel.

## 0. No laptop installation: Google Colab (interactive free tier)

[![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Nirbhay91/gate-course-automation/blob/master/notebooks/gate_video_colab.ipynb)

Use the [notebook](notebooks/gate_video_colab.ipynb) if you cannot install
software on Windows. The default project is the existing **Remove Duplicates
from Sorted Array** 27-scene, roughly ten-minute Hinglish Java lesson.

1. Open the notebook with a personal Google account in a browser permitted by
   your employer. Select Runtime → Change runtime type → **T4 GPU** (free
   availability varies). No local installation or self-hosted runner is needed.
2. Read and accept the [IndicF5 model access conditions](https://huggingface.co/ai4bharat/IndicF5)
   if you agree. Store your model-read Hugging Face token in Colab Secrets as
   `HF_TOKEN`; enable access for this notebook, or use its hidden token prompt.
   Never paste tokens into source code or GitHub.
3. Run the setup cells individually. They clone the reviewed merged branch (or an exact chosen commit)
   and print its revision, install an isolated Python 3.10/FFmpeg/CUDA environment in the VM,
   and download the official model. Review the upstream package and model code
   before trusting it. The model revision is pinned. To enable persistence, type
   `SAVE PRIVATE SCENES` in cell 1 and authorize your personal Google Drive.
   Do not use a shared folder or a work account. Set
   `USE_DRIVE_CHECKPOINTS = False` to avoid Drive storage.
4. Upload a 3–60 second clean recording **of your own authorized voice** and
   optionally a UTF-8 text file of the exact words spoken (or enter the exact
   transcript in the hidden prompt). The reference remains in the temporary
   Google VM, not the public repository.
5. Generate/download the two-scene preview, listen for voice similarity and
   technical-word pronunciation, and only then type `BUILD FULL VIDEO` to
   generate the 27 scenes. Default is 720p; 1080p is optional.
6. Download the ZIP containing the MP4, estimated SRT and manifest. Check the
   full lecture and duration; the 600-second target is not an exact guarantee.
   Publish only the reviewed video using YouTube Studio. The existing separate
   API uploader is unchanged; this notebook does not perform OAuth or upload.
7. Clear outputs, then disconnect/delete the runtime. Never share a notebook
   containing personal voice data, media outputs or credentials.

Colab free compute and session lengths are **not guaranteed**. With Drive
checkpoints enabled, the full render writes each completed scene to
`MyDrive/CSPathshalaPrivate/gate-video-checkpoints/<lesson>/<job-hash>/`
and verifies its SHA-256 before marking it complete. On reset, rerun setup,
upload the identical reference and transcript, review a fresh preview, and use
the same full quality. Valid scenes are reused; missing or corrupt scenes are
rebuilt. A changed script, recording, transcript, model revision, settings or
generator creates a different job. The final MP4, SRT and manifest are also
saved and can be recovered from the `final/` folder with its checksum marker.
Only rendered clips and the final review assets are persisted; do not share
the Drive folder because the clips contain your synthetic voice. Keep the
original recording and transcript separately under your own control. The
preview is intentionally regenerated to warm the fresh runtime's vocoder.
Use one runtime per checkpoint job; don't delete the folder while rendering.
Drive sync is best effort: a reset during a save can lose the in-progress scene.
If Drive is full or unavailable the build stops instead of silently losing
checkpoint protection. Delete checkpoints manually when no longer needed.
Existing local CLI builds are unchanged unless `--checkpoint-root PATH` is
provided. No raw voice, standalone narration, token or model is copied there.
Do not attempt to keep a free runtime alive unattended. See the
[official Colab FAQ](https://research.google.com/colaboratory/faq.html).
The notebook never purchases compute or calls a paid voice service.
The dependency setup and actual gated-model GPU inference should be tested
with a short preview on your own permitted Colab session before relying on it.

## 1. Install local prerequisites

Linux/macOS recommended (the runner workflow uses Bash). Install Python 3.10
for IndicF5 compatibility, FFmpeg/ffprobe, Git and DejaVu Sans fonts. On Ubuntu:

~~~bash
sudo apt-get install ffmpeg fonts-dejavu-core
python3.10 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
~~~

For actual recordings mode these base dependencies suffice. For local clone
mode, create a separate environment if dependency conflicts occur and install
the open-source IndicF5 package following its
[official setup](https://github.com/AI4Bharat/IndicF5). For example:

~~~bash
pip install "git+https://github.com/AI4Bharat/IndicF5.git"
~~~

Obtain the [IndicF5 model files](https://huggingface.co/ai4bharat/IndicF5) once
from the official publisher, review the model terms and any access conditions,
and download them to a private local directory. Keep a pinned, reviewed
snapshot; the Transformers custom model loader must execute the trusted local
model code (`trust_remote_code=True`). Do not point it at an arbitrary
model archive from unknown sources. Cache any required vocoder/model assets
during setup. If necessary run a first small sample with
`--allow-model-download` (downloads dependencies, **not** hosted speech
inference); routine builds use offline model loading. Hardware and dependencies
vary, so verify a small sample first. IndicF5 supports Hindi; mixed English
technical terms may need phonetic Hindi spellings. Review similarity,
pronunciation and model license/terms before publication. The repository does
not guarantee clone quality or real-time render speed.

Prepare a clear 3–60 second single-speaker reference audio file and a UTF-8
text file of the **exact words spoken in it**. WAV (mono, 24 kHz) is recommended.
Do not invent the transcript. Both files remain local and private.

## 2. Build the first 10-minute lecture

`topics/remove_duplicates_10min.json` is a 27-scene Hinglish lesson derived
from the creator's DSA notes: brute force, LinkedHashSet, optimized two pointers,
all dry-run states, Java code, edge cases and complexity. The target is about
10 minutes; actual speech determines the final duration.

~~~bash
python -m gate_video build \
  --topic topics/remove_duplicates_10min.json \
  --output-root "$HOME/gate-private/build" \
  --voice-backend indicf5 \
  --model-dir "$HOME/gate-private/models/IndicF5" \
  --reference "$HOME/gate-private/voice/reference.wav" \
  --reference-transcript "$HOME/gate-private/voice/reference.txt"
~~~

If you prefer your **actual recorded voice** and no cloning model, put one
recording per scene in a private directory, named
`scene_001.wav`, `scene_002.wav`, etc. MP3/M4A/FLAC are also accepted (exactly
one file per scene). Build with:

~~~bash
python -m gate_video build --topic topics/remove_duplicates_10min.json \
  --output-root "$HOME/gate-private/build" --voice-backend recorded \
  --recordings "$HOME/gate-private/recordings"
~~~

The old `topics/lesson1.json` remains compatible (portrait slides). Use
`--quality 720` for faster output or `--quality 360` for a low-resolution test;
default is 1080 (1920×1080 landscape or 1080×1920 portrait). Output per build:

- `video.mp4` (H.264/AAC, 24 fps by default, selectable subtitle track)
- `captions.srt` (estimated phrase timing from the script; **review before use**)
- `manifest.json` (exact video SHA-256, metadata, actual duration, source hash)

Each build has a unique directory and does not overwrite a reviewed video.
A completed file is decoded to check for media errors. The actual duration
is reported; it is not forced to 10 minutes by distorting audio or padding
silence. The renderer supports technical visuals without relying on image
or video-generation services. The separate SRT is not automatically published.

## 3. Direct upload to your own channel

Create your own Google Cloud project, enable YouTube Data API v3, configure
OAuth consent, and create a Desktop OAuth client. Download the client JSON
to a private folder. See Google's
[official upload guide](https://developers.google.com/youtube/data/guides/uploading_a_video).

Authorize locally; select the exact intended YouTube channel. The script
uses upload and readonly scopes so it can verify the channel before upload:

~~~bash
python -m gate_video authorize \
  --client-file "$HOME/gate-private/client_secrets.json" \
  --token-file "$HOME/gate-private/youtube-token.json"
~~~

**Watch the MP4, inspect its metadata and captions, and decide privacy and
audience before any upload.** Use the exact manifest path and SHA-256 printed
by the build:

~~~bash
python -m gate_video upload \
  --manifest "$HOME/gate-private/build/remove-duplicates-sorted-array/BUILD_ID/manifest.json" \
  --approve-sha256 REVIEWED_VIDEO_SHA256 \
  --approve-manifest-sha256 REVIEWED_MANIFEST_SHA256 \
  --privacy unlisted --audience general \
  --expected-channel-id YOUR_YOUTUBE_CHANNEL_ID \
  --ledger-root "$HOME/gate-private/build/.uploads" \
  --token-file "$HOME/gate-private/youtube-token.json"
~~~

Choose `public` only when you intend public publication; use the appropriate
audience (not all education videos are directed to children). The uploader
declares synthetic voice based on the build manifest, checks the current
channel, verifies the exact file hash, and uses resumable upload. A central
ledger prevents duplicate submissions of the same video to the same account.
If an attempt is pending/uncertain, check YouTube Studio before any manual
recovery. Do not erase the ledger to force a duplicate. A returned video ID
means YouTube accepted the upload, not that processing is already complete.

Alternatively retain the existing `YOUTUBE_CLIENT_ID`,
`YOUTUBE_CLIENT_SECRET` and `YOUTUBE_REFRESH_TOKEN` as private environment
variables (not files in Git). Earlier upload-only tokens need reauthorization
with both scopes to verify the destination.

## 4. GitHub Actions (optional, no hosted inference)

Run the generator either manually on your machine or on a **dedicated
self-hosted** GitHub Actions runner with label `gate-video`. Configure this
machine from your repository's Settings → Actions → Runners. Do not enable
PR/fork execution on a public repository's self-hosted runner. Use a dedicated
non-admin account, and install/setup the private model environment first.
The owner-only, default-branch workflow has no PR triggers, no cron and
does not send MP4s to GitHub artifact storage. Prefer a local-only manual
command if you do not want a runner.

Add repository variables (paths on that runner, not uploaded file contents):
`GATE_PYTHON` (absolute Python executable), `GATE_BUILD_ROOT` (absolute
private folder outside checkout), `GATE_MODEL_DIR`, `GATE_REF_AUDIO`,
`GATE_REF_TRANSCRIPT`, `GATE_RECORDINGS_DIR` (only for recorded mode),
`GATE_TOKEN_FILE` (optional private token path). For upload only, the
existing OAuth secret environment variables are accepted if no token file
is provided. Never put a credential value or voice transcript in a
repository variable.

Use Actions → Self-hosted course videos → Run workflow → **build** first.
Inspect the local output (path printed in run log). Separately dispatch
**upload** with the relative manifest path, reviewed video and manifest SHA-256, exact channel,
privacy and audience. The runner must be online. No automatic publishing is
enabled in the upgrade.

## 5. Author another topic

Copy the sample topic JSON. Include `title`, `description`, `tags`, `slug`,
`orientation`, and a list of `scenes`. A scene contains `heading`, `body`
(text or bullets), `narration` (what the voice actually reads), and optionally
a `visual`:

| Kind | Fields |
| --- | --- |
| text | show body in a large panel |
| array | values, prefix (count), pointers (label → index), detail |
| code | lines, highlight (zero-based line indices) |
| compare | columns, rows |
| flow | nodes, active index |

Any visual can contain `steps` of state overrides with optional positive
`weight` and `label`; the renderer divides narration duration among those
steps, so pointers and data change over time. For exact step-to-voice timing
split into multiple scenes. Text fitting errors fail the render rather than
silently crop code. Original diagrams are created locally. Captions use
estimated phrase timings, not forced alignment.

~~~bash
python -m unittest discover -s tests -v
~~~

The automated tests use synthetic silence only as a temporary test fixture;
they do not upload or generate a clone. Verify the actual model on your own
hardware using an authorized voice sample before relying on it.
