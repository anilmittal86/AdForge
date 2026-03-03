#!/usr/bin/env python3
"""AdForge — AI-Powered D2C Video Ad Generator CLI."""

import os
import sys
import time
from pathlib import Path

import click
import yaml
from rich.console import Console
from rich.table import Table

from pipeline.script import generate_storyboard
from pipeline.visuals import generate_visuals
from pipeline.assembly import assemble_video
from pipeline.preview import generate_preview

console = Console()

CONFIG_PATH = Path(__file__).parent / "config.yaml"


def load_config(mode_override=None, dry_run_override=None):
    """Load config.yaml and apply CLI overrides."""
    with open(CONFIG_PATH, "r") as f:
        cfg = yaml.safe_load(f)
    if mode_override:
        cfg["pipeline"]["mode"] = mode_override
    if dry_run_override is not None:
        cfg["pipeline"]["dry_run"] = dry_run_override
    return cfg


def check_api_key():
    """Ensure GEMINI_API_KEY is set."""
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        console.print(
            "\n[bold red]✗ GEMINI_API_KEY not set.[/bold red]\n"
            "  Get yours at: [link=https://aistudio.google.com]aistudio.google.com[/link]\n"
            "\n  Windows:   set GEMINI_API_KEY=your_key_here"
            "\n  Linux/Mac: export GEMINI_API_KEY=your_key_here\n"
        )
        sys.exit(1)
    return key


def print_cost_summary(steps):
    """Print end-of-run cost summary table."""
    table = Table(title="AdForge Cost Summary", show_lines=True)
    table.add_column("Step", style="cyan")
    table.add_column("Model", style="magenta")
    table.add_column("Cost", style="green", justify="right")

    total = 0.0
    for step_name, model, cost in steps:
        table.add_row(step_name, model, f"${cost:.4f}")
        total += cost

    table.add_row("[bold]TOTAL[/bold]", "", f"[bold]~${total:.4f}[/bold]")
    console.print()
    console.print(table)


@click.group()
def cli():
    """AdForge — AI-Powered D2C Video Ad Generator."""
    pass


@cli.command()
@click.option("--prompt", "-p", required=True, help="Brand/product prompt for the ad.")
@click.option("--mode", "-m", type=click.Choice(["budget", "premium"]), default=None,
              help="Pipeline mode: budget (Imagen 4) or premium (Veo 3.1).")
@click.option("--dry-run", is_flag=True, default=False,
              help="Generate storyboard only — no image/video API calls.")
@click.option("--yes", "-y", is_flag=True, default=False,
              help="Skip cost confirmation prompt.")
def generate(prompt, mode, dry_run, yes):
    """Generate a 10-second vertical video ad from a text prompt."""
    console.print("\n[bold cyan]╔══════════════════════════════════════╗[/bold cyan]")
    console.print("[bold cyan]║   AdForge — Video Ad Generator       ║[/bold cyan]")
    console.print("[bold cyan]╚══════════════════════════════════════╝[/bold cyan]\n")

    api_key = check_api_key()
    cfg = load_config(mode_override=mode, dry_run_override=dry_run if dry_run else None)

    pipeline_mode = cfg["pipeline"]["mode"]
    is_dry_run = cfg["pipeline"]["dry_run"]

    console.print(f"[dim]Mode:[/dim]     [bold]{pipeline_mode}[/bold]")
    console.print(f"[dim]Dry Run:[/dim]  [bold]{is_dry_run}[/bold]")
    console.print(f"[dim]Prompt:[/dim]   {prompt[:80]}{'...' if len(prompt) > 80 else ''}\n")

    cost_steps = []

    # ── Step 1: Generate Storyboard ─────────────
    console.rule("[bold]Step 1 — Storyboard (Gemini Flash)")
    storyboard, storyboard_cost = generate_storyboard(prompt, cfg, api_key)
    cost_steps.append(("Storyboard", cfg["llm"]["model"], storyboard_cost))

    brand = storyboard.get("brand_name", "Brand")
    console.print(f"  Brand:   [bold]{brand}[/bold]")
    console.print(f"  Tagline: {storyboard.get('tagline', '')}")
    console.print(f"  Scenes:  {len(storyboard.get('scenes', []))}")
    console.print(f"  CTA:     {storyboard.get('cta_text', '')} → {storyboard.get('website', '')}\n")

    # ── Dry Run → Preview ───────────────────────
    if is_dry_run:
        console.rule("[bold]Dry Run — Generating Preview")
        preview_path = generate_preview(storyboard, cfg, pipeline_mode)
        console.print(f"\n[green]✓ Preview saved:[/green] {preview_path}")
        cost_steps.append(("Visuals", "—", 0.0))
        cost_steps.append(("Assembly", "—", 0.0))
        cost_steps.append(("Music", "Local", 0.0))
        print_cost_summary(cost_steps)
        return

    # ── Step 2: Generate Visuals ────────────────
    console.rule("[bold]Step 2 — Visuals")
    visual_paths, visual_cost = generate_visuals(storyboard, cfg, api_key, skip_confirm=yes)
    model_name = cfg["imagen"]["model"] if pipeline_mode == "budget" else cfg["veo"]["model"]
    cost_steps.append(("Visuals", model_name, visual_cost))

    # ── Step 3: Assembly ────────────────────────
    console.rule("[bold]Step 3 — Assembly (FFmpeg)")
    output_path = assemble_video(storyboard, visual_paths, cfg, pipeline_mode)
    cost_steps.append(("Assembly", "FFmpeg", 0.0))
    cost_steps.append(("Music", "Local", 0.0))

    console.print(f"\n[bold green]✓ Video ad saved:[/bold green] {output_path}")

    # ── Cost Summary ────────────────────────────
    print_cost_summary(cost_steps)

    # Open in default viewer
    if cfg["output"].get("open_after_render", False):
        import webbrowser
        webbrowser.open(str(output_path))


if __name__ == "__main__":
    cli()
