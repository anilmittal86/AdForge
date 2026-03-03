"""Step 3 — FFmpeg video assembly with text overlays and music."""

import glob
import random
import subprocess
import shutil
from datetime import datetime
from pathlib import Path

from rich.console import Console

console = Console()


def _check_ffmpeg():
    """Verify FFmpeg is installed."""
    if not shutil.which("ffmpeg"):
        console.print(
            "\n[bold red]✗ FFmpeg not found![/bold red]\n"
            "  Install it:\n"
            "    Windows:   winget install ffmpeg\n"
            "    macOS:     brew install ffmpeg\n"
            "    Ubuntu:    sudo apt install ffmpeg\n"
            "  Or download from: https://ffmpeg.org/download.html\n"
        )
        raise SystemExit(1)


def _pick_music(cfg: dict) -> Path | None:
    """Pick a random music file from assets/music/."""
    music_dir = Path(__file__).parent.parent / "assets" / "music"
    tracks = list(music_dir.glob("*.mp3")) + list(music_dir.glob("*.wav"))
    if not tracks:
        console.print("  [dim]No music files found in assets/music/ — skipping music[/dim]")
        return None
    track = random.choice(tracks)
    console.print(f"  [dim]Music track:[/dim] {track.name}")
    return track


def _escape_ffmpeg_text(text: str) -> str:
    """Escape special characters for FFmpeg drawtext filter."""
    return text.replace("'", "\\'").replace(":", "\\:").replace("\\", "\\\\")


def _assemble_budget(storyboard: dict, image_paths: list[Path], cfg: dict) -> Path:
    """Budget mode: images → Ken Burns zoom → text overlays → concat → music → final .mp4."""
    assembly_cfg = cfg["assembly"]
    output_cfg = cfg["output"]
    scenes = storyboard["scenes"]

    output_dir = Path(__file__).parent.parent / output_cfg["directory"]
    output_dir.mkdir(parents=True, exist_ok=True)

    temp_dir = Path(__file__).parent.parent / "output" / "temp"
    temp_dir.mkdir(parents=True, exist_ok=True)

    resolution = assembly_cfg["output_resolution"]  # "1080x1920"
    width, height = resolution.split("x")
    fps = assembly_cfg["fps"]
    font = assembly_cfg["font"]
    transition = assembly_cfg["transition"]

    scene_clips = []

    for i, scene in enumerate(scenes):
        img_path = image_paths[i] if i < len(image_paths) else image_paths[-1]
        duration = scene["duration_seconds"]
        headline = _escape_ffmpeg_text(scene.get("headline", ""))
        subtext = _escape_ffmpeg_text(scene.get("subtext", ""))
        text_color = scene.get("text_color", "#ffffff")
        clip_path = temp_dir / f"scene_{scene['scene_number']}.mp4"

        # Ken Burns zoom effect + text overlay
        # zoompan creates slow zoom; drawtext burns headline + subtext
        vf_filters = [
            f"scale={width}:{height}:force_original_aspect_ratio=increase",
            f"crop={width}:{height}",
            f"zoompan=z='min(zoom+0.0015,1.3)':d={int(duration * fps)}:s={width}x{height}:fps={fps}",
        ]

        # Headline overlay (centered, upper-middle)
        if headline:
            vf_filters.append(
                f"drawtext=text='{headline}'"
                f":fontfile={font}"
                f":fontsize=64:fontcolor={text_color}"
                f":borderw=3:bordercolor=black"
                f":x=(w-text_w)/2:y=h*0.40"
            )

        # Subtext overlay (centered, below headline)
        if subtext:
            vf_filters.append(
                f"drawtext=text='{subtext}'"
                f":fontfile={font}"
                f":fontsize=36:fontcolor={text_color}"
                f":borderw=2:bordercolor=black"
                f":x=(w-text_w)/2:y=h*0.48"
            )

        vf = ",".join(vf_filters)

        cmd = [
            "ffmpeg", "-y",
            "-loop", "1",
            "-i", str(img_path),
            "-vf", vf,
            "-t", str(duration),
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            "-r", str(fps),
            str(clip_path),
        ]

        console.print(f"  [dim]Rendering scene {scene['scene_number']}...[/dim]")
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            console.print(f"  [red]✗ FFmpeg error (scene {scene['scene_number']}):[/red]")
            console.print(f"    {result.stderr[-300:]}")
        scene_clips.append(clip_path)

    # ── Concatenate clips ────────────────────
    concat_file = temp_dir / "concat.txt"
    with open(concat_file, "w") as f:
        for clip in scene_clips:
            f.write(f"file '{clip}'\n")

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    prefix = output_cfg.get("filename_prefix", "adforge")
    final_path = output_dir / f"{prefix}_{timestamp}.mp4"

    # Concat with optional fade transition
    if transition == "fade":
        # Simple concat then apply fade between segments via complex filter
        concat_raw = temp_dir / "concat_raw.mp4"
        cmd_concat = [
            "ffmpeg", "-y",
            "-f", "concat", "-safe", "0",
            "-i", str(concat_file),
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            str(concat_raw),
        ]
        subprocess.run(cmd_concat, capture_output=True, text=True)

        # Add music if available
        music_path = _pick_music(cfg)
        if music_path:
            vol = assembly_cfg.get("music_volume", 0.3)
            cmd_final = [
                "ffmpeg", "-y",
                "-i", str(concat_raw),
                "-i", str(music_path),
                "-filter_complex",
                f"[1:a]volume={vol},afade=t=out:st=8:d=2[a]",
                "-map", "0:v", "-map", "[a]",
                "-c:v", "copy",
                "-shortest",
                str(final_path),
            ]
        else:
            cmd_final = [
                "ffmpeg", "-y",
                "-i", str(concat_raw),
                "-c:v", "copy",
                str(final_path),
            ]
    else:
        # Direct concat (cut transitions)
        music_path = _pick_music(cfg)
        if music_path:
            vol = assembly_cfg.get("music_volume", 0.3)
            cmd_final = [
                "ffmpeg", "-y",
                "-f", "concat", "-safe", "0",
                "-i", str(concat_file),
                "-i", str(music_path),
                "-filter_complex",
                f"[1:a]volume={vol},afade=t=out:st=8:d=2[a]",
                "-map", "0:v", "-map", "[a]",
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-shortest",
                str(final_path),
            ]
        else:
            cmd_final = [
                "ffmpeg", "-y",
                "-f", "concat", "-safe", "0",
                "-i", str(concat_file),
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                str(final_path),
            ]

    console.print("  [dim]Concatenating and adding music...[/dim]")
    result = subprocess.run(cmd_final, capture_output=True, text=True)
    if result.returncode != 0:
        console.print(f"  [red]✗ FFmpeg concat error:[/red]")
        console.print(f"    {result.stderr[-300:]}")

    # Clean up temp files
    for f in temp_dir.iterdir():
        f.unlink()
    temp_dir.rmdir()

    return final_path


def _assemble_premium(storyboard: dict, clip_paths: list[Path], cfg: dict) -> Path:
    """Premium mode: Veo clips → trim → text overlays → concat → music → final .mp4."""
    assembly_cfg = cfg["assembly"]
    output_cfg = cfg["output"]
    scenes = storyboard["scenes"]

    output_dir = Path(__file__).parent.parent / output_cfg["directory"]
    output_dir.mkdir(parents=True, exist_ok=True)

    temp_dir = Path(__file__).parent.parent / "output" / "temp"
    temp_dir.mkdir(parents=True, exist_ok=True)

    resolution = assembly_cfg["output_resolution"]
    width, height = resolution.split("x")
    fps = assembly_cfg["fps"]
    font = assembly_cfg["font"]

    trimmed_clips = []

    # Clip 1 covers scenes 1+2, Clip 2 covers scenes 3+4
    clip_scene_map = [
        (clip_paths[0], scenes[0:2]),
        (clip_paths[1] if len(clip_paths) > 1 else clip_paths[0], scenes[2:4]),
    ]

    for clip_idx, (clip_path, scene_group) in enumerate(clip_scene_map):
        offset = 0.0
        for scene in scene_group:
            dur = scene["duration_seconds"]
            headline = _escape_ffmpeg_text(scene.get("headline", ""))
            subtext = _escape_ffmpeg_text(scene.get("subtext", ""))
            text_color = scene.get("text_color", "#ffffff")
            out_path = temp_dir / f"scene_{scene['scene_number']}.mp4"

            vf_filters = [f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2"]

            if headline:
                vf_filters.append(
                    f"drawtext=text='{headline}'"
                    f":fontfile={font}"
                    f":fontsize=64:fontcolor={text_color}"
                    f":borderw=3:bordercolor=black"
                    f":x=(w-text_w)/2:y=h*0.40"
                )
            if subtext:
                vf_filters.append(
                    f"drawtext=text='{subtext}'"
                    f":fontfile={font}"
                    f":fontsize=36:fontcolor={text_color}"
                    f":borderw=2:bordercolor=black"
                    f":x=(w-text_w)/2:y=h*0.48"
                )

            vf = ",".join(vf_filters)

            cmd = [
                "ffmpeg", "-y",
                "-i", str(clip_path),
                "-ss", str(offset),
                "-t", str(dur),
                "-vf", vf,
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-r", str(fps),
                str(out_path),
            ]

            console.print(f"  [dim]Trimming scene {scene['scene_number']}...[/dim]")
            subprocess.run(cmd, capture_output=True, text=True)
            trimmed_clips.append(out_path)
            offset += dur

    # Concat
    concat_file = temp_dir / "concat.txt"
    with open(concat_file, "w") as f:
        for clip in trimmed_clips:
            f.write(f"file '{clip}'\n")

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    prefix = output_cfg.get("filename_prefix", "adforge")
    final_path = output_dir / f"{prefix}_{timestamp}.mp4"

    music_path = _pick_music(cfg)
    if music_path:
        vol = assembly_cfg.get("music_volume", 0.3)
        cmd_final = [
            "ffmpeg", "-y",
            "-f", "concat", "-safe", "0",
            "-i", str(concat_file),
            "-i", str(music_path),
            "-filter_complex",
            f"[1:a]volume={vol},afade=t=out:st=8:d=2[a]",
            "-map", "0:v", "-map", "[a]",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-shortest",
            str(final_path),
        ]
    else:
        cmd_final = [
            "ffmpeg", "-y",
            "-f", "concat", "-safe", "0",
            "-i", str(concat_file),
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            str(final_path),
        ]

    console.print("  [dim]Concatenating and adding music...[/dim]")
    result = subprocess.run(cmd_final, capture_output=True, text=True)
    if result.returncode != 0:
        console.print(f"  [red]✗ FFmpeg concat error:[/red]")
        console.print(f"    {result.stderr[-300:]}")

    # Clean up temp
    for f in temp_dir.iterdir():
        f.unlink()
    temp_dir.rmdir()

    return final_path


def assemble_video(
    storyboard: dict, visual_paths: list[Path], cfg: dict, mode: str
) -> Path:
    """Assemble final video from visuals + text overlays + music."""
    _check_ffmpeg()

    if not visual_paths or not any(p.exists() for p in visual_paths):
        console.print("  [red]✗ No visual assets found — cannot assemble video[/red]")
        raise SystemExit(1)

    if mode == "budget":
        return _assemble_budget(storyboard, visual_paths, cfg)
    else:
        return _assemble_premium(storyboard, visual_paths, cfg)
