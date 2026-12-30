import base64
import os
import tempfile
import threading
import requests

_MODEL_LOCK = threading.Lock()
_WHISPER_MODEL = None
_MODEL_SIZE = os.environ.get("WHISPER_MODEL_SIZE", "small")
GROQ_AUDIO_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
_HALLUCINATIONS = {
    "thank you", "thank you.", "thanks for watching", "thanks for watching.",
    "you", "bye", "bye.", "subtitles by", "amara.org",
}


def _clean_transcript(text: str) -> str:
    cleaned = (text or "").strip()
    if cleaned.lower() in _HALLUCINATIONS:
        return ""
    return cleaned


def _local_whisper_available() -> bool:
    try:
        import faster_whisper  # noqa: F401
        import av  # noqa: F401
        import numpy  # noqa: F401
        return True
    except ImportError:
        return False


def get_whisper_model():
    """Load the local Faster-Whisper multilingual model once (thread-safe)."""
    global _WHISPER_MODEL
    if _WHISPER_MODEL is None:
        with _MODEL_LOCK:
            if _WHISPER_MODEL is None:
                from faster_whisper import WhisperModel
                try:
                    _WHISPER_MODEL = WhisperModel(
                        _MODEL_SIZE,
                        device="cpu",
                        compute_type="int8",
                        local_files_only=True,
                    )
                except Exception:
                    _WHISPER_MODEL = WhisperModel(
                        _MODEL_SIZE,
                        device="cpu",
                        compute_type="int8",
                        local_files_only=False,
                    )
    return _WHISPER_MODEL


def _decode_audio_to_16k_mono(file_path: str):
    """Decode any browser audio file (.webm, .ogg, .wav, .mp3) to 16kHz mono float32 numpy array."""
    import av
    import numpy as np

    resampler = av.AudioResampler(format="flt", layout="mono", rate=16000)
    chunks = []
    with av.open(file_path) as container:
        audio_streams = [s for s in container.streams if s.type == "audio"]
        if not audio_streams:
            return np.zeros(0, dtype=np.float32)
        stream = audio_streams[0]
        for frame in container.decode(stream):
            resampled_frames = resampler.resample(frame)
            if not isinstance(resampled_frames, list):
                resampled_frames = [resampled_frames]
            for rf in resampled_frames:
                arr = rf.to_ndarray()
                chunks.append(arr.reshape(-1))
        for rf in resampler.resample(None):
            arr = rf.to_ndarray()
            chunks.append(arr.reshape(-1))

    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32)


def _transcribe_via_groq(file_path: str, language: str = "auto") -> dict:
    """Fallback cloud transcription via Groq Whisper when local Faster-Whisper is unavailable (e.g. Render)."""
    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Local Faster-Whisper is not installed and GROQ_API_KEY is not set.")

    data = {
        "model": "whisper-large-v3-turbo",
        "response_format": "verbose_json",
        "temperature": 0,
        "prompt": "Indian student name, Marathi name, or enrollment roll number like 24511510355, Arati Sonune, Ritesh Wavhale.",
    }
    if language in ("en", "mr"):
        data["language"] = language

    with open(file_path, "rb") as f:
        resp = requests.post(
            GROQ_AUDIO_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            files={"file": (os.path.basename(file_path), f)},
            data=data,
            timeout=30,
        )
    res = resp.json()
    if resp.status_code != 200:
        raise RuntimeError(res.get("error", {}).get("message", resp.text))
    return {
        "text": _clean_transcript(res.get("text") or ""),
        "language": res.get("language", language),
        "probability": 1.0,
        "engine": "groq-whisper",
    }


def _transcribe_via_gemini(file_path: str, language: str = "auto") -> dict:
    """Fallback multimodal audio transcription using Gemini when Whisper returns empty."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return {"text": "", "language": language, "probability": 0.0, "engine": "none"}

    model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    with open(file_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")

    lang_hint = "Marathi or English" if language == "auto" else ("Marathi" if language == "mr" else "English")
    payload = {
        "contents": [{
            "role": "user",
            "parts": [
                {"text": f"Transcribe ONLY the spoken {lang_hint} student name or enrollment/roll number from this audio. Return just the spoken text with no extra words. If there is no speech, return empty string."},
                {"inlineData": {"mimeType": "audio/webm", "data": b64}},
            ],
        }],
        "generationConfig": {"temperature": 0, "maxOutputTokens": 64},
    }
    resp = requests.post(url, json=payload, timeout=25)
    data = resp.json()
    if resp.status_code != 200:
        return {"text": "", "language": language, "probability": 0.0, "engine": "gemini-error"}
    candidates = data.get("candidates") or []
    parts = (candidates[0].get("content") or {}).get("parts") or [] if candidates else []
    text = _clean_transcript("".join(p.get("text", "") for p in parts))
    return {"text": text, "language": language, "probability": 1.0, "engine": "gemini-audio"}


def transcribe_audio_file(file_storage, language: str = "auto") -> dict:
    """
    Transcribe an uploaded audio file using local offline Faster-Whisper first,
    with automatic fallback to Groq Whisper if deployed on a lightweight cloud host like Render.
    """
    suffix = os.path.splitext(file_storage.filename or "audio.webm")[1] or ".webm"
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            file_storage.save(tmp.name)
            tmp_path = tmp.name

        if _local_whisper_available():
            try:
                audio_np = _decode_audio_to_16k_mono(tmp_path)
                if audio_np.size == 0:
                    return {"text": "", "language": language, "probability": 0.0, "engine": "local-faster-whisper"}
                model = get_whisper_model()
                lang_arg = language if language in ("en", "mr") else None
                segments, info = model.transcribe(
                    audio_np,
                    language=lang_arg,
                    beam_size=5,
                    vad_filter=True,
                )
                text = _clean_transcript(" ".join(seg.text.strip() for seg in segments if seg.text.strip()))
                return {
                    "text": text,
                    "language": getattr(info, "language", lang_arg or "unknown"),
                    "probability": round(float(getattr(info, "language_probability", 0.0)), 3),
                    "engine": "local-faster-whisper",
                }
            except Exception:
                if os.environ.get("GROQ_API_KEY", "").strip():
                    res = _transcribe_via_groq(tmp_path, language=language)
        if not res.get("text") and os.environ.get("GEMINI_API_KEY", "").strip():
            gem = _transcribe_via_gemini(tmp_path, language=language)
            if gem.get("text"):
                return gem
        return res
                raise

        res = _transcribe_via_groq(tmp_path, language=language)
        if not res.get("text") and os.environ.get("GEMINI_API_KEY", "").strip():
            gem = _transcribe_via_gemini(tmp_path, language=language)
            if gem.get("text"):
                return gem
        return res
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
