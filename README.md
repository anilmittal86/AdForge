```
     _       _  _____
    / \   __| ||  ___|___  _ __ __ _  ___
   / _ \ / _` || |_ / _ \| '__/ _` |/ _ \
  / ___ \ (_| ||  _| (_) | | | (_| |  __/
 /_/   \_\__,_||_|  \___/|_|  \__, |\___|
                               |___/
    AI-Powered D2C Video Ad Generator
```

# AdForge

Generate production-ready 10-second vertical video ads (.mp4) for **Instagram Reels**, **TikTok**, and **YouTube Shorts** — powered by Google Gemini.

**One prompt in → polished video ad out.**

---

## How It Works

1. **Storyboard** — Gemini Flash generates a 4-scene storyboard with headlines, visuals, and timing
2. **Visuals** — Imagen 4 (budget) or Veo 3.1 (premium) generates the images/video
3. **Assembly** — FFmpeg stitches scenes with Ken Burns zoom, text overlays, and music
4. **Output** — A ready-to-post vertical video ad

---

## Setup

### 1. Install Python Dependencies

```bash
pip install -r adforge/requirements.txt
```

### 2. Install FFmpeg

**Windows:**
```bash
winget install ffmpeg
```
Or download from [ffmpeg.org/download.html](https://ffmpeg.org/download.html)

**macOS:**
```bash
brew install ffmpeg
```

**Ubuntu/Debian:**
```bash
sudo apt install ffmpeg
```

### 3. Set Your Gemini API Key

Get a free key at [aistudio.google.com](https://aistudio.google.com)

**Windows (Command Prompt):**
```bash
set GEMINI_API_KEY=your_key_here
```

**Windows (PowerShell):**
```powershell
$env:GEMINI_API_KEY="your_key_here"
```

**Linux / macOS:**
```bash
export GEMINI_API_KEY=your_key_here
```

---

## Usage

All commands run from the `adforge/` directory:

```bash
cd adforge
```

### Dry Run (Free — Storyboard Only)

Preview the storyboard without generating any images or video:

```bash
python main.py generate --prompt "SunGuard SPF 50+ sunscreen — lightweight, reef-safe, tropical vibes" --dry-run
```

This opens an HTML preview in your browser showing all 4 scene cards, cost estimates, and the full storyboard JSON.

### Budget Mode (~$0.16 — Imagen 4 Images)

Generate a video ad using AI-generated still images with Ken Burns zoom:

```bash
python main.py generate --prompt "SunGuard SPF 50+ sunscreen — lightweight, reef-safe, tropical vibes"
```

### Premium Mode (~$2.40 — Veo 3.1 Video)

Generate a video ad using AI-generated video clips:

```bash
python main.py generate --prompt "SunGuard SPF 50+ sunscreen" --mode premium
```

### Skip Cost Confirmation

```bash
python main.py generate --prompt "SunGuard SPF 50+" --yes
```

---

## Cost Comparison

| Mode    | Storyboard    | Visuals                | Total     |
|---------|--------------|------------------------|-----------|
| Dry Run | ~$0.0001     | Free (skipped)         | **~$0.00**|
| Budget  | ~$0.0001     | ~$0.16 (4 Imagen imgs) | **~$0.16**|
| Premium | ~$0.0001     | ~$2.40 (2 Veo clips)  | **~$2.40**|

The cost confirmation prompt appears before every paid API call. Use `--yes` to skip it.

---

## Configuration Reference

Edit `adforge/config.yaml` to customize behavior:

```yaml
# Pipeline mode: "budget" (Imagen 4) or "premium" (Veo 3.1)
pipeline:
  mode: "budget"
  dry_run: false           # true = storyboard only, no image/video cost
  cache_storyboard: true   # reuse cached storyboard JSON on re-runs

# Gemini Flash — storyboard generation
llm:
  model: "gemini-2.0-flash"
  max_output_tokens: 1400
  temperature: 0.9

# Imagen 4 — budget mode image generation
imagen:
  model: "imagen-4-generate-preview-05-20"
  aspect_ratio: "9:16"     # vertical for Reels/TikTok
  number_of_images: 1

# Veo 3.1 — premium mode video generation
veo:
  model: "veo-3.1-fast-generate-preview"
  aspect_ratio: "9:16"
  resolution: "720p"       # "720p" or "1080p"
  duration_seconds: 8

# FFmpeg assembly settings
assembly:
  output_resolution: "1080x1920"
  fps: 30
  font: "Montserrat-Bold"
  text_position: "center"
  watermark: false
  logo_path: ""
  transition: "fade"       # "fade" or "cut"
  music_volume: 0.3        # 0.0 to 1.0

# Output settings
output:
  directory: "./output"
  filename_prefix: "adforge"
  open_after_render: true
```

---

## Adding Music

Drop royalty-free `.mp3` or `.wav` files into `adforge/assets/music/`. AdForge will randomly pick one and mix it into the final video with a fade-out in the last 2 seconds.

If no music files are present, the video is generated without background music.

---

## Project Structure

```
adforge/
├── config.yaml          ← All settings (source of truth)
├── main.py              ← CLI entry point
├── pipeline/
│   ├── script.py        ← Gemini Flash: storyboard JSON generation
│   ├── visuals.py       ← Imagen 4 (budget) or Veo 3.1 (premium)
│   ├── assembly.py      ← FFmpeg: stitch + text overlays + music
│   └── preview.py       ← HTML storyboard preview (dry run)
├── output/              ← Generated videos and previews
├── cache/               ← Cached storyboard JSON by prompt hash
├── assets/
│   └── music/           ← Drop royalty-free .mp3/.wav files here
└── requirements.txt
```

---

## Troubleshooting

### FFmpeg Not Found

Make sure FFmpeg is installed and in your PATH:

```bash
ffmpeg -version
```

If not found, install it using the instructions above.

### Veo Polling Timeout

Veo 3.1 video generation can take 2-8 minutes. AdForge polls every 10 seconds with a 10-minute timeout. If it times out:

- Check your Gemini API quota at [aistudio.google.com](https://aistudio.google.com)
- Try a shorter/simpler prompt
- Switch to budget mode (Imagen 4) for faster results

### GEMINI_API_KEY Not Set

```
✗ GEMINI_API_KEY not set. Get yours at: aistudio.google.com
```

Set the environment variable as shown in the Setup section above.

### Storyboard Cache

If you want to regenerate the storyboard for the same prompt, either:
- Set `cache_storyboard: false` in `config.yaml`
- Delete files in the `cache/` directory

---

## API

AdForge uses **only** the Google Gemini API:
- **Gemini Flash** — storyboard generation (structured JSON)
- **Imagen 4** — image generation (budget mode)
- **Veo 3.1** — video generation (premium mode)

Single API key: `GEMINI_API_KEY`
Single SDK: `google-generativeai`
