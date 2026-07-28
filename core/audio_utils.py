"""
Audio/video helpers.

Video files are common meeting recordings (Zoom/Meet/Teams exports), so we
transparently pull the audio track out with ffmpeg before handing anything
to Whisper. Kept as plain subprocess calls so the only hard dependency is
ffmpeg itself (already required by Whisper/torchaudio in most setups).
"""
import subprocess
import uuid
from pathlib import Path

from config import TEMP_DIR

VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".avi", ".webm"}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac"}


def save_upload(uploaded_file) -> Path:
    """Save a Streamlit UploadedFile to a temp path and return it."""
    suffix = Path(uploaded_file.name).suffix.lower()
    dest = TEMP_DIR / f"{uuid.uuid4().hex}{suffix}"
    with open(dest, "wb") as f:
        f.write(uploaded_file.getbuffer())
    return dest


def is_video(path: Path) -> bool:
    return path.suffix.lower() in VIDEO_EXTENSIONS


def extract_audio(path: Path) -> Path:
    """
    If `path` is a video file, extract its audio track to a mono 16kHz WAV
    (the format Whisper likes best) and return the new path. Audio files
    are passed through unchanged.
    """
    if not is_video(path):
        return path

    out_path = path.with_suffix(".wav")
    cmd = [
        "ffmpeg", "-y",
        "-i", str(path),
        "-vn",                # drop video stream
        "-acodec", "pcm_s16le",
        "-ar", "16000",
        "-ac", "1",
        str(out_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(
            f"ffmpeg failed to extract audio from {path.name}:\n{result.stderr[-800:]}"
        )
    return out_path


def get_duration_seconds(path: Path) -> float:
    """Read media duration via ffprobe. Returns 0.0 if it can't be determined."""
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(path),
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        return float(result.stdout.strip())
    except Exception:
        return 0.0


def cleanup(*paths: Path) -> None:
    for p in paths:
        try:
            if p and p.exists():
                p.unlink()
        except OSError:
            pass
