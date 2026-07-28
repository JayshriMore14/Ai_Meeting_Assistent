"""
Speech-to-text via OpenAI's open-source Whisper model, run locally.

The `whisper` / `torch` import is deliberately lazy (done inside the
function, not at module load time) so the rest of the app — history,
database, PDF export — keeps working even before these heavier packages
are installed. If they're missing, we raise a clear, actionable error
that the UI turns into a friendly message instead of a crash trace.
"""
from dataclasses import dataclass
from pathlib import Path


class TranscriberUnavailable(RuntimeError):
    """Raised when the whisper/torch stack isn't installed yet."""


@dataclass
class Segment:
    start: float
    end: float
    text: str


@dataclass
class TranscriptResult:
    text: str
    language: str
    duration: float
    segments: list[Segment]


_MODEL_CACHE: dict = {}


def _load_model(model_size: str):
    try:
        import whisper  # noqa: F401  (openai-whisper package)
    except ImportError as exc:
        raise TranscriberUnavailable(
            "The 'openai-whisper' package (and PyTorch) isn't installed. "
            "Run: pip install -U openai-whisper torch"
        ) from exc

    if model_size not in _MODEL_CACHE:
        _MODEL_CACHE[model_size] = whisper.load_model(model_size)
    return _MODEL_CACHE[model_size]


def transcribe(audio_path: Path, model_size: str = "base", language: str | None = None) -> TranscriptResult:
    """
    Transcribe an audio file. `language=None` lets Whisper auto-detect.

    Returns a TranscriptResult with the full text plus per-segment
    timestamps, so the UI can render a tape-counter-style transcript.
    """
    model = _load_model(model_size)

    result = model.transcribe(str(audio_path), language=language, fp16=False)

    segments = [
        Segment(start=seg["start"], end=seg["end"], text=seg["text"].strip())
        for seg in result.get("segments", [])
    ]
    duration = segments[-1].end if segments else 0.0

    return TranscriptResult(
        text=result.get("text", "").strip(),
        language=result.get("language", "unknown"),
        duration=duration,
        segments=segments,
    )


def transcribe_via_openai_api(audio_path: Path, api_key: str) -> TranscriptResult:
    """
    Lightweight alternative to local Whisper: sends the audio file to
    OpenAI's hosted transcription endpoint. No torch/model download, so
    this is the better fit for resource-limited hosts like Streamlit
    Community Cloud's free tier.
    """
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise TranscriberUnavailable("Run: pip install -U openai") from exc

    if not api_key:
        raise TranscriberUnavailable("No OpenAI API key was provided for transcription.")

    client = OpenAI(api_key=api_key)
    with open(audio_path, "rb") as f:
        result = client.audio.transcriptions.create(
            model="whisper-1",
            file=f,
            response_format="verbose_json",
            timestamp_granularities=["segment"],
        )

    segments = [
        Segment(start=seg.start, end=seg.end, text=seg.text.strip())
        for seg in getattr(result, "segments", [])
    ]
    duration = segments[-1].end if segments else float(getattr(result, "duration", 0.0) or 0.0)

    return TranscriptResult(
        text=result.text.strip(),
        language=getattr(result, "language", "unknown"),
        duration=duration,
        segments=segments,
    )


def format_timestamp(seconds: float) -> str:
    """mm:ss (or hh:mm:ss for long meetings) — used for the tape-counter UI."""
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"
