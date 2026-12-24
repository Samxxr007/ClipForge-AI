# ClipForge AI

Local-first faceless content studio for two original, authorized Shorts/Reels a day. Runs in one Python process with SQLite and FFmpeg; no paid cloud server required.

## Quick start (Windows)

1. Install Python 3.11 or 3.12 and FFmpeg. Verify `py --version`, `ffmpeg -version`, and `ffprobe -version` in a new terminal.
2. Clone: `git clone https://github.com/Samxxr007/ClipForge-AI.git`.
3. Open the folder and double-click `start.bat` (or run `start.sh` via a shell on Linux/macOS).
4. Dashboard: http://127.0.0.1:8765. A terminal must stay running. For Windows automatic startup, create a Task Scheduler task at logon pointing to start.bat in this directory; don't launch two copies.
5. For transcription and real platform uploads, run `.venv\Scripts\python.exe -m pip install -r requirements-optional.txt` (Linux/macOS: `.venv/bin/python`). Faster Whisper downloads its base model on first use; CPU operation is supported.

## One-time setup for low-touch operation

- Add authorized videos to the `inbox` directory. Copy `source.example.json` to a unique JSON filename per candidate clip and fill in actual rights, creator/source, and substantive original commentary. The five requested categories are accepted. Use only footage you own or have permission to edit and commercially distribute; license public-domain/Creative Commons material carefully. The evidence field records your declaration, not an independent legal verification.
- For a bulk catalog, create a JSON array of source manifests and run `python prepare_batch.py catalog.json` (using the virtual environment interpreter). If the commentary is missing, supply verified editorial notes and optionally run Ollama locally with the `llama3.2` model; the batch tool drafts commentary and requires review before publication. No cloud LLM key needed. There is no automatic scraping or acquisition of copyrighted movies, podcast audio, or music.
- Set `keep_audio: true` only when all retained source audio is authorized, and set `audio_authorized: true`. Otherwise videos stay silent; no music or voice is generated. For spoken commentary, import a source video that already contains your authorized narration.
- To bypass per-video review for a batch you have already editorially approved, set `editorial_preapproved: true` and `auto_approve: true` in its manifests. Enable the matching dashboard setting. Audio clips additionally require successful transcription with captions. All outputs must pass technical checks; these do not guarantee factual accuracy, copyright clearance or monetization.
- Enable the production worker in the dashboard. It discovers manifests every 30 seconds, deduplicates using source SHA-256 and clip range, and renders at most two successful videos each local day. The optional CPU Whisper model selects a speech-dense moment unless a start timestamp is supplied. It burns captions and original commentary into 720×1280 H.264 video, preserving the full source frame. This is not active-speaker tracking.
- Preview, approve or reject exceptions in the queue. Approved files remain local until publication is enabled. Failed render jobs can be retried after fixing the underlying issue; changing a source file requires a new valid manifest.

## Connect publishing (one-time account work)

**YouTube:** Create a Google Cloud project, enable YouTube Data API v3, create OAuth Desktop credentials, and save the downloaded JSON as `client_secrets.json` in the project root. Install optional dependencies then execute `python publisher.py auth-youtube` in the virtual environment. Choose the correct channel. Credentials are persisted in ignored local state. Follow Google's OAuth app testing/verification rules; test-mode credentials may expire. The default privacy is **private** for safe testing; set `youtube_privacy` to `public` in your local config.json when ready. The scheduler calls the official resumable upload API at the appointed time.

**Instagram:** Requires an eligible Instagram professional account and a Meta app configured for Facebook Login for Business with appropriate content publishing permissions, account ID, and token. Set `instagram_user_id` and the valid `instagram_graph_version` in config.json. Set the access token in your environment before starting ClipForge, e.g. PowerShell `$env:INSTAGRAM_ACCESS_TOKEN = "YOUR_TOKEN"`. Do not commit or share tokens. The adapter uploads local file bytes via Meta's resumable Reels API, polls for processing, then publishes. Token refresh/renewal is a manual account exception. API availability and permissions depend on app/account configuration.

Enable desired platforms and automatic publication in the dashboard. Default slots: 12:00 and 19:00 Asia/Kolkata. Missed prior-day slots are rescheduled rather than released in a burst. Keep the laptop awake and online. Turning off publishing prevents new uploads, but does not cancel an in-flight upload. If an upload is interrupted or uncertain, the system stops that job and records an exception to prevent duplicate posts; inspect the remote account and reconcile manually instead of repeatedly uploading.

No live account uploads were performed in development. Confirm both adapters using your own accounts and authorized sample content before enabling unattended public publishing. Publishing doesn't guarantee ad revenue or platform eligibility.

API references:
- https://developers.google.com/youtube/data/guides/uploading_a_video
- https://github.com/fbsamples/reels_publishing_apis/tree/main/insta_reels_publishing_api_sample

## Tests

`python -m unittest -v test_studio.py` exercises real FFmpeg output from silent synthetic video, rights validation, duplicate suppression and approval/scheduling, without real posts. Test fixtures are generated in a temporary location.

## Local data & limitations

- `state/studio.db`: queue, errors, receipts. `state/renders/`: exports. `inbox/`: source assets and manifests. Back up these folders privately.
- Keep the server bound to loopback. The dashboard is not a public multi-user web app. Run a single process; no multi-worker mode.
- Automatic generation needs ongoing authorized source material and editorial inputs. Local AI drafting is optional; unreviewed drafts are not auto-published. No automatic rights verification, trend crawler, speaker tracking or account analytics yet. Dashboard counts are actual production metrics, not estimated views or income.
- No paid subscription required for local video processing; optional models need disk space and compute. Platform and account requirements still apply.

## Automatic discovery + Gemini (v1.1)

1. Visit https://aistudio.google.com/apikey, sign in, and create an API key for an eligible free-tier project. Google AI Pro via Jio is a consumer subscription; it does not include developer API billing or paid API quotas. Do not enable paid billing if the goal is zero API charges. Confirm model availability and quotas in your own AI Studio project. Default model: `gemini-3.5-flash-lite`, configurable in config.json. In PowerShell, set `$env:GEMINI_API_KEY = "YOUR_KEY"` before running `start.bat` (never upload the key to GitHub).
2. Enable **Production worker** and **Automatic media discovery**. The worker automatically rotates Comic lore, Movie commentary, Movie podcasts/interviews (related archive portraits only) and Cinema secrets, finds new media using the Wikimedia Commons API, filters to explicit public-domain, CC0 or commercially reusable CC BY metadata, generates and screens short commentary with Gemini, downloads the asset, prepares a silent vertical video, and records its source and attribution.
3. Enable both **Approve AI-screened discoveries** and **Preapproved source auto-approval** only if you accept the remaining risk of licensing metadata or model errors. A second model pass is not legal verification or independent factual confirmation. A failed screen requires review. Enable publication and select authorized platforms once your private tests succeed. With these switches active, eligible discovered media requires no daily manual uploads or approval; exceptions are displayed.
4. The system limits acquisition to four attempts per local day and up to three Gemini requests per attempt shared across ranked candidates (one length-repair retry or a second candidate after an early editorial rejection, with a separate editorial screen), with at least 20 minutes between attempts. Daily production remains capped at two. If no suitable source exists, it skips rather than fabricating a source or downloading protected clips. Keep the machine awake and the worker running.

The discovery engine is deliberately conservative: no arbitrary movie/podcast scraping; externally sourced moving images are restricted to explicitly silent, old public-domain archival films, and still images are animated and captioned without generated speech/music. Actual modern film scenes, comic panels, podcasts and interviews still require appropriately authorized local files via the inbox. The software cannot guarantee that Commons labels clear separate rights or platform monetization. All generated videos include source/creator/credit/license details in the description. Live API and publication testing require your credentials and internet access.

Model reference: https://ai.google.dev/gemini-api/docs/models
Media API: https://www.mediawiki.org/wiki/API:Imageinfo

## Original starter library (no external media or API calls)

If Commons has no eligible source or the editorial model rejects all candidates, the worker can prepare an original silent cinema/comics explainer from a finite library of eight distinct editorial scripts and geometric illustrations. These are not excerpts from movies, interviews or comic books. They require manual approval even with auto-approval enabled. Existing starter manifests are skipped and the production daily cap still applies. Once this library is exhausted, the application needs new authorized sources or successful archive discovery.

For an immediate offline test, stop the server and run `.venv\Scripts\python.exe originals.py --count 2` (Linux/macOS: `.venv/bin/python originals.py --count 2`), then restart the production worker. This seeds the inbox only; publication still depends on review and platform configuration.
