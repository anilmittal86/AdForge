"""Continuous narration generation via Gemini TTS."""

import base64
import hashlib
import wave
from pathlib import Path

from rich.console import Console

from google import genai

console = Console()

DEFAULT_VOICE_PROMPT = (
    "Energetic restaurant advertisement narrator, warm, enthusiastic, natural pacing."
)


def _prompt_hash(prompt: str) -> str:
    return hashlib.md5(prompt.encode("utf-8")).hexdigest()[:12]


def _audio_output_dir(prompt: str) -> Path:
    base_dir = Path(__file__).parent.parent / "output" / "audio"
    return base_dir / _prompt_hash(prompt)


def _extract_audio_bytes(response) -> bytes:
    if hasattr(response, "audio") and response.audio:
        audio = response.audio
        if hasattr(audio, "data") and audio.data:
            return audio.data if isinstance(audio.data, bytes) else base64.b64decode(audio.data)

    candidates = getattr(response, "candidates", None) or []
    for candidate in candidates:
        content = getattr(candidate, "content", None)
        if not content:
            continue
        for part in getattr(content, "parts", []) or []:
            inline_data = getattr(part, "inline_data", None)
            if not inline_data:
                continue
            data = getattr(inline_data, "data", None)
            mime_type = getattr(inline_data, "mime_type", "") or ""
            if not data:
                continue
            if isinstance(data, bytes):
                if "wav" in mime_type.lower() or data.startswith(b"RIFF"):
                    return data
                return _pcm_to_wav_bytes(data)
            return base64.b64decode(data)
    raise RuntimeError("No audio data found in TTS response.")


def _pcm_to_wav_bytes(pcm_bytes: bytes, sample_rate: int = 24000) -> bytes:
    import io

    out = io.BytesIO()
    with wave.open(out, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(pcm_bytes)
    return out.getvalue()


def _wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as wav_file:
        frames = wav_file.getnframes()
        rate = wav_file.getframerate() or 1
    return frames / float(rate)


def generate_continuous_narration(
    script_payload: dict, cfg: dict, api_key: str, prompt: str
) -> tuple[Path, float, float]:
    """
    Step 2: Generate one narration WAV for the full script.

    Returns (narration_path, estimated_cost, duration_seconds).
    """
    tts_cfg = cfg.get("tts", {})
    model_name = tts_cfg.get("model", "gemini-2.5-flash-preview-tts")
    voice_prompt = tts_cfg.get("voice_prompt", DEFAULT_VOICE_PROMPT)

    output_dir = _audio_output_dir(prompt)
    output_dir.mkdir(parents=True, exist_ok=True)
    narration_path = output_dir / "narration.wav"

    if narration_path.exists():
        console.print("  [green]Narration audio detected, skipping generation.[/green]")
        console.print(f"  [dim]Audio file:[/dim] {narration_path}")
        return narration_path, 0.0, _wav_duration(narration_path)

    lines = script_payload.get("script", [])
    if isinstance(lines, list):
        script_text = " ".join(str(line).strip() for line in lines if str(line).strip())
    else:
        script_text = str(lines or "").strip()

    tts_prompt = f"{voice_prompt}\n\nNarration script:\n{script_text}"

    console.print("  [dim]Generating continuous narration audio[/dim]")
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=model_name,
        contents=tts_prompt,
        config={"response_modalities": ["AUDIO"]},
    )
    wav_bytes = _extract_audio_bytes(response)
    with open(narration_path, "wb") as f:
        f.write(wav_bytes)

    return narration_path, 0.0, _wav_duration(narration_path)
