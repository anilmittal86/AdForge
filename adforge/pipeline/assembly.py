"""FFmpeg video assembly with synchronized continuous narration."""

import hashlib
import random
import shutil
import subprocess
from pathlib import Path

from rich.console import Console

console = Console()


def _check_ffmpeg():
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


def _prompt_hash(prompt: str) -> str:
    return hashlib.md5(prompt.encode("utf-8")).hexdigest()[:12]


def _pick_music(cfg: dict) -> Path | None:
    music_dir = Path(__file__).parent.parent / "assets" / "music"
    tracks = list(music_dir.glob("*.mp3")) + list(music_dir.glob("*.wav"))
    if not tracks:
        console.print("  [dim]No music files found in assets/music/ — skipping music[/dim]")
        return None
    track = random.choice(tracks)
    console.print(f"  [dim]Music track:[/dim] {track.name}")
    return track


def _escape_ffmpeg_text(text: str) -> str:
    return text.replace("'", "\\'").replace(":", "\\:").replace("\\", "\\\\")


def _duration_for_scene(scene: dict) -> float:
    raw = scene.get("duration", scene.get("duration_seconds", 2.5))
    try:
        return float(raw)
    except (TypeError, ValueError):
        return 2.5


def _scene_number(scene: dict, fallback: int) -> int:
    try:
        return int(scene.get("scene_number", fallback))
    except (TypeError, ValueError):
        return fallback


def _run_ffmpeg(cmd: list[str], err_label: str):
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        console.print(f"  [red]✗ FFmpeg error ({err_label}):[/red]")
        console.print(f"    {result.stderr[-400:]}")
        raise SystemExit(1)


def _write_concat_file(clips: list[Path], concat_path: Path):
    with open(concat_path, "w", encoding="utf-8") as f:
        for clip in clips:
            f.write(f"file '{clip}'\n")


def _probe_duration_seconds(media_path: Path) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(media_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        return 0.0
    try:
        return float(result.stdout.strip())
    except ValueError:
        return 0.0


def _scene_filters(width: str, height: str, fps: int, font: str, scene: dict, mode: str) -> str:
    headline = _escape_ffmpeg_text((scene.get("headline") or "").upper())
    text_color = scene.get("text_color", "#ffffff")

    if mode == "budget":
        filters = [
            f"scale={width}:{height}:force_original_aspect_ratio=increase",
            f"crop={width}:{height}",
            f"zoompan=z='min(zoom+0.0015,1.3)':d={int(_duration_for_scene(scene) * fps)}:s={width}x{height}:fps={fps}",
        ]
    else:
        filters = [
            f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2"
        ]

    # Bottom-safe subtitle style caption.
    if headline:
        filters.append(
            f"drawtext=text='{headline}'"
            f":fontfile={font}"
            f":fontsize=58:fontcolor={text_color}"
            f":box=1:boxcolor=black@0.5:boxborderw=20"
            f":x=(w-text_w)/2:y=h-(text_h*2.8)"
        )

    return ",".join(filters)


def _render_scene_clips(
    storyboard: dict, visual_paths: list[Path], cfg: dict, mode: str, temp_dir: Path
) -> list[Path]:
    assembly_cfg = cfg["assembly"]
    resolution = assembly_cfg["output_resolution"]
    width, height = resolution.split("x")
    fps = assembly_cfg["fps"]
    font = assembly_cfg["font"]

    scenes = storyboard.get("scenes", [])
    scene_clips: list[Path] = []
    for idx, scene in enumerate(scenes, start=1):
        scene_num = _scene_number(scene, idx)
        duration = _duration_for_scene(scene)
        input_visual = visual_paths[idx - 1] if idx - 1 < len(visual_paths) else visual_paths[-1]
        out_path = temp_dir / f"scene_{scene_num}.mp4"
        vf = _scene_filters(width, height, fps, font, scene, mode=mode)

        if mode == "budget":
            cmd = [
                "ffmpeg",
                "-y",
                "-loop",
                "1",
                "-i",
                str(input_visual),
                "-vf",
                vf,
                "-t",
                str(duration),
                "-an",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-r",
                str(fps),
                str(out_path),
            ]
        else:
            cmd = [
                "ffmpeg",
                "-y",
                "-i",
                str(input_visual),
                "-ss",
                "0",
                "-t",
                str(duration),
                "-vf",
                vf,
                "-an",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-r",
                str(fps),
                str(out_path),
            ]

        console.print(f"  [dim]Rendering scene {scene_num}...[/dim]")
        _run_ffmpeg(cmd, f"scene {scene_num}")
        scene_clips.append(out_path)
    return scene_clips


def _concat_scene_video(scene_clips: list[Path], temp_dir: Path) -> Path:
    concat_file = temp_dir / "concat.txt"
    _write_concat_file(scene_clips, concat_file)
    concat_video = temp_dir / "concat_video.mp4"
    cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(concat_file),
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        str(concat_video),
    ]
    _run_ffmpeg(cmd, "concat video")
    return concat_video


def _mux_full_narration(
    concat_video: Path, narration_path: Path, final_path: Path, cfg: dict, narration_dur: float
):
    video_source = concat_video
    video_dur = _probe_duration_seconds(concat_video)
    if narration_dur > 0 and video_dur > 0 and video_dur < narration_dur:
        # Extend last video frame so full narration stays covered.
        padded_video = concat_video.parent / "concat_video_padded.mp4"
        pad_seconds = max(0.0, narration_dur - video_dur)
        pad_cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(concat_video),
            "-vf",
            f"tpad=stop_mode=clone:stop_duration={pad_seconds:.3f}",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(padded_video),
        ]
        _run_ffmpeg(pad_cmd, "video pad to narration")
        video_source = padded_video

    music_path = _pick_music(cfg)
    if music_path:
        vol = cfg["assembly"].get("music_volume", 0.3)
        console.print("  [dim]Mixing narration with video[/dim]")
        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(video_source),
            "-i",
            str(narration_path),
            "-i",
            str(music_path),
            "-filter_complex",
            f"[1:a]volume=1.0[n];[2:a]volume={vol},afade=t=out:st={max(0.0, narration_dur - 2.0):.2f}:d=2[m];[n][m]amix=inputs=2:duration=first:dropout_transition=2[a]",
            "-map",
            "0:v",
            "-map",
            "[a]",
            "-t",
            f"{narration_dur:.3f}",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-shortest",
            str(final_path),
        ]
    else:
        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(video_source),
            "-i",
            str(narration_path),
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-t",
            f"{narration_dur:.3f}",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-shortest",
            str(final_path),
        ]
    _run_ffmpeg(cmd, "final mux")


def assemble_video(
    storyboard: dict,
    visual_paths: list[Path],
    narration_path: Path,
    cfg: dict,
    mode: str,
    prompt: str,
) -> Path:
    """Step 5: Assemble final ad with synchronized full narration."""
    _check_ffmpeg()
    if not visual_paths or not any(p.exists() for p in visual_paths):
        console.print("  [red]✗ No visual assets found — cannot assemble video[/red]")
        raise SystemExit(1)
    if not narration_path or not narration_path.exists():
        console.print("  [red]✗ Narration audio not found — cannot assemble video[/red]")
        raise SystemExit(1)

    root = Path(__file__).parent.parent
    output_dir = root / "output" / "video" / _prompt_hash(prompt)
    output_dir.mkdir(parents=True, exist_ok=True)
    final_path = output_dir / "final_ad.mp4"

    temp_dir = root / "output" / "temp"
    temp_dir.mkdir(parents=True, exist_ok=True)

    scene_clips = _render_scene_clips(storyboard, visual_paths, cfg, mode, temp_dir)
    concat_video = _concat_scene_video(scene_clips, temp_dir)
    narration_dur = _probe_duration_seconds(narration_path)
    _mux_full_narration(concat_video, narration_path, final_path, cfg, narration_dur)

    for f in temp_dir.iterdir():
        f.unlink()
    temp_dir.rmdir()
    return final_path
