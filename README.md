# Minute · RAG-Based AI Meeting Knowledge Assistant

Minute can join a supported Google Meet as a separate assistant and transcribe the discussion after admission. The host can also share a Meet tab or upload a recording. Participants with recap access can read the timestamped transcript, inspect English translations, and ask questions by text or voice. Each supported answer links back to the transcript. Inference runs on the Windows host.

## Try the prepared workspace

From the project root in PowerShell, start the app with the command below. The prepared workspace includes the Python environment, built dashboard, Chromium, Whisper weights, and local Ollama models in Git-ignored directories.

```powershell
.\scripts\start.ps1
```

Open the dashboard address printed by the script (normally [localhost on port 8000](http://127.0.0.1:8000)) and choose **Create an account**. [FastAPI Swagger UI](http://127.0.0.1:8000/docs) lists the REST operations. Startup checks that Ollama has the configured chat and embedding models and runs a sample embedding. If the desktop service is missing a model, Minute starts a private loopback Ollama process with the bundled model store. That process closes when Minute exits. Use a single FastAPI worker. The worker owns the capture leases, guest browsers, and CPU inference lock.

### A short interview demo

1. Generate a synthetic recording with the command below, or use your own consented recording.
2. Choose **Upload a recording** on the dashboard, give the session a title, select the WAV, confirm consent and submit. Enter the original meeting date for a historical recording.
3. Watch the session progress from transcription to indexing. Open the transcript and summary, then follow a summary timestamp.
4. Choose **Ask about meeting** and ask **When will the website launch?** The sample says Friday. Click the source to inspect the actual words. Ask **Who will prepare the release notes?** to check the assignment against the transcript.
5. Open **Meeting history**, filter by title or UTC date, and reopen the session. Use **Settings** to change the speech model, generation model, translation, capture interval or retention for subsequent jobs.

```powershell
powershell.exe -NoProfile -File .\scripts\sample-audio.ps1
```

The prepared demo recording is `.runtime/qa/release-plan.wav`. The generator uses Windows desktop speech synthesis and writes a synthetic fixture locally. A voice installed on a different machine can change segment timing and recognition.

## Fresh Windows setup

Use 64-bit Python 3.12, Node.js 22 with npm, and [Ollama for Windows](https://ollama.com/download/windows). Allow disk space for Python wheels, Chromium and model weights. Internet access is needed for initial downloads and Google Meet. Local recording analysis works offline after all weights are present.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-lock-windows.txt
Copy-Item .env.example .env
Push-Location frontend
npm.cmd ci
npm.cmd run build
Pop-Location
.\.venv\Scripts\python.exe -m playwright install chromium
```

The lock file records the tested Windows environment. The top-level dependency ranges are in `backend/requirements.txt`. PyAV includes FFmpeg decoding libraries for WAV, MP3, M4A, MP4, WebM, Ogg, AAC and FLAC.

Start Ollama from the Windows app or run `ollama serve` in a separate terminal. Pull the models from a terminal connected to that instance.

```powershell
ollama pull llama3.2:3b
ollama pull nomic-embed-text
ollama pull qwen2.5:1.5b
```

Llama 3.2 is the requested default and uses the Llama Community License. For an Apache-2.0 generation model, select `qwen2.5:1.5b` in **Settings** or set `OLLAMA_MODEL=qwen2.5:1.5b` in `.env` before starting a fresh account. All three models run locally. Model licenses apply separately from application code. [Meta model license](https://github.com/meta-llama/llama-models/blob/main/models/llama3_2/LICENSE) · [Qwen model card](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct)

Warm the tiny Whisper model for offline use, then run the app.

```powershell
.\.venv\Scripts\python.exe -c "from backend.config import MODEL_DIR; from faster_whisper import WhisperModel; WhisperModel('tiny', device='cpu', compute_type='int8', download_root=str(MODEL_DIR))"
.\scripts\start.ps1
```

To start FastAPI directly with an already-running Ollama service, run `.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000` from the project root.

For frontend development, keep FastAPI running and start Vite in another terminal. Vite proxies both REST and WebSocket traffic to port 8000.

```powershell
cd frontend
npm.cmd run dev
```

## Architecture and implementation modules

| Module | Source | Normal entry point |
| --- | --- | --- |
| Authentication and storage | `backend/auth.py`, `database.py`, `schemas.py`, `config.py`, `main.py` | Register and sign in. Argon2id hashes passwords. Random bearer tokens expire after 12 hours. SQLite stores token digests and enforces foreign keys. |
| Recording ingestion | `backend/routes/meetings.py`, `services/jobs.py`, `services/audio.py` | Upload a file. FastAPI returns 202. The worker decodes bounded windows, transcribes and commits timestamped speech. The session reports silence, invalid audio or service errors. |
| Multilingual processing | `backend/services/audio.py` | Detect the language of each short audio window, keep original words and translate non-English segment audio with Whisper's offline English translation task. |
| Retrieval and summaries | `backend/services/knowledge.py` | Sentence-aware per-segment chunks → Nomic embeddings → persistent cosine search in Chroma → LangChain prompt and local Ollama generation. Summary generation reads the whole transcript in bounded batches. |
| React workspace | `frontend/src/App.jsx`, `api.js`, `components/`, `pages/`, `style.css` | Overview, session creation, live transcript, searchable history, details, cited chat and preferences. |
| Live audio | `chrome-extension/`, `backend/routes/live.py`, `frontend/src/hooks/useLiveTranscript.js` | Pair a manually joined Meet tab. The offscreen AudioWorklet sends 16 kHz mono PCM over a local WebSocket. The backend acknowledges each chunk after processing. The viewer receives newly committed transcript segments over its authenticated WebSocket and resumes from its last segment ID after reconnection. |
| Recap access | `backend/routes/sharing.py`, `frontend/src/components/MeetingSharing.jsx` | Create, redeem or revoke a private single-use code. |
| Guest automation | `backend/services/bot.py`, `backend/routes/live.py` | Launch a visible Playwright guest, confirm both media controls are off, request admission, capture its audio on Windows and prepare the recap on leave. |
| Integration and regression tests | `backend/tests/`, `scripts/sample-audio.ps1` | Run the fast suite, then opt in to actual model and browser tests below. |

SQLite stores users, sessions, meetings, transcripts, summaries and chat history. Management operations require ownership. Recap reads and chat retrieval also allow authenticated recipients with a redeemed grant for a completed meeting. The vector store records user ID, meeting ID, transcript ID and timestamp bounds. Incremental indexing uses stable vector IDs and upserts before marking SQL rows indexed. Retrieval filters vectors by the meeting IDs authorized in SQL, checks the returned IDs against SQL, and matches the model's quoted evidence to stored transcript text before exposing a timestamped citation. A chat with insufficient evidence returns an explicit fallback. A saved recap is current only while its recorded last transcript ID matches the meeting. A legacy recap whose coverage cannot be verified can be regenerated from the transcript. Schedule questions check the transcript in chronological order so confirmed changes supersede earlier dates for the same task.

The built-in date filters understand *yesterday* in UTC, *last meeting*, *last two meetings*, and queries such as *the meeting on May 15*. The meeting selector provides explicit scoping. Speakers are labeled **Unknown speaker**. Named responsibilities should appear only where the conversation supplies them.

## Authorized Google Meet capture

### Browser capture

For a code-free session, open the meeting in Minute and select **Record Meet tab**. Choose the actual Meet tab in the browser picker and enable **Share tab audio**. To include your own voice, select the microphone checkbox before opening the picker. This captures your microphone independently of the Meet mute control. Keep Minute open. Use **End meeting** or the browser's **Stop sharing** control when the discussion ends. The browser requires localhost or HTTPS for this permission-based flow.

The installed Chrome extension remains available under **More options**:

1. In Chrome 116 or later, open `chrome://extensions`, enable **Developer mode**, choose **Load unpacked**, and select the project's `chrome-extension` directory.
2. Inform participants and obtain the required consent. In Minute choose **Join meeting → Browser capture**, enter the exact Meet link and confirm consent.
3. Open the corresponding Meet tab in Chrome and join normally. In Minute select **Pair capture extension** and copy the three-minute, single-use code.
4. Return to the **Meet tab**, click the extension, paste the code, confirm consent and click **Start capture**. The extension shows a recording badge and preserves normal tab playback.
5. Watch the live page. Use **Stop capture** in the extension or **End meeting** in Minute. The extension flushes its buffered audio before finalization. The backend generates a summary after processing completes.

Chrome supplies audio played by the selected tab. A participant's local microphone often does not play back through that tab, so their own voice may be absent. Use a consented recording that contains the complete mix when all voices are needed. Browser capture runs on the same computer as FastAPI. The extension pairing code includes the local port when Minute uses an alternate port. Each chunk adds acquisition time plus CPU inference time. The extension bounds its backlog and reports interruption if the local model falls behind. Re-pair after a lost connection. [Chrome tab capture](https://developer.chrome.com/docs/extensions/reference/api/tabCapture) · [Offscreen documents](https://developer.chrome.com/docs/extensions/reference/api/offscreen)

### Guest bot

1. Open your Meet as the host and share its ordinary link with your friends.
2. In Minute, open **Join meeting**. If your Meet requires sign-in, expand **Set up an assistant account**. Enter a separate Google email with access to the meeting, choose **Connect assistant account**, sign in to that account in the setup window, then close the setup window. Minute keeps a separate browser profile for each assistant email on this computer. You can also change the email in **Settings**.
3. Paste the same Meet link, confirm everyone has agreed to recording, and choose **Invite assistant**. Your existing host call stays open. If you still need to open the host tab, select **Also open Meet for me** before inviting the assistant.
4. Watch the host's Meet window. If a request appears, admit the assistant. A signed-in assistant appears under its Google display name. For clarity, choose a dedicated account named **AI Meeting Assistant (recording)**. Wait for **Recording in progress** in Minute before beginning the discussion. **Copy Meet link for friends** copies the ordinary joining link.

After admission, Windows captures audio from the dedicated guest browser. Minute transcribes successive windows with a one-second overlap while recording continues. At call end it processes the final partial window, indexes the transcript and creates the recap. The guest continues through toolbar changes and waits for a post-call screen, departure from the meeting page, or the organizer’s **End meeting** action. Use **End meeting** if Google keeps the guest connected after everyone leaves. [Windows application loopback](https://github.com/microsoft/Windows-classic-samples/blob/main/Samples/ApplicationLoopback/README.md)

If Meet offers **Switch here**, the selected Google account is already in the call. Minute stops and offers account setup on the same meeting page. Connect a separate account, close its setup window after sign-in, then choose **Sign-in complete · Invite assistant**. The host and organization control whether a participant can enter directly, request admission, or be blocked. For a blocked call, **Record Meet tab** offers a consent-based alternative. [Google Meet access settings](https://support.google.com/meet/answer/9302870?hl=en)

### A teammate who missed the meeting

1. After the meeting, choose **Create teammate invite → Copy invite link**. Send the link privately to the intended teammate. Each invite is redeemable by one account within 24 hours.
2. The teammate opens the link on the **same Minute server**, signs in and chooses **Open recap**. When sharing across devices, copy the link from the team's reachable server address.
3. They can read the transcript, open timestamps and select **Ask about meeting**. Try *Summarize this meeting* or *When will the website launch?* The recap uses the stored summary and supporting segments. Follow-up questions retrieve meeting evidence.
4. **Revoke access** removes that grant. The recipient's subsequent reads and chat-history requests check current permissions. Only the organizer can manage recordings or issue invites.

For a voice question, choose **Dictate question**, allow microphone access, speak, and choose **Finish dictation**. Faster-Whisper fills in the question locally. Check the words and press **Send**. Choose **Listen to answer** to hear the answer with a local browser voice or the Windows host's offline speech synthesizer. Dictation needs localhost or HTTPS and stops after 30 seconds.

For a two-laptop demo on a trusted private LAN, first connect the assistant account through localhost on the organizer's Windows PC. Before the meeting, stop the local server and run `.\scripts\start.ps1 -TeamAddress 192.168.1.20`, replacing the example with the PC's private IPv4 address from `ipconfig`. Both people then open the team address printed by the script. This opt-in LAN mode uses HTTP. Use an HTTPS reverse proxy or an authenticated SSH tunnel for access beyond a trusted demo network. Keep the host running and reachable. The manual Chrome extension expects a loopback address, so use **Invite assistant** in LAN mode.

Google controls sign-in, CAPTCHA, admission, organization policy and available guest controls. A changed interface or missing media-state confirmation causes the guest to stop and display a fallback. The automated tests use a local admission fixture. A live Google-hosted call requires a real organizer and participant consent.

## Resource use and persistence

- Default settings use tiny multilingual Whisper, CPU int8, four inference threads, eight-second live chunks, and a one-second overlap. Word midpoint filtering removes left-context words already committed by the previous chunk. Detection operates at window granularity. Mixed speech and short segments can be misrecognized.
- The shared inference lock serializes CPU-heavy work within the app. Whisper is released before embedding or generation. Ollama requests use zero keep-alive, a bounded generation context, and CPU inference. Long recordings and larger models take longer. [Faster-Whisper CPU support](https://github.com/SYSTRAN/faster-whisper)
- `storage/meetings.sqlite3` holds relational data. `storage/chroma_db/` holds vectors. `storage/models/` caches Whisper. Retained source audio lives under `storage/recordings/<meeting-id>/`. Source audio retention defaults to off. Uploaded temporary files are removed when jobs finish.
- `.env.example` lists storage, model, CORS, upload and duration settings. `DATABASE_URL` supports another SQLAlchemy database. For a fresh PostgreSQL database install the matching driver, configure the URL, and start the API. Existing SQLite data requires an explicit migration.
- Use the loopback address for this local project. A shared deployment would require TLS, a durable worker queue, a schema migration plan and deployment-specific access controls. Secrets, virtual environments, models, recordings, databases and browser profiles are excluded from Git.

## Verification

The suite includes checks for guest admission, dedicated-process recording, invite redemption, read-only access, revocation and cited answers. It exercised Llama 3.2 through the API and Qwen 2.5 through the React upload-to-citation workflow. Chromium verified the cited segment highlight, responsive navigation, extension consent gate, and guest admission on a local fixture. The PCM streaming test used real audio, Faster-Whisper, Nomic embeddings, Chroma and Ollama. The external Google Meet session and its actual tab audio still need an organizer-approved live check.

```powershell
.\.venv\Scripts\python.exe -m pytest backend\tests -q
```

To include real inference and Chromium, generate the synthetic fixture, ensure Ollama is running with the two default models, build React, and install the browser. The tests create a temporary SQL database and vector store. The real inference assertions cover the Friday launch answer, the cited source, reindexing, account isolation, deletion, chunked PCM ingestion and summary creation.

```powershell
powershell.exe -NoProfile -File .\scripts\sample-audio.ps1
$env:MEETING_TEST_AUDIO = (Resolve-Path '.runtime\qa\release-plan.wav').Path
$env:WHISPER_MODEL_DIR = (Resolve-Path 'storage\models').Path
$env:MEETING_BROWSER_TEST = '1'
$env:MEETING_GUEST_AUDIO_TEST = '1'
# Optional, after pulling Qwen: exercise both supported generation options.
$env:MEETING_UI_MODEL = 'qwen2.5:1.5b'
.\.venv\Scripts\python.exe -m pytest backend\tests -q
```

On the 7.7 GiB Windows test host, the tiny model transcribed a 9.36-second English sample in 3.34 seconds with a measured peak working set of about 252 MiB for that ASR run. A Hindi sample produced original and translated segments, but both tiny and base missed a spoken deadline. Check important assignments and dates against the original audio. These measurements describe short test clips. Full pipeline latency also includes model loading, indexing and generation.

## Troubleshooting

| Symptom | Action |
| --- | --- |
| Transcript saved, indexing or summary pending | Check the local Ollama service and installed model names. Use **Index pending segments** or **Generate** in meeting details. Chat also indexes pending rows. |
| Guest browser cannot open | Install Playwright Chromium with the setup command. On a machine with Google Chrome installed, `BOT_CHANNEL=chrome` selects it. |
| Pairing fails | Confirm the active Meet link matches the session, the local server is running on the address printed at startup, and the code is unused and less than three minutes old. |
| Unexpected speech or missing translations | Check the original transcript and audio. Try base for subsequent recordings. Very quiet, overlapping or code-switched speech is difficult for small models. |
| Service stopped during capture | Reopen the meeting. Committed segments survive restart. Create a fresh pairing for subsequent audio or retry the upload. |
