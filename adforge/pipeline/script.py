"""Step 1 — Storyboard generation via Gemini Flash."""

import hashlib
import json
import re
from pathlib import Path

from rich.console import Console

import google.generativeai as genai

console = Console()

SYSTEM_INSTRUCTION = (
    "You are a world-class creative director for D2C brand video ads. "
    "Return ONLY valid JSON, no markdown, no extra text."
)

STORYBOARD_PROMPT = """Create a 10-second vertical video ad storyboard for the following brand/product:

"{prompt}"

Return a JSON object with this exact structure:
{{
  "brand_name": "Short brand name",
  "tagline": "Catchy tagline, max 8 words",
  "scenes": [
    {{
      "scene_number": 1,
      "duration_seconds": 2.5,
      "headline": "ALL CAPS, 3-5 WORDS",
      "subtext": "Supporting line, max 10 words",
      "visual_prompt": "Detailed image/video generation prompt, 20-30 words, photorealistic, 9:16 vertical, D2C product ad style",
      "gradient_colors": ["#hex1", "#hex2"],
      "text_color": "#ffffff"
    }}
  ],
  "music_mood": "upbeat tropical / cinematic / energetic",
  "cta_text": "Shop Now",
  "website": "brand.com"
}}

Requirements:
- Exactly 4 scenes
- Scene durations MUST sum to exactly 10.0 seconds
- Each visual_prompt should be 20-30 words, photorealistic, vertical 9:16 aspect ratio, D2C product ad style
- Headlines should be ALL CAPS, 3-5 words, punchy and attention-grabbing
- gradient_colors should be visually appealing brand-appropriate hex colors
- Return ONLY the JSON object, no markdown fences, no explanation"""


def _cache_key(prompt: str, model: str) -> str:
    """Generate MD5 cache key from prompt + model."""
    raw = f"{prompt}|{model}"
    return hashlib.md5(raw.encode()).hexdigest()


def _parse_json_response(text: str) -> dict:
    """Extract JSON from Gemini response, handling markdown fences."""
    text = text.strip()
    # Strip markdown code fences if present
    match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if match:
        text = match.group(1).strip()
    return json.loads(text)


def generate_storyboard(prompt: str, cfg: dict, api_key: str) -> tuple[dict, float]:
    """
    Generate a storyboard JSON from the prompt using Gemini Flash.

    Returns (storyboard_dict, estimated_cost).
    """
    llm_cfg = cfg["llm"]
    cache_enabled = cfg["pipeline"].get("cache_storyboard", True)
    cache_dir = Path(__file__).parent.parent / "cache"
    cache_dir.mkdir(exist_ok=True)

    key = _cache_key(prompt, llm_cfg["model"])
    cache_path = cache_dir / f"storyboard_{key}.json"

    # ── Cache Hit ────────────────────────────
    if cache_enabled and cache_path.exists():
        console.print("  [green]✓ Storyboard loaded from cache (free)[/green]")
        with open(cache_path, "r") as f:
            storyboard = json.load(f)
        return storyboard, 0.0

    # ── Call Gemini Flash ────────────────────
    console.print(f"  [dim]Calling {llm_cfg['model']}...[/dim]")

    genai.configure(api_key=api_key)
    model = genai.GenerativeModel(
        model_name=llm_cfg["model"],
        system_instruction=SYSTEM_INSTRUCTION,
        generation_config=genai.types.GenerationConfig(
            max_output_tokens=llm_cfg["max_output_tokens"],
            temperature=llm_cfg["temperature"],
        ),
    )

    filled_prompt = STORYBOARD_PROMPT.format(prompt=prompt)
    response = model.generate_content(filled_prompt)
    raw_text = response.text

    storyboard = _parse_json_response(raw_text)

    # ── Validate ─────────────────────────────
    scenes = storyboard.get("scenes", [])
    if len(scenes) != 4:
        console.print(f"  [yellow]⚠ Expected 4 scenes, got {len(scenes)}[/yellow]")

    total_dur = sum(s.get("duration_seconds", 0) for s in scenes)
    if abs(total_dur - 10.0) > 0.5:
        console.print(f"  [yellow]⚠ Scene durations sum to {total_dur}s (expected 10.0s)[/yellow]")

    # ── Save to Cache ────────────────────────
    if cache_enabled:
        with open(cache_path, "w") as f:
            json.dump(storyboard, f, indent=2)

    cost = 0.0001  # Gemini Flash is extremely cheap
    console.print(f"  [green]✓ Storyboard generated (~${cost})[/green]")

    return storyboard, cost
