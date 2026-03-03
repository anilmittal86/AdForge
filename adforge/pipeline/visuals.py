"""Step 2 — Visual generation via Imagen 4 (budget) or Veo 3.1 (premium)."""

import time
from pathlib import Path

from rich.console import Console
from rich.panel import Panel

from google import genai

console = Console()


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


def _generate_budget(storyboard: dict, cfg: dict, api_key: str) -> tuple[list[Path], float]:
    """Generate images with Imagen 4 (budget mode)."""
    imagen_cfg = cfg["imagen"]
    scenes = storyboard["scenes"]
    cost_per_image = 0.04
    total_cost = cost_per_image * len(scenes)

    output_dir = Path(__file__).parent.parent / "output" / "frames"
    output_dir.mkdir(parents=True, exist_ok=True)

    client = genai.Client(api_key=api_key)
    paths = []

    for scene in scenes:
        n = scene["scene_number"]
        console.print(f"  [dim]Generating scene {n}/4...[/dim]")

        response = client.models.generate_images(
            model=imagen_cfg["model"],
            prompt=scene["visual_prompt"],
            config={
                "aspect_ratio": imagen_cfg["aspect_ratio"],
                "number_of_images": imagen_cfg["number_of_images"],
            },
        )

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
    storyboard: dict, cfg: dict, api_key: str, skip_confirm: bool = False
) -> tuple[list[Path], float]:
    """
    Generate visuals based on pipeline mode.

    Returns (list_of_paths, estimated_cost).
    """
    mode = cfg["pipeline"]["mode"]

    if mode == "budget":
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
        return _generate_budget(storyboard, cfg, api_key)
    else:
        return _generate_premium(storyboard, cfg, api_key)
