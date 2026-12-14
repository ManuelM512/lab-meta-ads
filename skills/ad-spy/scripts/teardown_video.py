#!/usr/bin/env python3
"""
Build 02 — Multimodal Video Ad Teardown Pipeline.

Takes MP4 competitor video ads (either a single file or ads.json produced by spy_meta.py),
extracts 3 storyboard keyframes (0.5s, 2.5s, mid) + audio via FFmpeg, transcribes exact
timestamps with local faster-whisper (isolating the 0-3s spoken hook), optionally calls
Gemini Flash or Claude Vision for a structured JSON creative breakdown, and generates:
  1. teardowns.json (machine-readable for Claude Code / Lego System briefs)
  2. reportes/teardown-<slug>.html (Monograph visual storyboard linking theme.css)

Usage examples:
  python skills/ad-spy/scripts/teardown_video.py --ads-json ad-spy-data/holded-es/ads.json --max-videos 3 --provider claude-cli
  python skills/ad-spy/scripts/teardown_video.py --ads-json ad-spy-data/holded-es/ads.json --max-videos 3 --provider agy-cli
  python skills/ad-spy/scripts/teardown_video.py --video path/to/ad.mp4 --provider gemini
  python skills/ad-spy/scripts/teardown_video.py --ads-json ad-spy-data/holded-es/ads.json --provider none --whisper-model tiny
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import html as html_lib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any

import httpx
from rich.console import Console
from rich.table import Table

console = Console()

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_REPORTS_DIR = REPO_ROOT / "reportes"
DEFAULT_DATA_DIR = REPO_ROOT / "ad-spy-data"


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower().strip()).strip("-")[:50] or "video-teardown"


def probe_duration(video_path: Path) -> float:
    try:
        cmd = [
            "ffprobe",
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(video_path),
        ]
        out = subprocess.check_output(cmd, stderr=subprocess.DEVNULL, text=True).strip()
        return max(1.0, float(out))
    except Exception:
        return 15.0


def extract_frames_and_audio(video_path: Path, work_dir: Path) -> tuple[list[tuple[str, Path]], Path | None]:
    work_dir.mkdir(parents=True, exist_ok=True)
    dur = probe_duration(video_path)
    timestamps = [
        ("0.5s (Hook Apertura)", min(0.5, dur * 0.1)),
        ("2.5s (Hook Cierre)", min(2.5, dur * 0.35)),
        (f"{min(8.0, dur * 0.65):.1f}s (Cuerpo/Demo)", min(8.0, dur * 0.65)),
    ]
    frames: list[tuple[str, Path]] = []
    for idx, (label, ts) in enumerate(timestamps, 1):
        out_jpg = work_dir / f"frame_{idx}.jpg"
        cmd = [
            "ffmpeg", "-y", "-ss", f"{ts:.2f}", "-i", str(video_path),
            "-frames:v", "1", "-q:v", "3", str(out_jpg),
        ]
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        if out_jpg.exists() and out_jpg.stat().st_size > 500:
            frames.append((label, out_jpg))

    audio_wav = work_dir / "audio.wav"
    cmd_audio = [
        "ffmpeg", "-y", "-i", str(video_path),
        "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1", str(audio_wav),
    ]
    subprocess.run(cmd_audio, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    if not (audio_wav.exists() and audio_wav.stat().st_size > 1000):
        audio_wav = None
    return frames, audio_wav


def transcribe_audio(audio_path: Path | None, model_size: str = "tiny") -> dict[str, Any]:
    if not audio_path:
        return {"language": "", "hook_0_3s": "", "full_text": "", "segments": []}
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        console.print("[yellow]faster-whisper not installed; skipping transcription.[/yellow]")
        return {"language": "", "hook_0_3s": "", "full_text": "", "segments": []}

    model = WhisperModel(model_size, device="cpu", compute_type="int8")
    try:
        segs_iter, info = model.transcribe(str(audio_path), beam_size=1, vad_filter=True)
        segs_list = list(segs_iter)
    except Exception:
        segs_iter, info = model.transcribe(str(audio_path), beam_size=1)
        segs_list = list(segs_iter)
    segments = []
    hook_parts = []
    full_parts = []
    for seg in segs_list:
        txt = seg.text.strip()
        if not txt:
            continue
        segments.append({"start": round(seg.start, 2), "end": round(seg.end, 2), "text": txt})
        full_parts.append(txt)
        if seg.start <= 3.5:
            hook_parts.append(txt)

    return {
        "language": getattr(info, "language", ""),
        "hook_0_3s": " ".join(hook_parts).strip(),
        "full_text": " ".join(full_parts).strip(),
        "segments": segments,
    }


def detect_scene_cuts(video_path: Path, dur: float, threshold: float = 0.30) -> dict[str, Any]:
    """Use FFmpeg scene-change filter to measure visual pacing and cuts in 0-3s."""
    cmd = [
        "ffmpeg", "-hide_banner", "-i", str(video_path),
        "-vf", f"select='gt(scene,{threshold})',showinfo",
        "-f", "null", "-",
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        cut_times = [round(float(m), 2) for m in re.findall(r"pts_time:([0-9]+\.?[0-9]*)", res.stderr or "")]
    except Exception:
        cut_times = []
    shots = max(1, len(cut_times) + 1)
    avg_shot = round(dur / shots, 2) if dur > 0 else 0.0
    cuts_0_3 = sum(1 for t in cut_times if t <= 3.0)
    pacing = "fast" if avg_shot <= 2.2 else ("medium" if avg_shot <= 4.5 else "slow")
    return {
        "scene_cuts_count": len(cut_times),
        "cuts_in_first_3s": cuts_0_3,
        "avg_shot_duration_s": avg_shot,
        "pacing_class": pacing,
        "cut_timestamps_s": cut_times[:25],
    }


def extract_audio_features(audio_path: Path | None, dur: float, transcript: dict[str, Any]) -> dict[str, Any]:
    """Compute lightweight audio energy (RMS dB) and speech pacing features without heavy deps."""
    rms_db = None
    if audio_path and audio_path.exists():
        try:
            with wave.open(str(audio_path), "rb") as wf:
                nframes = min(wf.getnframes(), 16000 * 60)
                raw = wf.readframes(nframes)
                if len(raw) >= 2:
                    samples = struct.unpack(f"<{len(raw)//2}h", raw)
                    mean_sq = sum(s * s for s in samples) / len(samples)
                    rms = math.sqrt(mean_sq) / 32768.0
                    rms_db = round(20.0 * math.log10(max(rms, 1e-6)), 1)
        except Exception:
            rms_db = None

    segs = transcript.get("segments") or []
    speech_dur = sum(max(0.0, float(s["end"]) - float(s["start"])) for s in segs)
    speech_ratio = round(min(1.0, speech_dur / dur), 2) if dur > 0 else 0.0
    words = len((transcript.get("full_text") or "").split())
    wps = round(words / max(speech_dur, 1.0), 2) if words > 0 else 0.0
    has_speech_0_3 = bool((transcript.get("hook_0_3s") or "").strip())
    profile = "voice_dominant" if speech_ratio >= 0.45 else ("mixed" if speech_ratio >= 0.12 else "music_or_silent")
    return {
        "rms_db": rms_db,
        "speech_ratio": speech_ratio,
        "words_per_second": wps,
        "has_speech_0_3s": has_speech_0_3,
        "audio_profile": profile,
    }


def _build_teardown_prompt(
    ad_meta: dict[str, Any],
    transcript: dict[str, Any],
    video_features: dict[str, Any] | None = None,
) -> str:
    vf = video_features or {}
    return (
        "Eres un Creative Strategist senior de Meta Ads. Analiza los 3 keyframes (0.5s, 2.5s, cuerpo), "
        "los metadatos técnicos de edición/audio y la transcripción del anuncio competidor. "
        "Devuelve EXCLUSIVAMENTE JSON válido sin markdown con estas claves:\n"
        "{\n"
        '  "hook_type": "Problem-Agitation | Pattern Interrupt | Visual Demo | Objection | Callout | Stat | Social Proof",\n'
        '  "visual_hook_0_3s": "Descripción precisa de qué ocurre visualmente en los primeros 3 segundos",\n'
        '  "audio_hook_0_3s": "Frase hablada principal en los primeros 3 segundos",\n'
        '  "on_screen_text_0_3s": "OCR literal del texto visible sobreimpreso en pantalla en 0-3s (o cadena vacía)",\n'
        '  "on_screen_text_body": "OCR de textos/números/precios clave visibles en el cuerpo",\n'
        '  "core_angle": "Dolor principal o deseo que ataca",\n'
        '  "framework_structure": "Ej: Hook -> Agitación -> Demo UI -> Prueba -> CTA",\n'
        '  "offer_detected": "Oferta exacta (trial, descuento, garantía, lead magnet, demo, etc.)",\n'
        '  "cta_text": "Llamado a la acción final",\n'
        '  "why_it_works": "Por qué este creativo probablemente convierte",\n'
        '  "taxonomy": {\n'
        '    "format_class": "ugc | demo_ui | motion_graphics | talking_head | before_after",\n'
        '    "hook_archetype": "objection | problem_question | pattern_interrupt | visual_demo | stat | social_proof",\n'
        '    "visual_proof_type": "screen_demo | real_environment | chart_numbers | testimonial | none",\n'
        '    "offer_present": true,\n'
        '    "risk_reversal_present": false,\n'
        '    "cta_type": "whatsapp | quiz | demo | direct_checkout | soft_learn_more"\n'
        "  },\n"
        '  "remix_hooks_es": ["Hook variante 1 en español", "Hook variante 2 en español", "Hook de objeción en español"]\n'
        "}\n\n"
        f"Advertiser: {ad_meta.get('page_name', 'Unknown')}\n"
        f"Days active: {ad_meta.get('days_active', 'N/D')}\n"
        f"Technical video/audio features: {json.dumps(vf, ensure_ascii=False)}\n"
        f"Ad Copy: {ad_meta.get('body', '')[:500]}\n"
        f"CTA Button: {ad_meta.get('cta_text', '')}\n"
        f"Spoken Hook (0-3s): {transcript.get('hook_0_3s', '')}\n"
        f"Full Transcript: {transcript.get('full_text', '')[:1200]}"
    )


def _extract_json_block(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except Exception:
        m = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:
                pass
    return {"raw_response": text[:1000]}


def call_gemini_teardown(frames: list[tuple[str, Path]], prompt: str, api_key: str) -> dict[str, Any]:
    parts: list[dict[str, Any]] = [{"text": prompt}]
    for _, fpath in frames:
        b64 = base64.b64encode(fpath.read_bytes()).decode("ascii")
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": b64}})

    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    resp = httpx.post(url, json={"contents": [{"parts": parts}]}, timeout=45.0)
    resp.raise_for_status()
    data = resp.json()
    text = data["candidates"][0]["content"]["parts"][0]["text"]
    return _extract_json_block(text)


def call_anthropic_teardown(frames: list[tuple[str, Path]], prompt: str, api_key: str) -> dict[str, Any]:
    content: list[dict[str, Any]] = []
    for _, fpath in frames:
        b64 = base64.b64encode(fpath.read_bytes()).decode("ascii")
        content.append({
            "type": "image",
            "source": {"type": "base64", "media_type": "image/jpeg", "data": b64},
        })
    content.append({"type": "text", "text": prompt})
    resp = httpx.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        json={
            "model": "claude-sonnet-4-20250514",
            "max_tokens": 900,
            "messages": [{"role": "user", "content": content}],
        },
        timeout=45.0,
    )
    resp.raise_for_status()
    data = resp.json()
    text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
    return _extract_json_block(text)


def call_cli_agent_teardown(
    cli_provider: str,
    frames: list[tuple[str, Path]],
    prompt: str,
    cli_model: str = "",
    timeout_s: int = 120,
) -> dict[str, Any]:
    """
    Invokes local `claude` (Claude Code) or `agy` (Antigravity CLI) in non-interactive
    print mode so the user uses their active subscription instead of paid API keys.
    The agent visually reads the extracted JPEG keyframes from disk and outputs strict JSON.
    """
    binary_name = "claude" if cli_provider == "claude-cli" else "agy"
    exe = shutil.which(binary_name)
    if not exe:
        raise RuntimeError(f"CLI `{binary_name}` no encontrado en PATH.")

    frames_dir = str(frames[0][1].parent.resolve())
    frame_lines = "\n".join(
        f"- {lbl}: {fp.resolve()}" for lbl, fp in frames
    )
    full_prompt = (
        "INSTRUCCIÓN DE ARCHIVOS: Leé visualmente estas 3 imágenes JPEG de keyframes extraídas del anuncio "
        "antes de responder (en orden cronológico):\n"
        f"{frame_lines}\n\n"
        + prompt
        + "\n\nRespondé ÚNICAMENTE con el objeto JSON válido, sin texto adicional ni bloques markdown."
    )

    if cli_provider == "claude-cli":
        cmd = [
            exe,
            "-p",
            "--output-format", "text",
            # Solo Read (para los keyframes) y sin conectores MCP: el transcript es texto ajeno.
            "--tools", "Read",
            "--strict-mcp-config",
            "--allowedTools", "Read",
            "--add-dir", frames_dir,
        ]
        if cli_model:
            cmd.extend(["--model", cli_model])
        proc = subprocess.run(
            cmd,
            input=full_prompt,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
            check=False,
        )
    else:
        cmd = [
            exe,
            "-p", full_prompt,
            "--output-format", "text",
            "--disable-slash-commands",
            "--add-dir", frames_dir,
            "--print-timeout", f"{timeout_s}s",
        ]
        if cli_model:
            cmd.extend(["--model", cli_model])
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s + 15,
            check=False,
        )

    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()[:400]
        raise RuntimeError(f"`{binary_name}` devolvió código {proc.returncode}: {err}")

    output = (proc.stdout or "").strip()
    if not output:
        raise RuntimeError(f"`{binary_name}` devolvió salida vacía.")
    return _extract_json_block(output)


def download_mp4(url: str, dest: Path) -> bool:
    if dest.exists() and dest.stat().st_size > 10000:
        return True
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with httpx.Client(headers={"User-Agent": "Mozilla/5.0"}) as client:
            with client.stream("GET", url, timeout=40.0, follow_redirects=True) as r:
                if r.status_code != 200:
                    return False
                with open(dest, "wb") as f:
                    for chunk in r.iter_bytes(16384):
                        f.write(chunk)
        return dest.exists() and dest.stat().st_size > 10000
    except Exception:
        return False


def render_teardown_html(slug: str, items: list[dict[str, Any]], report_path: Path) -> str:
    now_str = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    blocks: list[str] = []
    for idx, it in enumerate(items, 1):
        frame_imgs = []
        for f in it["frames"]:
            rel = os.path.relpath(f["path"], report_path.parent).replace("\\", "/")
            frame_imgs.append(
                f'<div><div style="font-family:var(--font-mono);font-size:10.5px;color:var(--muted);margin-bottom:4px;">{html_lib.escape(f["label"])}</div>'
                f'<img src="{html_lib.escape(rel)}" style="width:100%;max-height:220px;object-fit:cover;border:1px solid var(--border);" /></div>'
            )
        tr = it["transcript"]
        ai = it.get("ai_breakdown") or {}
        ai_section = ""
        if ai and "hook_type" in ai:
            hooks_li = "".join(f"<li>{html_lib.escape(h)}</li>" for h in ai.get("remix_hooks_es", []))
            ai_section = f"""
            <div class="grid-2" style="margin-top:14px;">
              <div class="box top-teal">
                <div class="dossier-kicker teal">ANÁLISIS MULTIMODAL ({html_lib.escape(it['ai_provider'].upper())})</div>
                <p><strong>Tipo de Hook:</strong> {html_lib.escape(str(ai.get('hook_type', '')))}</p>
                <p><strong>Hook Visual (0–3s):</strong> {html_lib.escape(str(ai.get('visual_hook_0_3s', '')))}</p>
                <p><strong>Ángulo / Dolor:</strong> {html_lib.escape(str(ai.get('core_angle', '')))}</p>
                <p><strong>Estructura:</strong> {html_lib.escape(str(ai.get('framework_structure', '')))}</p>
              </div>
              <div class="box top-accent">
                <div class="dossier-kicker">OFERTA Y REMIX PARA LEGO SYSTEM</div>
                <p><strong>Oferta:</strong> {html_lib.escape(str(ai.get('offer_detected', '')))}</p>
                <p><strong>Por qué convierte:</strong> {html_lib.escape(str(ai.get('why_it_works', '')))}</p>
                <ul>{hooks_li}</ul>
              </div>
            </div>
            """
        else:
            ai_section = (
                '<div class="note-box teal"><strong class="lbl">Modo Offline (sin análisis multimodal)</strong>'
                'Se extrajeron keyframes y transcripción exacta con <code>faster-whisper</code>. Usá '
                '<code>--provider claude-cli</code> o <code>--provider agy-cli</code> (con tu suscripción local, sin API key) '
                'o configurá <code>GEMINI_API_KEY</code> / <code>ANTHROPIC_API_KEY</code> para generar el breakdown automático.</div>'
            )

        blocks.append(f"""
        <section>
          <div class="sec-head">
            <span class="sec-num">{idx:02d}</span>
            <h2>{html_lib.escape(it['page_name'])} — Ad #{html_lib.escape(it['ad_archive_id'])} ({it['days_active']}d activos · {it['duration_s']:.1f}s)</h2>
          </div>
          <figure>
            <figcaption>
              <span>STORYBOARD AUTOMÁTICO (FFMPEG)</span>
              <span>IDIOMA DETECTADO: {html_lib.escape(tr.get('language') or 'N/D')}</span>
            </figcaption>
            <div class="grid-3" style="margin:0;">{"".join(frame_imgs)}</div>
          </figure>
          <div class="quote-grid">
            <blockquote>
              <p>“{html_lib.escape(tr.get('hook_0_3s') or '(Sin voz hablada en 0–3s / solo texto visual)')}”</p>
              <footer><span>HOOK HABLADO (0.0s – 3.0s · FASTER-WHISPER)</span></footer>
            </blockquote>
            <blockquote>
              <p>{html_lib.escape((tr.get('full_text') or '(Sin pista de voz detectada)')[:420])}</p>
              <footer><span>TRANSCRIPCIÓN COMPLETA</span></footer>
            </blockquote>
          </div>
          {ai_section}
        </section>
        """)

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Video Ad Teardown — {html_lib.escape(slug)}</title>
  <link rel="stylesheet" href="theme.css" />
</head>
<body>
  <header class="masthead">
    <div class="masthead-inner">
      <a class="brand" href="index.html">LAB <span>//</span> META ADS &amp; AI RESEARCH</a>
      <nav class="top-nav">
        <a href="index.html">Índice</a>
        <a href="ad-spy-4-industrias.html">04 · Ad Spy</a>
        <a href="playbooks-y-arquitectura-tecnica.html">05 · Playbooks &amp; Dev</a>
      </nav>
    </div>
  </header>
  <main class="page">
    <div class="kicker-row">
      <span><span class="kicker-tag">BUILD 02 · VIDEO TEARDOWN</span> &nbsp;/&nbsp; FFMPEG + FASTER-WHISPER + VISION</span>
      <span>GENERADO: {now_str}</span>
    </div>
    <h1>Desarme de Anuncios en Video: {html_lib.escape(slug)}</h1>
    <p class="dek">Storyboard automático de los primeros 3 segundos, transcripción con timestamps exactos y análisis estructurado para replicar hooks ganadores.</p>
    {"".join(blocks)}
  </main>
</body>
</html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Build 02 — Competitor Video Ad Teardown Pipeline")
    parser.add_argument("--ads-json", type=str, help="Path to ads.json generated by spy_meta.py")
    parser.add_argument("--video", type=str, help="Single local .mp4 file to analyze")
    parser.add_argument("--max-videos", type=int, default=3, help="Max videos to process from ads.json")
    parser.add_argument("--whisper-model", type=str, default="tiny", choices=["tiny", "base", "small"], help="faster-whisper model size")
    parser.add_argument(
        "--provider",
        type=str,
        default="auto",
        choices=["auto", "claude-cli", "agy-cli", "gemini", "anthropic", "none"],
        help="Multimodal LLM provider (auto prioriza suscripciones locales claude-cli/agy-cli antes que API keys)",
    )
    parser.add_argument("--cli-model", type=str, default="", help="Modelo opcional para --provider claude-cli o agy-cli")
    parser.add_argument("--cli-timeout", type=int, default=120, help="Timeout en segundos para invocación CLI")
    parser.add_argument("--slug", type=str, help="Output slug")
    args = parser.parse_args()

    if not args.ads_json and not args.video:
        parser.error("Provide --ads-json or --video.")

    targets: list[dict[str, Any]] = []
    if args.ads_json:
        src = Path(args.ads_json)
        data = json.loads(src.read_text(encoding="utf-8"))
        slug = args.slug or src.parent.name
        out_dir = src.parent
        for ad in data.get("ads", []):
            if ad.get("local_video") or ad.get("video_url"):
                targets.append(ad)
            if len(targets) >= args.max_videos:
                break
    else:
        vpath = Path(args.video)
        slug = args.slug or slugify(vpath.stem)
        out_dir = DEFAULT_DATA_DIR / slug
        targets.append({
            "ad_archive_id": slug,
            "page_name": vpath.stem,
            "days_active": 0,
            "body": "",
            "cta_text": "",
            "local_video": str(vpath),
            "video_url": "",
        })

    # Choose AI provider (prioritize local subscription CLIs when auto)
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    anthropic_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
    provider = args.provider
    if provider == "auto":
        if shutil.which("claude"):
            provider = "claude-cli"
        elif shutil.which("agy"):
            provider = "agy-cli"
        elif gemini_key:
            provider = "gemini"
        elif anthropic_key:
            provider = "anthropic"
        else:
            provider = "none"
    console.print(f"[dim]AI teardown provider seleccionado: {provider}[/dim]")

    results: list[dict[str, Any]] = []
    for ad in targets:
        ad_id = str(ad.get("ad_archive_id") or "video")
        vpath = Path(ad["local_video"]) if ad.get("local_video") else (out_dir / "videos" / f"{ad_id}.mp4")
        if not vpath.exists() and ad.get("video_url"):
            console.print(f"[cyan]Downloading MP4 for ad #{ad_id}...[/cyan]")
            if not download_mp4(ad["video_url"], vpath):
                console.print(f"[red]Failed downloading video for ad #{ad_id}[/red]")
                continue
        if not vpath.exists():
            continue

        console.print(f"[cyan]Processing video #{ad_id} ({vpath.name})...[/cyan]")
        work = out_dir / "teardown_assets" / ad_id
        dur = probe_duration(vpath)
        frames, audio_wav = extract_frames_and_audio(vpath, work)
        transcript = transcribe_audio(audio_wav, model_size=args.whisper_model)
        scene_feats = detect_scene_cuts(vpath, dur)
        audio_feats = extract_audio_features(audio_wav, dur, transcript)
        video_features = {**scene_feats, **audio_feats}
        prompt_text = _build_teardown_prompt(ad, transcript, video_features)

        ai_out: dict[str, Any] | None = None
        if provider in {"claude-cli", "agy-cli"} and frames:
            console.print(f"[cyan]Invoking `{provider}` (suscripción local, sin API key) sobre {len(frames)} keyframes...[/cyan]")
            try:
                ai_out = call_cli_agent_teardown(
                    provider,
                    frames,
                    prompt_text,
                    cli_model=args.cli_model,
                    timeout_s=args.cli_timeout,
                )
            except Exception as e:
                console.print(f"[yellow]{provider} call failed: {e}[/yellow]")
        elif provider == "gemini" and gemini_key and frames:
            try:
                ai_out = call_gemini_teardown(frames, prompt_text, gemini_key)
            except Exception as e:
                console.print(f"[yellow]Gemini call failed: {e}[/yellow]")
        elif provider == "anthropic" and anthropic_key and frames:
            try:
                ai_out = call_anthropic_teardown(frames, prompt_text, anthropic_key)
            except Exception as e:
                console.print(f"[yellow]Anthropic call failed: {e}[/yellow]")

        results.append({
            "ad_archive_id": ad_id,
            "page_name": ad.get("page_name", "Unknown"),
            "days_active": ad.get("days_active", 0),
            "duration_s": round(dur, 2),
            "video_path": str(vpath),
            "frames": [{"label": lbl, "path": str(fp)} for lbl, fp in frames],
            "video_features": video_features,
            "transcript": transcript,
            "ai_provider": provider,
            "ai_breakdown": ai_out,
        })

    out_dir.mkdir(parents=True, exist_ok=True)
    out_json = out_dir / "teardowns.json"
    out_json.write_text(json.dumps({"slug": slug, "items": results}, indent=2, ensure_ascii=False), encoding="utf-8")

    report_path = DEFAULT_REPORTS_DIR / f"teardown-{slug}.html"
    report_path.write_text(render_teardown_html(slug, results, report_path), encoding="utf-8")

    tbl = Table(title=f"Video Teardown Summary ({slug} · {provider})")
    tbl.add_column("Ad ID")
    tbl.add_column("Dur(s)", justify="right")
    tbl.add_column("Frames", justify="right")
    tbl.add_column("Hook Type")
    tbl.add_column("Hook 0-3s (Whisper)")
    for r in results:
        htype = str((r.get("ai_breakdown") or {}).get("hook_type") or "—")
        tbl.add_row(r["ad_archive_id"], f"{r['duration_s']:.1f}", str(len(r["frames"])), htype[:22], (r["transcript"]["hook_0_3s"] or "—")[:55])
    console.print(tbl)
    console.print(f"[green][OK] JSON:[/green] {out_json}")
    console.print(f"[green][OK] HTML:[/green] {report_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
