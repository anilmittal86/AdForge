"""Script generation and scene planning."""

import hashlib
import json
import re
from pathlib import Path

from rich.console import Console

import google.generativeai as genai

console = Console()

SCRIPT_SYSTEM_INSTRUCTION = (
    "You are an advertising copywriter. Return only valid JSON and nothing else."
)

SCRIPT_PROMPT = """Create a 15-20 second advertisement script from this brief:

"{prompt}"

Return a JSON object with this exact shape:
{{
  "brand": "Brand name",
  "tagline": "Promotional tagline",
  "script": [
    "Sentence 1",
    "Sentence 2"
  ]
}}

Rules:
- 3 to 5 short sentences.
- Promotional but natural spoken tone.
- Each sentence must be fewer than 12 words.
- Keep wording easy to narrate.
- Return JSON only with keys: brand, tagline, script."""

SCENE_STYLE_SUFFIX = (
    "cinematic food photography, dramatic lighting, shallow depth of field, 9:16 vertical composition"
)


def _prompt_hash(prompt: str) -> str:
    return hashlib.md5(prompt.encode("utf-8")).hexdigest()


def _cache_dir() -> Path:
    path = Path(__file__).parent.parent / "cache"
    path.mkdir(exist_ok=True)
    return path


def _parse_json_response(text: str) -> dict:
    text = text.strip()
    match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if match:
        text = match.group(1).strip()
    return json.loads(text)


def _infer_business_context(prompt: str) -> str:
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
    if any(k in p for k in ["shop", "store", "ecommerce", "product", "checkout"]):
        return "ecommerce"
    return "generic"


def _default_cta_for_context(context: str) -> str:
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


def _normalize_sentences(raw_script) -> list[str]:
    if isinstance(raw_script, list):
        items = [str(s).strip() for s in raw_script if str(s).strip()]
    else:
        text = str(raw_script or "").strip()
        items = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]

    if not items:
        items = [
            "Feel the flavor tonight at Golden Wok.",
            "Watch our chefs fire up the wok.",
            "Bring friends and share bold dishes.",
        ]

    # Keep 3-5 sentences.
    if len(items) < 3:
        while len(items) < 3:
            items.append(items[-1])
    elif len(items) > 5:
        items = items[:5]
    return items


def _normalize_sentence_length(sentence: str, max_words: int = 11) -> str:
    words = sentence.split()
    if len(words) <= max_words:
        return sentence
    truncated = " ".join(words[:max_words]).rstrip(",;:-")
    if not truncated.endswith((".", "!", "?")):
        truncated += "."
    return truncated


def _headline_from_role(role: str) -> str:
    mapping = {
        "hook": "FRIDAY NIGHT SPECIAL",
        "prep": "SIZZLING KUNG PAO",
        "closeup": "SIGNATURE FLAVOR",
        "atmosphere": "DINE TOGETHER TONIGHT",
        "cta": "20% OFF TONIGHT",
    }
    return mapping.get(role, "TONIGHT ONLY")


def _scene_roles(scene_count: int) -> list[str]:
    if scene_count <= 3:
        return ["hook", "prep", "cta"]
    if scene_count == 4:
        return ["hook", "prep", "closeup", "cta"]
    return ["hook", "prep", "closeup", "atmosphere", "cta"]


def _scene_visual_prompt(role: str) -> str:
    base_by_role = {
        "hook": "busy restaurant entrance at night, glowing signage, guests arriving, warm ambient city reflections",
        "prep": "chef tossing kung pao chicken in flaming wok, sparks flying, steam rising, stainless kitchen textures",
        "closeup": "extreme close-up of plated kung pao chicken, glossy sauce, chili flakes, sesame garnish on ceramic plate",
        "atmosphere": "friends sharing dishes at wooden table, smiling conversation, bokeh lights, bustling dining room background",
        "cta": "server presenting special offer card beside steaming dish, branded table setting, inviting restaurant interior",
    }
    base = base_by_role.get(role, base_by_role["closeup"])
    return f"{base}, {SCENE_STYLE_SUFFIX}"


def _role_base_durations(roles: list[str]) -> list[float]:
    base = {
        "hook": 2.5,
        "prep": 3.5,
        "closeup": 3.5,
        "atmosphere": 2.5,
        "cta": 2.0,
    }
    return [base[r] for r in roles]


def _scene_durations(roles: list[str], narration_duration: float | None) -> list[float]:
    base = _role_base_durations(roles)
    out = [max(2.0, min(4.0, round(d, 1))) for d in base]
    if narration_duration is None or narration_duration <= 0:
        target_total = max(12.0, min(18.0, sum(out)))
    else:
        target_total = max(12.0, min(18.0, narration_duration))

    # Balance duration while keeping each scene in [2.0, 4.0].
    step = 0.1
    # Add time if needed.
    while round(sum(out), 1) < round(target_total, 1):
        progressed = False
        for i in range(len(out)):
            if out[i] + step <= 4.0:
                out[i] = round(out[i] + step, 1)
                progressed = True
                if round(sum(out), 1) >= round(target_total, 1):
                    break
        if not progressed:
            break
    # Remove time if needed.
    while round(sum(out), 1) > round(target_total, 1):
        progressed = False
        for i in range(len(out)):
            if out[i] - step >= 2.0:
                out[i] = round(out[i] - step, 1)
                progressed = True
                if round(sum(out), 1) <= round(target_total, 1):
                    break
        if not progressed:
            break
    return out


def generate_script(prompt: str, cfg: dict, api_key: str) -> tuple[dict, float]:
    """
    Step 1: Generate a short script payload.

    Returns (script_payload, estimated_cost).
    """
    cache_enabled = cfg["pipeline"].get("cache_script", True)
    script_cfg = cfg.get("script", {})
    model_name = script_cfg.get("model", "gemini-2.5-flash")
    max_output_tokens = script_cfg.get("max_output_tokens", 900)
    temperature = script_cfg.get("temperature", 0.8)

    key = _prompt_hash(prompt)
    cache_path = _cache_dir() / f"script_{key}.json"

    if cache_enabled and cache_path.exists():
        console.print("  [green]✓ Script loaded from cache (free)[/green]")
        with open(cache_path, "r", encoding="utf-8") as f:
            return json.load(f), 0.0

    console.print(f"  [dim]Calling {model_name}...[/dim]")
    genai.configure(api_key=api_key)
    model = genai.GenerativeModel(
        model_name=model_name,
        system_instruction=SCRIPT_SYSTEM_INSTRUCTION,
        generation_config=genai.types.GenerationConfig(
            max_output_tokens=max_output_tokens,
            temperature=temperature,
        ),
    )

    response = model.generate_content(SCRIPT_PROMPT.format(prompt=prompt))
    script_payload = _parse_json_response(response.text)

    brand = (script_payload.get("brand") or "").strip() or "Brand"
    tagline = (script_payload.get("tagline") or "").strip() or "Made for Tonight."
    sentences = _normalize_sentences(script_payload.get("script"))
    sentences = [_normalize_sentence_length(s) for s in sentences]
    script_payload = {"brand": brand, "tagline": tagline, "script": sentences}

    if cache_enabled:
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(script_payload, f, indent=2)

    cost = 0.0002
    console.print(f"  [green]✓ Script generated (~${cost})[/green]")
    return script_payload, cost


def plan_scenes(
    prompt: str, script_payload: dict, cfg: dict, narration_duration: float | None = None
) -> tuple[dict, float]:
    """
    Step 3: Convert script sentences into scene plan.

    Returns (storyboard_dict, estimated_cost).
    """
    cache_enabled = cfg["pipeline"].get("cache_storyboard", True)
    key = _prompt_hash(prompt)
    cache_path = _cache_dir() / f"storyboard_{key}.json"

    if cache_enabled and cache_path.exists():
        console.print("  [green]✓ Scene plan loaded from cache (free)[/green]")
        with open(cache_path, "r", encoding="utf-8") as f:
            return json.load(f), 0.0

    context = _infer_business_context(prompt)
    brand = script_payload.get("brand", "Brand")
    tagline = script_payload.get("tagline", "Made for Tonight.")
    sentences = _normalize_sentences(script_payload.get("script"))
    roles = _scene_roles(len(sentences))
    durations = _scene_durations(roles, narration_duration=narration_duration)

    scenes = []
    for idx, sentence in enumerate(sentences, start=1):
        role = roles[idx - 1]
        narration = sentence.strip()
        scenes.append(
            {
                "scene_number": idx,
                "headline": _headline_from_role(role),
                "visual_prompt": _scene_visual_prompt(role),
                "narration": narration,
                "duration": durations[idx - 1],
                "duration_seconds": durations[idx - 1],
            }
        )

    storyboard = {
        "brand_name": brand,
        "tagline": tagline,
        "scenes": scenes,
        "music_mood": "cinematic",
        "cta_text": _default_cta_for_context(context),
        "website": "brand.com",
    }

    if cache_enabled:
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(storyboard, f, indent=2)
    return storyboard, 0.0
