"""Preview — HTML script/scene plan preview for dry-run mode."""

import json
import webbrowser
from datetime import datetime
from pathlib import Path

from rich.console import Console

console = Console()


def generate_preview(storyboard: dict, cfg: dict, mode: str) -> Path:
    """Generate an HTML preview of the storyboard and open in browser."""
    output_dir = Path(__file__).parent.parent / cfg["output"]["directory"]
    output_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    preview_path = output_dir / f"preview_{timestamp}.html"

    scenes = storyboard.get("scenes", [])
    brand = storyboard.get("brand_name", "Brand")
    tagline = storyboard.get("tagline", "")
    cta = storyboard.get("cta_text", "Learn More")
    website = storyboard.get("website", "")
    music = storyboard.get("music_mood", "")

    # Cost estimates
    script_cost = 0.0002
    budget_cost = script_cost + (0.04 * len(scenes))
    premium_cost = script_cost + (0.15 * cfg["veo"]["duration_seconds"] * len(scenes))
    total_duration = sum(scene.get("duration", scene.get("duration_seconds", 0)) for scene in scenes)

    # Build scene cards HTML
    scene_cards = ""
    for idx, scene in enumerate(scenes, start=1):
        scene_num = scene.get("scene_number", idx)
        scene_duration = scene.get("duration", scene.get("duration_seconds", 2.5))
        g1, g2 = scene.get("gradient_colors", ["#667eea", "#764ba2"])
        text_color = scene.get("text_color", "#ffffff")
        scene_cards += f"""
        <div class="scene-card" style="background: linear-gradient(135deg, {g1}, {g2});">
            <div class="scene-header">Scene {scene_num} — {scene_duration}s</div>
            <div class="scene-content">
                <h2 style="color: {text_color};">{scene.get('headline', '')}</h2>
                <p style="color: {text_color}; opacity: 0.85;">{scene.get('subtext', '')}</p>
            </div>
            <div class="visual-prompt">{scene.get('visual_prompt', '')}</div>
        </div>"""

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>AdForge Preview — {brand}</title>
<style>
    * {{ margin: 0; padding: 0; box-sizing: border-box; }}
    body {{
        font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
        background: #0a0a0a;
        color: #e0e0e0;
        padding: 40px 20px;
    }}
    .container {{ max-width: 900px; margin: 0 auto; }}
    .header {{
        text-align: center;
        margin-bottom: 40px;
        padding: 30px;
        background: linear-gradient(135deg, #1a1a2e, #16213e);
        border-radius: 16px;
        border: 1px solid #333;
    }}
    .header h1 {{ font-size: 2em; color: #00d4ff; margin-bottom: 8px; }}
    .header .tagline {{ font-size: 1.2em; color: #aaa; }}
    .header .meta {{ margin-top: 12px; font-size: 0.9em; color: #666; }}

    .phone-frame {{
        width: 320px;
        margin: 0 auto 40px;
        border: 3px solid #333;
        border-radius: 36px;
        padding: 12px;
        background: #111;
    }}
    .phone-screen {{
        border-radius: 24px;
        overflow: hidden;
    }}

    .scenes-grid {{
        display: grid;
        grid-template-columns: 1fr 1fr;
        gap: 20px;
        margin-bottom: 40px;
    }}
    .scene-card {{
        border-radius: 16px;
        padding: 24px;
        min-height: 280px;
        display: flex;
        flex-direction: column;
        position: relative;
        overflow: hidden;
    }}
    .scene-header {{
        font-size: 0.8em;
        text-transform: uppercase;
        letter-spacing: 2px;
        opacity: 0.7;
        margin-bottom: 12px;
        color: #fff;
    }}
    .scene-content {{
        flex: 1;
        display: flex;
        flex-direction: column;
        justify-content: center;
        text-align: center;
    }}
    .scene-content h2 {{
        font-size: 1.5em;
        margin-bottom: 8px;
        text-shadow: 2px 2px 4px rgba(0,0,0,0.5);
    }}
    .scene-content p {{
        font-size: 0.95em;
        text-shadow: 1px 1px 2px rgba(0,0,0,0.5);
    }}
    .visual-prompt {{
        font-size: 0.75em;
        color: rgba(255,255,255,0.5);
        margin-top: 12px;
        font-style: italic;
    }}

    .section {{ margin-bottom: 30px; }}
    .section h3 {{
        color: #00d4ff;
        font-size: 1.1em;
        margin-bottom: 12px;
        padding-bottom: 6px;
        border-bottom: 1px solid #333;
    }}

    .cost-table {{
        width: 100%;
        border-collapse: collapse;
        margin-top: 10px;
    }}
    .cost-table th, .cost-table td {{
        padding: 10px 16px;
        text-align: left;
        border: 1px solid #333;
    }}
    .cost-table th {{ background: #1a1a2e; color: #00d4ff; }}
    .cost-table td {{ background: #111; }}
    .cost-table .total {{ font-weight: bold; color: #00ff88; }}

    .json-block {{
        background: #111;
        border: 1px solid #333;
        border-radius: 8px;
        padding: 16px;
        overflow-x: auto;
        font-family: 'Courier New', monospace;
        font-size: 0.8em;
        line-height: 1.5;
        color: #aaa;
        max-height: 400px;
        overflow-y: auto;
    }}

    .badge {{
        display: inline-block;
        padding: 4px 12px;
        border-radius: 20px;
        font-size: 0.8em;
        font-weight: bold;
    }}
    .badge-budget {{ background: #1b4332; color: #52b788; }}
    .badge-premium {{ background: #3c1361; color: #c77dff; }}
</style>
</head>
<body>
<div class="container">
    <div class="header">
        <h1>AdForge Preview</h1>
        <div class="tagline">{brand} — "{tagline}"</div>
        <div class="meta">
            Mode: <span class="badge {'badge-budget' if mode == 'budget' else 'badge-premium'}">{mode.upper()}</span>
            &nbsp;|&nbsp; {len(scenes)} scenes &nbsp;|&nbsp; {total_duration:.1f}s vertical ad
            &nbsp;|&nbsp; Music: {music}
        </div>
        <div class="meta" style="margin-top: 8px;">CTA: <strong>{cta}</strong> → {website}</div>
    </div>

    <h3 style="color: #00d4ff; margin-bottom: 16px;">Scene Plan</h3>
    <div class="scenes-grid">
        {scene_cards}
    </div>

    <div class="section">
        <h3>Cost Comparison</h3>
        <table class="cost-table">
            <tr><th>Mode</th><th>Step</th><th>Model</th><th>Est. Cost</th></tr>
            <tr><td rowspan="4">Budget</td><td>Script Generation</td><td>Gemini 2.5 Flash</td><td>${script_cost:.4f}</td></tr>
            <tr><td>Scene Planning</td><td>Local Planner</td><td>$0.0000</td></tr>
            <tr><td>Visuals ({len(scenes)} images)</td><td>Imagen 4</td><td>${0.04 * len(scenes):.2f}</td></tr>
            <tr class="total"><td colspan="2">TOTAL</td><td>~${budget_cost:.2f}</td></tr>
            <tr><td rowspan="4">Premium</td><td>Script Generation</td><td>Gemini 2.5 Flash</td><td>${script_cost:.4f}</td></tr>
            <tr><td>Scene Planning</td><td>Local Planner</td><td>$0.0000</td></tr>
            <tr><td>Visuals ({len(scenes)} clips)</td><td>Veo 3.1</td><td>${premium_cost - script_cost:.2f}</td></tr>
            <tr class="total"><td colspan="2">TOTAL</td><td>~${premium_cost:.2f}</td></tr>
            <tr><td>Dry Run</td><td>Script + Scene Plan</td><td>Gemini 2.5 Flash</td><td class="total">${script_cost:.4f}</td></tr>
        </table>
    </div>

    <div class="section">
        <h3>Full Scene Plan JSON</h3>
        <pre class="json-block">{json.dumps(storyboard, indent=2)}</pre>
    </div>
</div>
</body>
</html>"""

    with open(preview_path, "w", encoding="utf-8") as f:
        f.write(html)

    console.print(f"  [green]✓ Preview generated:[/green] {preview_path}")

    if cfg["output"].get("open_after_render", False):
        webbrowser.open(str(preview_path))

    return preview_path
