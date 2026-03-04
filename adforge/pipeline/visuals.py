"""Step 2 — Visual generation via Imagen 4 (budget) or Veo 3.1 (premium)."""

import hashlib
import time
from pathlib import Path

from rich.console import Console
from rich.panel import Panel

from google import genai
from google.genai.errors import ClientError

console = Console()


IMAGEN_FALLBACK_MODELS = [
    "imagen-4.0-generate-001",
    "imagen-4.0-generate-preview-06-06",
    "imagen-4.0-generate-preview",
    "imagen-3.0-generate-002",
    "imagen-3.0-generate-001",
]


def _prompt_hash(prompt: str) -> str:
    """Return a stable short hash for frame directory naming."""
    return hashlib.md5(prompt.encode("utf-8")).hexdigest()[:12]


def _budget_frames_dir(prompt: str) -> Path:
    """Return prompt-scoped frames directory."""
    base_dir = Path(__file__).parent.parent / "output" / "frames"
    return base_dir / _prompt_hash(prompt)


def _existing_budget_frames(storyboard: dict, prompt: str) -> list[Path]:
    """Return expected budget frame paths if all prompt-scoped scene frames exist."""
    scenes = storyboard.get("scenes", [])
    output_dir = _budget_frames_dir(prompt)
    expected_paths = [
        output_dir / f"scene_{scene.get('scene_number')}.png"
        for scene in scenes
        if scene.get("scene_number") is not None
    ]
    if expected_paths and all(p.exists() for p in expected_paths):
        return expected_paths
    return []


def _confirm_cost(mode: str, model: str, cost: float, skip: bool) -> bool:
    """Show cost estimate and prompt for confirmation."""
    panel_text = (
        f"[bold yellow]⚠  Cost Estimate[/bold yellow]\n"
        f"Mode    : {mode}\n"
        f"Model   : {model}\n"
        f"Est.Cost: ~${cost:.2f}"
    )
    console.print(Panel(panel_text, border_style="yellow"))

    if skip:
        console.print("  [dim]--yes flag passed, proceeding...[/dim]")
        return True

    response = console.input("  Continue? [y/N]: ").strip().lower()
    return response == "y"


def _generate_budget(
    storyboard: dict, cfg: dict, api_key: str, prompt: str
) -> tuple[list[Path], float]:
    """Generate images with Imagen 4 (budget mode)."""
    imagen_cfg = cfg["imagen"]
    scenes = storyboard["scenes"]
    cost_per_image = 0.04
    total_cost = cost_per_image * len(scenes)

    output_dir = _budget_frames_dir(prompt)
    output_dir.mkdir(parents=True, exist_ok=True)

    client = genai.Client(api_key=api_key)
    paths = []
    current_model = imagen_cfg["model"]

    for scene in scenes:
        n = scene["scene_number"]
        console.print(f"  [dim]Generating scene {n}/4...[/dim]")

        response, model_used = _generate_image_with_model_fallback(
            client=client,
            prompt=scene["visual_prompt"],
            aspect_ratio=imagen_cfg["aspect_ratio"],
            number_of_images=imagen_cfg["number_of_images"],
            preferred_model=current_model,
        )
        if model_used != current_model:
            console.print(
                f"  [yellow]⚠ Switched Imagen model:[/yellow] "
                f"{current_model} -> {model_used}"
            )
            current_model = model_used

        img_path = output_dir / f"scene_{n}.png"

        if response.generated_images:
            image = response.generated_images[0]
            with open(img_path, "wb") as f:
                f.write(image.image.image_bytes)
            console.print(f"  [green]✓ Scene {n} saved:[/green] {img_path}")
        else:
            console.print(f"  [red]✗ Scene {n} failed — no image returned[/red]")

        paths.append(img_path)

    return paths, total_cost


def _generate_image_with_model_fallback(
    client: genai.Client,
    prompt: str,
    aspect_ratio: str,
    number_of_images: int,
    preferred_model: str,
):
    """Generate an image, retrying with fallback Imagen models on 404 model errors."""
    models_to_try = [preferred_model] + [
        m for m in IMAGEN_FALLBACK_MODELS if m != preferred_model
    ]

    last_error = None
    for model_name in models_to_try:
        try:
            response = client.models.generate_images(
                model=model_name,
                prompt=prompt,
                config={
                    "aspect_ratio": aspect_ratio,
                    "number_of_images": number_of_images,
                },
            )
            return response, model_name
        except ClientError as e:
            last_error = e
            error_text = str(e).lower()
            if "not_found" in error_text or "not found" in error_text:
                continue
            raise

    raise RuntimeError(
        "No working Imagen model found. Tried: "
        + ", ".join(models_to_try)
    ) from last_error


def _generate_premium(storyboard: dict, cfg: dict, api_key: str) -> tuple[list[Path], float]:
    """Generate video clips with Veo 3.1 (premium mode)."""
    veo_cfg = cfg["veo"]
    scenes = storyboard["scenes"]
    duration = veo_cfg["duration_seconds"]
    cost_per_second = 0.15
    total_cost = cost_per_second * duration * 2  # 2 clips

    output_dir = Path(__file__).parent.parent / "output" / "clips"
    output_dir.mkdir(parents=True, exist_ok=True)

    client = genai.Client(api_key=api_key)
    paths = []

    # Merge scenes into 2 clips: scenes 1+2, scenes 3+4
    clip_groups = [
        (1, scenes[0:2]),
        (2, scenes[2:4]),
    ]

    for clip_num, group in clip_groups:
        combined_prompt = " Then, ".join(s["visual_prompt"] for s in group)
        console.print(f"  [dim]Generating clip {clip_num}/2 via Veo 3.1...[/dim]")

        operation = client.models.generate_video(
            model=veo_cfg["model"],
            prompt=combined_prompt,
            config={
                "aspect_ratio": veo_cfg["aspect_ratio"],
                "resolution": veo_cfg["resolution"],
            },
        )

        # Poll until complete
        console.print(f"  [dim]Polling for clip {clip_num} (may take 2-8 minutes)...[/dim]")
        poll_count = 0
        max_polls = 60  # 10 min timeout
        while not operation.done:
            time.sleep(10)
            poll_count += 1
            if poll_count % 6 == 0:
                console.print(f"  [dim]  Still waiting... ({poll_count * 10}s elapsed)[/dim]")
            if poll_count >= max_polls:
                console.print(f"  [red]✗ Clip {clip_num} timed out after {max_polls * 10}s[/red]")
                break

        clip_path = output_dir / f"clip_{clip_num}.mp4"

        if operation.done and operation.result:
            video = operation.result
            if hasattr(video, "generated_videos") and video.generated_videos:
                video_data = video.generated_videos[0]
                if hasattr(video_data, "video") and hasattr(video_data.video, "video_bytes"):
                    with open(clip_path, "wb") as f:
                        f.write(video_data.video.video_bytes)
                    console.print(f"  [green]✓ Clip {clip_num} saved:[/green] {clip_path}")
                else:
                    console.print(f"  [red]✗ Clip {clip_num} — unexpected response format[/red]")
            else:
                console.print(f"  [red]✗ Clip {clip_num} — no video returned[/red]")
        else:
            console.print(f"  [red]✗ Clip {clip_num} failed[/red]")

        paths.append(clip_path)

    return paths, total_cost


def generate_visuals(
    storyboard: dict,
    cfg: dict,
    api_key: str,
    prompt: str,
    skip_confirm: bool = False,
) -> tuple[list[Path], float]:
    """
    Generate visuals based on pipeline mode.

    Returns (list_of_paths, estimated_cost).
    """
    mode = cfg["pipeline"]["mode"]

    if mode == "budget":
        existing_frames = _existing_budget_frames(storyboard, prompt)
        if existing_frames:
            console.print(
                "  [green]Frames detected, skipping generation and running assembly only.[/green]"
            )
            console.print(f"  [dim]Frames dir:[/dim] {existing_frames[0].parent}")
            return existing_frames, 0.0
        model_name = cfg["imagen"]["model"]
        cost_estimate = 0.04 * len(storyboard["scenes"])
    else:
        model_name = cfg["veo"]["model"]
        duration = cfg["veo"]["duration_seconds"]
        cost_estimate = 0.15 * duration * 2

    if not _confirm_cost(mode, model_name, cost_estimate, skip_confirm):
        console.print("  [yellow]Aborted by user.[/yellow]")
        return [], 0.0

    if mode == "budget":
        return _generate_budget(storyboard, cfg, api_key, prompt)
    else:
        return _generate_premium(storyboard, cfg, api_key)
