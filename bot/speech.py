"""Normalize and recognize short recordings without retaining the original audio."""

import json
import os
import shutil
import subprocess
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory

from .clients import ApiError

MAX_VOICE_SECONDS = 120
AUDIO_FORMATS = {
    "audio/ogg": "ogg",
    "application/ogg": "ogg",
    "audio/mpeg": "mp3",
    "audio/webm": "matroska",
    "audio/mp4": "mov",
    "audio/m4a": "mov",
    "audio/x-m4a": "mov",
    "video/mp4": "mov",
    "audio/wav": "wav",
}
SAMPLE_RATE = 16000


def ffmpeg_path():
    configured = os.environ.get("URUI_FFMPEG")
    if configured:
        return configured
    if executable := shutil.which("ffmpeg"):
        return executable
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError, RuntimeError):
        raise ApiError("FFmpeg", 503) from None


def convert_recording(audio, content_type, *, pcm):
    input_format = AUDIO_FORMATS.get(content_type)
    if input_format is None:
        raise ApiError("Audio", 415)
    output = ["-f", "s16le"] if pcm else ["-c:a", "libopus", "-b:a", "32k", "-f", "ogg"]
    try:
        # Native M4A recordings can place their index after the audio and require a seekable input.
        with (TemporaryDirectory() if input_format == "mov" else nullcontext()) as directory:
            if directory:
                recording = Path(directory) / "voice.m4a"
                recording.write_bytes(audio)
                source = ["-protocol_whitelist", "file", "-enable_drefs", "0", "-i", str(recording)]
            else:
                source = ["-protocol_whitelist", "pipe", "-i", "pipe:0"]
            result = subprocess.run([
                ffmpeg_path(), "-nostdin", "-hide_banner", "-loglevel", "error",
                "-f", input_format, *source,
                "-map", "0:a:0", "-t", str(MAX_VOICE_SECONDS + 1), "-ac", "1", "-ar", str(SAMPLE_RATE),
                *output, "pipe:1",
            ], input=None if directory else audio, capture_output=True, check=True, timeout=15)
    except FileNotFoundError:
        raise ApiError("FFmpeg", 503) from None
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        raise ApiError("Audio", 422) from None
    if not result.stdout:
        raise ApiError("Audio", 422)
    return result.stdout


class SpeechRecognition:
    def __init__(self, model):
        self.model = model
        self.local = None
        if local_path := os.environ.get("URUI_VOSK_MODEL"):
            from vosk import Model, SetLogLevel
            if not Path(local_path).is_dir():
                raise ValueError("URUI_VOSK_MODEL must point to the extracted model folder")
            SetLogLevel(-1)
            self.local = Model(model_path=local_path)

    def transcribe(self, audio, content_type="audio/ogg"):
        if self.local is not None:
            from vosk import KaldiRecognizer
            pcm = convert_recording(audio, content_type, pcm=True)
            if len(pcm) > SAMPLE_RATE * 2 * MAX_VOICE_SECONDS:
                raise ApiError("Audio", 413)
            recognizer = KaldiRecognizer(self.local, SAMPLE_RATE)
            segments = []
            for start in range(0, len(pcm), 8000):
                if recognizer.AcceptWaveform(pcm[start:start + 8000]):
                    segments.append(json.loads(recognizer.Result()).get("text", ""))
            segments.append(json.loads(recognizer.FinalResult()).get("text", ""))
            return " ".join(segment for segment in segments if segment).strip()
        if self.model is None:
            raise ApiError("GigaASR", 503)
        if AUDIO_FORMATS.get(content_type) != "ogg":
            audio = convert_recording(audio, content_type, pcm=False)
        return self.model.transcribe(audio)
