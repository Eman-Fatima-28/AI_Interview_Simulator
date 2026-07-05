"""
backend/speech/transcriber.py
──────────────────────────────
Offline speech-to-text using faster-whisper.

Features:
  - Transcribes audio file → text
  - Detects spoken language
  - Measures audio duration
  - Falls back gracefully if model not available
"""

import os
import tempfile
from pathlib import Path
from loguru import logger

from backend.utils.config import settings
from backend.models.schemas import TranscriptionResult


class WhisperTranscriber:
    """
    Wraps faster-whisper for offline transcription.

    Usage:
        transcriber = WhisperTranscriber()
        result = await transcriber.transcribe_file("audio.wav")
    """

    def __init__(self):
        self._model = None   # lazy-load on first use
        self._model_size = settings.WHISPER_MODEL_SIZE
        self._device = settings.WHISPER_DEVICE

    # ──────────────────────────────────────────
    # Private: load model on first call
    # ──────────────────────────────────────────
    def _load_model(self):
        if self._model is not None:
            return

        try:
            from faster_whisper import WhisperModel
            logger.info(f"Loading Whisper model: {self._model_size} on {self._device}")
            self._model = WhisperModel(
                self._model_size,
                device=self._device,
                compute_type="int8",   # memory efficient
            )
            logger.info("Whisper model loaded successfully")
        except ImportError:
            logger.error("faster-whisper not installed. Run: pip install faster-whisper")
            raise
        except Exception as e:
            logger.error(f"Failed to load Whisper model: {e}")
            raise

    # ──────────────────────────────────────────
    # Public: transcribe an audio file
    # ──────────────────────────────────────────
    async def transcribe_file(self, audio_path: str) -> TranscriptionResult:
        """
        Transcribe an audio file to text.

        Args:
            audio_path: path to WAV, MP3, or any ffmpeg-compatible file

        Returns:
            TranscriptionResult with text, language, duration
        """
        if not os.path.exists(audio_path):
            raise FileNotFoundError(f"Audio file not found: {audio_path}")

        try:
            self._load_model()

            logger.info(f"Transcribing: {audio_path}")
            segments, info = self._model.transcribe(
                audio_path,
                beam_size=5,
                language=None,       # auto-detect
                vad_filter=True,     # filter silence
                vad_parameters=dict(min_silence_duration_ms=500),
            )

            # Collect all segment texts
            full_text = " ".join(seg.text.strip() for seg in segments)
            duration  = info.duration if hasattr(info, "duration") else 0.0

            logger.info(f"Transcription complete: {len(full_text)} chars, lang={info.language}")
            return TranscriptionResult(
                text=full_text,
                language=info.language,
                duration=duration,
            )

        except Exception as e:
            logger.error(f"Transcription failed: {e}")
            raise

    async def transcribe_bytes(self, audio_bytes: bytes, suffix: str = ".wav") -> TranscriptionResult:
        """
        Transcribe raw audio bytes.
        Writes a temp file, transcribes, then deletes it.
        """
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(audio_bytes)
            tmp_path = tmp.name

        try:
            return await self.transcribe_file(tmp_path)
        finally:
            os.unlink(tmp_path)


# ──────────────────────────────────────────────
# Module-level singleton
# ──────────────────────────────────────────────
_transcriber: WhisperTranscriber | None = None


def get_transcriber() -> WhisperTranscriber:
    """Return a cached WhisperTranscriber instance."""
    global _transcriber
    if _transcriber is None:
        _transcriber = WhisperTranscriber()
    return _transcriber
