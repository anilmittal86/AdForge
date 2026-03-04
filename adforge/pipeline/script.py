"""Step 1 — Storyboard generation via Gemini Flash."""

import hashlib
import json
import re
from pathlib import Path

from rich.console import Console

import google.generativeai as genai

console = Console()

SYSTEM_INSTRUCTION = (
    "You are a world-class creative director for short-form vertical video ads "
    "across industries (retail, restaurant, hospitality, real estate, finance, "
    "healthcare, education, SaaS, and more). Return ONLY valid JSON, no markdown, "
    "no extra text."
)

STORYBOARD_PROMPT = """Create a 10-second vertical video ad storyboard for the following business/campaign brief:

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
      "visual_prompt": "Detailed image/video generation prompt, 20-30 words, photorealistic, 9:16 vertical, explicitly aligned to this business context",
      "gradient_colors": ["#hex1", "#hex2"],
      "text_color": "#ffffff"
    }}
  ],
  "music_mood": "upbeat tropical / cinematic / energetic",
  "cta_text": "Industry-appropriate CTA",
  "website": "brand.com"
}}

Requirements:
- Exactly 4 scenes
- Scene durations MUST sum to exactly 10.0 seconds
- First infer the business type and objective from the prompt, then keep all scenes aligned with that context
- Do NOT convert service/location businesses into ecommerce or D2C product ads unless explicitly requested
- Each visual_prompt should be 20-30 words, photorealistic, vertical 9:16 aspect ratio, and industry-authentic
- Avoid ecommerce-only phrasing such as "D2C product ad style", "add to cart", or "product-on-white" unless explicitly requested
- Headlines should be ALL CAPS, 3-5 words, punchy and attention-grabbing
- If the prompt mentions "opening", build a launch/opening narrative arc across scenes
- CTA must match business type:
  restaurant/venue -> "Visit Tonight" / "Book a Table"
  hotel/resort -> "Book Your Stay"
  wealth/finance -> "Book a Consultation" / "Schedule a Call"
  software/service -> "Start Free Trial" / "Learn More"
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


def _infer_business_context(prompt: str) -> str:
    """Infer a coarse business context from the prompt for guardrail defaults."""
    p = prompt.lower()
    if any(k in p for k in ["restaurant", "cafe", "bistro", "dining", "pizza", "food"]):
        return "restaurant"
    if any(k in p for k in ["hotel", "resort", "inn", "stay", "hospitality"]):
        return "hotel"
    if any(k in p for k in ["wealth", "finance", "financial", "investment", "advisor", "bank"]):
        return "finance"
    if any(k in p for k in ["clinic", "hospital", "dental", "medical", "healthcare"]):
        return "healthcare"
    if any(k in p for k in ["course", "academy", "school", "university", "training"]):
        return "education"
    if any(k in p for k in ["saas", "software", "app", "platform", "free trial"]):
        return "software"
    if any(k in p for k in ["shop", "store", "ecommerce", "product", "sku", "checkout"]):
        return "ecommerce"
    return "generic"


def _default_cta_for_context(context: str) -> str:
    """Return a context-appropriate fallback CTA."""
    return {
        "restaurant": "Visit Tonight",
        "hotel": "Book Your Stay",
        "finance": "Book a Consultation",
        "healthcare": "Book an Appointment",
        "education": "Enroll Now",
        "software": "Start Free Trial",
        "ecommerce": "Shop Now",
        "generic": "Learn More",
    }.get(context, "Learn More")


def _sanitize_storyboard(storyboard: dict, prompt: str) -> dict:
    """Apply lightweight guardrails so output stays industry-appropriate."""
    context = _infer_business_context(prompt)

    for scene in storyboard.get("scenes", []):
        vp = scene.get("visual_prompt", "")
        if not isinstance(vp, str):
            continue
        # Remove common hardcoded D2C phrasing that can leak into non-ecommerce ads.
        vp = re.sub(r"\bD2C product ad style\b,?\s*", "", vp, flags=re.IGNORECASE)
        vp = re.sub(r"\badd to cart\b,?\s*", "", vp, flags=re.IGNORECASE)
        vp = re.sub(r"\s{2,}", " ", vp).strip(" ,")
        scene["visual_prompt"] = vp

    cta = storyboard.get("cta_text")
    if not isinstance(cta, str) or not cta.strip():
        storyboard["cta_text"] = _default_cta_for_context(context)
    elif cta.strip().lower() == "shop now" and context != "ecommerce":
        storyboard["cta_text"] = _default_cta_for_context(context)

    return storyboard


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
        # Apply latest guardrails to legacy cache entries.
        storyboard = _sanitize_storyboard(storyboard, prompt)
        with open(cache_path, "w") as f:
            json.dump(storyboard, f, indent=2)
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
    storyboard = _sanitize_storyboard(storyboard, prompt)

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
