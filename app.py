"""
Minute — AI Meeting Assistant
Upload a meeting recording, get a transcript, an executive summary, extracted
action items with deadlines, and a downloadable PDF report.

Run with:  streamlit run app.py
"""
import json
from datetime import date, datetime
from pathlib import Path

import streamlit as st

import config
from core import audio_utils, database, report_generator
from core.summarizer import LLMUnavailable, analyze_transcript, get_provider
from core.transcriber import (
    TranscriberUnavailable, format_timestamp, transcribe, transcribe_via_openai_api,
)

# ---------------------------------------------------------------------------
# Page setup
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title=f"{config.APP_NAME} — {config.APP_TAGLINE}",
    page_icon=config.APP_ICON,
    layout="wide",
    initial_sidebar_state="expanded",
)

database.init_db()


def load_css():
    css_path = Path(__file__).parent / "assets" / "style.css"
    st.markdown(f"<style>{css_path.read_text()}</style>", unsafe_allow_html=True)


load_css()


def waveform_divider(active: bool = False, bars: int = 40):
    """The app's signature element: a pulsing waveform, styled as a section divider."""
    import random
    heights = [random.randint(20, 100) for _ in range(bars)]
    spans = "".join(
        f'<span style="height:{h}%; animation-delay:{i * 0.03:.2f}s;"></span>'
        for i, h in enumerate(heights)
    )
    cls = "waveform-divider" if active else "waveform-divider idle"
    st.markdown(f'<div class="{cls}">{spans}</div>', unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Session state
# ---------------------------------------------------------------------------
defaults = {
    "current_meeting_id": None,
    "title": "",
    "transcript_segments": [],   # list of (timestamp_str, text)
    "full_transcript": "",
    "duration": 0.0,
    "language": "en",
    "summary": "",
    "key_decisions": [],
    "action_items": [],          # list of dicts
    "processing": False,
}
for key, val in defaults.items():
    st.session_state.setdefault(key, val)


def reset_workspace():
    for key, val in defaults.items():
        st.session_state[key] = val


def load_meeting_into_state(meeting_id: int):
    m = database.get_meeting(meeting_id)
    if not m:
        return
    items = database.get_action_items(meeting_id)
    st.session_state.current_meeting_id = m["id"]
    st.session_state.title = m["title"]
    st.session_state.full_transcript = m["transcript"] or ""
    st.session_state.transcript_segments = []  # raw segments aren't stored long-form; show flat text
    st.session_state.duration = m["duration_secs"] or 0.0
    st.session_state.language = m["language"] or "en"
    st.session_state.summary = m["summary"] or ""
    st.session_state.key_decisions = json.loads(m["key_decisions"] or "[]")
    st.session_state.action_items = [dict(i) for i in items]


# ---------------------------------------------------------------------------
# Sidebar — control panel
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown('<span class="console-label">New Recording</span>', unsafe_allow_html=True)

    uploaded_file = st.file_uploader(
        "Upload meeting audio or video",
        type=["mp3", "wav", "m4a", "ogg", "flac", "aac", "mp4", "mov", "mkv", "webm"],
        label_visibility="collapsed",
    )
    meeting_title_input = st.text_input("Meeting title (optional)", placeholder="e.g. Q3 Roadmap Sync")

    with st.expander("⚙️ Transcription & AI settings", expanded=False):
        transcription_backend = st.selectbox(
            "Transcription backend", config.TRANSCRIPTION_BACKENDS,
            index=config.TRANSCRIPTION_BACKENDS.index(config.DEFAULT_TRANSCRIPTION_BACKEND),
            help="Local Whisper runs on this machine (needs more RAM/CPU). "
                 "OpenAI Whisper API sends audio to OpenAI instead — lighter, good for cloud hosting.",
        )
        whisper_model = st.selectbox("Whisper model size", config.WHISPER_MODEL_SIZES,
                                      index=config.WHISPER_MODEL_SIZES.index(config.DEFAULT_WHISPER_MODEL),
                                      disabled=transcription_backend != "Local Whisper")
        provider_name = st.selectbox("Summarization provider", config.LLM_PROVIDERS,
                                      index=config.LLM_PROVIDERS.index(config.DEFAULT_LLM_PROVIDER))
        default_key = config.OPENAI_API_KEY if provider_name == "OpenAI" else config.GEMINI_API_KEY
        api_key_input = st.text_input(
            f"{provider_name} API key",
            value=default_key,
            type="password",
            help="Loaded from secrets/.env by default. Only kept in this session, never saved to disk.",
        )

        # A separate OpenAI key is only needed if we're using the hosted Whisper
        # API but summarizing with Gemini — otherwise reuse the key above.
        if transcription_backend == "OpenAI Whisper API" and provider_name != "OpenAI":
            whisper_api_key_input = st.text_input(
                "OpenAI API key (for Whisper transcription)",
                value=config.OPENAI_API_KEY,
                type="password",
            )
        else:
            whisper_api_key_input = api_key_input

    process_clicked = st.button("▶  Process Meeting", use_container_width=True, disabled=uploaded_file is None)

    st.markdown("---")
    st.markdown('<span class="console-label">Meeting History</span>', unsafe_allow_html=True)

    meetings = database.list_meetings()
    if not meetings:
        st.caption("No meetings processed yet.")
    else:
        for m in meetings:
            label = f"{m['title']}"
            meta = f"{m['created_at'][:10]} · {int((m['duration_secs'] or 0)//60)} min"
            if st.button(label, key=f"hist_{m['id']}", use_container_width=True, help=meta):
                load_meeting_into_state(m["id"])
                st.rerun()
            st.markdown(f'<div class="history-meta" style="margin-top:-8px;margin-bottom:6px;">{meta}</div>',
                        unsafe_allow_html=True)

    if st.session_state.current_meeting_id:
        if st.button("🗑  Delete current meeting", use_container_width=True):
            database.delete_meeting(st.session_state.current_meeting_id)
            reset_workspace()
            st.rerun()


# ---------------------------------------------------------------------------
# Processing pipeline
# ---------------------------------------------------------------------------
def run_pipeline(uploaded_file, title_hint: str, whisper_model: str, provider_name: str, api_key: str,
                  transcription_backend: str, whisper_api_key: str):
    saved_path = None
    audio_path = None
    try:
        status = st.status("Booting up the console…", expanded=True)

        status.update(label="Saving upload…")
        saved_path = audio_utils.save_upload(uploaded_file)

        status.update(label="Extracting audio track…")
        audio_path = audio_utils.extract_audio(saved_path)
        duration = audio_utils.get_duration_seconds(audio_path)

        if transcription_backend == "Local Whisper":
            status.update(label=f"Transcribing with local Whisper ({whisper_model})… this can take a while for long recordings")
        else:
            status.update(label="Transcribing via OpenAI's hosted Whisper API…")
        try:
            if transcription_backend == "Local Whisper":
                result = transcribe(audio_path, model_size=whisper_model)
            else:
                result = transcribe_via_openai_api(audio_path, whisper_api_key)
        except TranscriberUnavailable as e:
            status.update(label="Transcription engine not available", state="error")
            st.error(str(e))
            return

        status.update(label="Analyzing conversation with the LLM…")
        try:
            provider = get_provider(provider_name, api_key, 
                                     config.OPENAI_MODEL if provider_name == "OpenAI" else config.GEMINI_MODEL)
            analysis = analyze_transcript(result.text, provider)
        except LLMUnavailable as e:
            status.update(label="AI provider not configured", state="error")
            st.error(str(e))
            return
        except ValueError as e:
            status.update(label="Couldn't parse the AI's response", state="error")
            st.error(str(e))
            return

        status.update(label="Saving to your meeting history…")
        final_title = title_hint.strip() or analysis.title or "Untitled Meeting"

        meeting = database.Meeting(
            title=final_title,
            transcript=result.text,
            summary=analysis.summary,
            key_decisions=analysis.key_decisions,
            duration_secs=duration or result.duration,
            language=result.language,
            source_filename=uploaded_file.name,
        )
        action_item_objs = [
            database.ActionItem(task=i.task, owner=i.owner, deadline=i.deadline, priority=i.priority)
            for i in analysis.action_items
        ]
        meeting_id = database.save_meeting(meeting, action_item_objs)

        # Populate session state for immediate display
        st.session_state.current_meeting_id = meeting_id
        st.session_state.title = final_title
        st.session_state.full_transcript = result.text
        st.session_state.transcript_segments = [
            (format_timestamp(seg.start), seg.text) for seg in result.segments
        ]
        st.session_state.duration = duration or result.duration
        st.session_state.language = result.language
        st.session_state.summary = analysis.summary
        st.session_state.key_decisions = analysis.key_decisions
        st.session_state.action_items = [dict(i) for i in database.get_action_items(meeting_id)]

        status.update(label="Done — your minutes are ready.", state="complete")

    finally:
        audio_utils.cleanup(saved_path if saved_path != audio_path else None, audio_path)


if process_clicked and uploaded_file is not None:
    run_pipeline(uploaded_file, meeting_title_input, whisper_model, provider_name, api_key_input,
                 transcription_backend, whisper_api_key_input)


# ---------------------------------------------------------------------------
# Header
# ---------------------------------------------------------------------------
st.markdown(
    f'''<div class="minute-header">
        <span class="minute-logo">{config.APP_ICON} MINUTE</span>
        <span class="minute-tagline">{config.APP_TAGLINE}</span>
    </div>''',
    unsafe_allow_html=True,
)
waveform_divider(active=False)

has_meeting = bool(st.session_state.full_transcript)

if not has_meeting:
    st.markdown(
        '''<div class="console-panel">
        <span class="console-label">Empty Channel</span>
        Upload a recording in the sidebar and press <b>Process Meeting</b> to get a transcript,
        a summary, and extracted action items — or pick a past meeting from your history.
        </div>''',
        unsafe_allow_html=True,
    )
else:
    minutes = int(st.session_state.duration // 60)
    st.markdown(
        f'''<div class="console-panel">
        <span class="console-label">Now Playing</span>
        <b style="font-size:1.15rem;">{st.session_state.title}</b><br/>
        <span style="color:var(--muted); font-family:'IBM Plex Mono',monospace; font-size:0.82rem;">
        {minutes} min · language: {st.session_state.language}
        </span>
        </div>''',
        unsafe_allow_html=True,
    )

    tab_transcript, tab_summary, tab_actions, tab_deadlines, tab_report = st.tabs(
        ["🎙️ Transcript", "📝 Summary", "✅ Action Items", "📅 Deadlines", "📄 Report"]
    )

    # ---- Transcript tab ----
    with tab_transcript:
        if st.session_state.transcript_segments:
            lines = "".join(
                f'<div class="transcript-line"><span class="transcript-time">{ts}</span>'
                f'<span class="transcript-text">{text}</span></div>'
                for ts, text in st.session_state.transcript_segments
            )
        else:
            lines = f'<div class="transcript-text">{st.session_state.full_transcript}</div>'
        st.markdown(f'<div class="paper-card">{lines}</div>', unsafe_allow_html=True)

    # ---- Summary tab ----
    with tab_summary:
        decisions_html = "".join(f"<li>{d}</li>" for d in st.session_state.key_decisions) or "<li>None recorded.</li>"
        st.markdown(
            f'''<div class="paper-card">
            <b>Executive Summary</b>
            <p>{st.session_state.summary or "No summary available."}</p>
            <b>Key Decisions</b>
            <ul>{decisions_html}</ul>
            </div>''',
            unsafe_allow_html=True,
        )

    # ---- Action items tab ----
    with tab_actions:
        if not st.session_state.action_items:
            st.info("No action items were detected in this meeting.")
        else:
            import pandas as pd

            df = pd.DataFrame(st.session_state.action_items)[["id", "task", "owner", "deadline", "priority", "status"]]
            edited = st.data_editor(
                df,
                column_config={
                    "id": None,
                    "task": st.column_config.TextColumn("Task", width="large"),
                    "owner": st.column_config.TextColumn("Owner"),
                    "deadline": st.column_config.TextColumn("Deadline (YYYY-MM-DD)"),
                    "priority": st.column_config.SelectboxColumn("Priority", options=config.PRIORITIES),
                    "status": st.column_config.SelectboxColumn("Status", options=config.STATUSES),
                },
                hide_index=True,
                use_container_width=True,
                key="action_items_editor",
            )
            if st.button("💾 Save changes"):
                for _, row in edited.iterrows():
                    database.update_action_item(
                        int(row["id"]), task=row["task"], owner=row["owner"],
                        deadline=row["deadline"], priority=row["priority"], status=row["status"],
                    )
                st.session_state.action_items = edited.to_dict("records")
                st.success("Action items updated.")

    # ---- Deadlines tab ----
    with tab_deadlines:
        items_with_deadline = [i for i in st.session_state.action_items if i.get("deadline")]
        if not items_with_deadline:
            st.info("No deadlines were detected in this meeting's action items.")
        else:
            today = date.today()
            for item in sorted(items_with_deadline, key=lambda i: i["deadline"]):
                try:
                    d = datetime.strptime(item["deadline"], "%Y-%m-%d").date()
                    overdue = d < today and item["status"] != "Done"
                except ValueError:
                    d, overdue = None, False
                chip_class = "chip-high" if overdue else {"High": "chip-high", "Medium": "chip-medium", "Low": "chip-low"}.get(item["priority"], "chip-medium")
                status_chip = "chip-done" if item["status"] == "Done" else "chip-open"
                st.markdown(
                    f'''<div class="console-panel" style="display:flex; justify-content:space-between; align-items:center;">
                    <div>
                        <b>{item["task"]}</b><br/>
                        <span style="color:var(--muted); font-size:0.85rem;">Owner: {item["owner"] or "Unassigned"}</span>
                    </div>
                    <div style="text-align:right;">
                        <span class="chip {chip_class}">{item["deadline"]}{" · OVERDUE" if overdue else ""}</span><br/><br/>
                        <span class="chip {status_chip}">{item["status"]}</span>
                    </div>
                    </div>''',
                    unsafe_allow_html=True,
                )

    # ---- Report tab ----
    with tab_report:
        st.markdown(
            '<div class="console-panel">Generate a polished PDF with the summary, key decisions, '
            'action items, and the full timestamped transcript as an appendix.</div>',
            unsafe_allow_html=True,
        )
        if st.button("📄 Generate PDF Report"):
            out_path = config.TEMP_DIR / f"minute_report_{st.session_state.current_meeting_id}.pdf"
            transcript_segments = st.session_state.transcript_segments or [("", st.session_state.full_transcript)]
            report_generator.build_report(
                output_path=out_path,
                title=st.session_state.title,
                created_at=datetime.now().strftime("%Y-%m-%d %H:%M"),
                duration_label=f"{int(st.session_state.duration // 60)} min",
                language=st.session_state.language,
                summary=st.session_state.summary,
                key_decisions=st.session_state.key_decisions,
                action_items=st.session_state.action_items,
                transcript_segments=transcript_segments,
            )
            with open(out_path, "rb") as f:
                st.download_button(
                    "⬇ Download PDF",
                    data=f.read(),
                    file_name=f"{st.session_state.title.replace(' ', '_')}_minutes.pdf",
                    mime="application/pdf",
                )
