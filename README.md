# 🎙️ Minute — AI Meeting Assistant

Upload a meeting recording (audio or video) and get back a full transcript,
an executive summary, key decisions, extracted action items with owners
and deadlines, and a polished downloadable PDF report — all in one place.

Built as a "studio console" rather than a generic dashboard: a dark
control-room UI, brass VU-meter accents, a warm paper-ledger transcript
view with tape-counter timestamps, and an animated waveform divider —
because the app's whole job is *listen, then put it on paper*.

## How it works

```
Audio/Video upload
      │
      ▼
ffmpeg  ──────────────►  extracts audio track from video (if needed)
      │
      ▼
Whisper (local) ───────►  speech-to-text with per-segment timestamps
      │
      ▼
OpenAI / Gemini ───────►  one structured JSON call returns:
      │                   summary, key decisions, action items
      │                   (task / owner / deadline / priority)
      ▼
SQLite ────────────────►  meeting + action items saved to history
      │
      ▼
ReportLab ─────────────►  on-demand PDF export of the full report
```

## Project structure

```
minute-ai-meeting-assistant/
├── app.py                   # Streamlit UI — pages, tabs, session state
├── config.py                 # env-driven settings + theme tokens
├── core/
│   ├── audio_utils.py        # upload handling, ffmpeg audio extraction
│   ├── transcriber.py         # Whisper wrapper (lazy-imported)
│   ├── summarizer.py           # OpenAI/Gemini strategy pattern + prompt
│   ├── database.py              # SQLite: meetings + action_items tables
│   └── report_generator.py       # ReportLab PDF export
├── assets/style.css           # the "studio console" theme
├── data/                       # SQLite DB + temp uploads live here (gitignored)
├── requirements.txt
└── .env.example
```

## Setup

1. **Install ffmpeg** (required for video uploads and Whisper):
   - macOS: `brew install ffmpeg`
   - Ubuntu/Debian: `sudo apt install ffmpeg`
   - Windows: [ffmpeg.org/download](https://ffmpeg.org/download.html)

2. **Install Python dependencies:**
   ```bash
   python -m venv venv
   source venv/bin/activate        # Windows: venv\Scripts\activate
   pip install -r requirements.txt
   ```
   Whisper + torch are the heaviest install — that's expected. If you only
   want to try the UI first, you can skip them; the app will run and simply
   show a friendly message when you try to process a meeting.

3. **Set up your API key(s):**
   ```bash
   cp .env.example .env
   # then edit .env and add your OpenAI or Gemini key
   ```
   You can also paste a key directly into the sidebar at runtime — it's
   only kept for the current session, never written to disk.

4. **Run it:**
   ```bash
   streamlit run app.py
   ```

## Deploying to Streamlit Community Cloud

The free tier gives you roughly 1GB RAM, CPU only, and apps sleep after
inactivity — plenty for this app, with one adjustment:

1. **Push this folder to a GitHub repo** (public, for the free tier).
2. On [share.streamlit.io](https://share.streamlit.io), create a new app
   pointing at `app.py` in that repo.
3. **`packages.txt`** is already included — Streamlit Cloud reads it
   automatically and installs `ffmpeg` at build time.
4. **Add your keys via the dashboard**, not a committed file: App settings →
   Secrets → paste the contents of `.streamlit/secrets.toml.example`
   (filled in with your real keys). `config.py` checks `st.secrets` first,
   then falls back to `.env` for local runs — no code changes needed.
5. **Switch the transcription backend for the cloud.** In your secrets, set:
   ```toml
   TRANSCRIPTION_BACKEND = "OpenAI Whisper API"
   ```
   This skips the local Whisper model entirely, so you can also delete
   (or comment out) `openai-whisper` and `torch` from `requirements.txt`
   before pushing — that keeps the build fast and well inside the free
   tier's memory limits. Local Whisper still works great when you run the
   app on your own machine; it's really only the shared, resource-capped
   free tier where the hosted API is the better fit.

**One limitation to know:** the SQLite database (`data/minute.db`) lives on
the app's local disk, which is **ephemeral** on Streamlit Cloud — it resets
whenever the app redeploys or restarts after being asleep. Meeting history
persists during a session and across short idle periods, but don't rely on
it as permanent storage for a portfolio demo. (Worth mentioning in an
interview too: swapping in Postgres via `st.connection` would be the
natural next step for real persistence.)

## Design decisions worth mentioning in an interview

- **Lazy imports for heavy/optional libraries** (`whisper`, `openai`,
  `google-generativeai`) — the app's history, database, and PDF export all
  keep working even before those packages are installed, and failures
  surface as friendly in-app messages instead of stack traces.
- **Provider strategy pattern** (`LLMProvider` ABC with `OpenAIProvider` /
  `GeminiProvider`) — swapping the summarization backend is a config
  change, not a rewrite, and it's easy to add a third provider later.
- **One structured LLM call, not four** — summary, key decisions, and
  action items are all extracted from a single JSON-mode prompt so they
  stay consistent with each other and reduce API cost/latency.
- **Defensive JSON parsing** — `_extract_json` recovers structured data
  even if the model wraps it in prose or a markdown fence, instead of
  crashing on the first malformed response.
- **SQLite over a flat file** — gives free querying/sorting (e.g. deadline
  ordering, priority ordering) and keeps meetings + action items properly
  relational without needing a heavier DB for a single-user tool.

## Roadmap ideas

- Speaker diarization (who said what) using `pyannote.audio`
- Slack/email notifications when a deadline is approaching
- Multi-language summary output independent of the source language
- Real-time transcription during a live call via streaming audio
