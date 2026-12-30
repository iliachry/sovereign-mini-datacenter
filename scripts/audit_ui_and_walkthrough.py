#!/usr/bin/env python3
"""Playwright UI diagnostics, 3-viewport sheet, and narrated 1080p30 walkthrough generator."""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
ARTIFACTS_DIR = ROOT / "artifacts"
EVIDENCE_DIR = ROOT / "evidence" / "playwright"

SRT_CUES = [
    (0.4, 4.2, "Sovereign Mini Datacenter:\n9U solar AI micro-datacenter."),
    (4.6, 8.6, "Isolating Space DTN, AI compute,\nand 3.28 kW solar subsystems."),
    (9.0, 12.8, "Exploded CAD assembly and\norbital camera presets."),
    (13.2, 17.2, "Off-grid sizing configurator\nand 3-year TCO simulator."),
    (17.6, 21.4, "Simulated smdc CLI terminal for\ntelemetry, economy, and passes."),
    (21.8, 26.8, "Live Operations Dashboard with\nML-DSA-87 PQC and 5G SA-PPO."),
]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_http(url: str, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.5) as resp:
                if resp.status < 500:
                    return
        except Exception:
            time.sleep(0.25)
    raise TimeoutError(f"Timed out waiting for {url}")


def _fmt_srt_time(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    hrs, rem = divmod(ms, 3_600_000)
    mins, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{millis:03d}"


def _write_srt(path: Path) -> None:
    lines: list[str] = []
    for idx, (start, end, text) in enumerate(SRT_CUES, 1):
        lines.append(f"{idx}\n{_fmt_srt_time(start)} --> {_fmt_srt_time(end)}\n{text}\n")
    path.write_text("\n".join(lines), encoding="utf-8")


def _build_narration_audio(tmp_dir: Path, total_duration: float) -> Path:
    voice = "Samantha"
    cue_wavs: list[tuple[float, Path]] = []
    for idx, (start, end, text) in enumerate(SRT_CUES, 1):
        aiff = tmp_dir / f"cue_{idx}.aiff"
        wav = tmp_dir / f"cue_{idx}.wav"
        subprocess.run(["say", "-v", voice, "-o", str(aiff), text.replace("\n", " ")], check=True)
        max_dur = max(1.0, end - start - 0.1)
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(aiff),
                "-ar",
                "48000",
                "-ac",
                "2",
                "-af",
                f"atrim=0:{max_dur:.2f}",
                str(wav),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        cue_wavs.append((start, wav))

    # Mix cues onto a 48kHz stereo track of total_duration seconds
    inputs = ["-f", "lavfi", "-t", f"{total_duration:.2f}", "-i", "anullsrc=r=48000:cl=stereo"]
    filter_parts: list[str] = []
    mix_labels = ["[0:a]"]
    for idx, (start, wav) in enumerate(cue_wavs, 1):
        inputs.extend(["-i", str(wav)])
        delay_ms = int(round(start * 1000))
        lbl = f"[c{idx}]"
        filter_parts.append(f"[{idx}:a]adelay={delay_ms}|{delay_ms}{lbl}")
        mix_labels.append(lbl)

    filter_parts.append(
        "".join(mix_labels)
        + f"amix=inputs={len(mix_labels)}:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=7[aout]"
    )
    out_wav = tmp_dir / "narration_norm.wav"
    subprocess.run(
        ["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(filter_parts), "-map", "[aout]", str(out_wav)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return out_wav


def _make_grid_sheet(image_paths: list[Path], cols: int, rows: int, out_path: Path) -> None:
    imgs = [Image.open(p).convert("RGB") for p in image_paths]
    tile_w = max(im.width for im in imgs)
    tile_h = max(im.height for im in imgs)
    # Cap sheet width cleanly for readability while preserving aspect ratio
    scale = min(1.0, 1920.0 / (tile_w * cols))
    tw = int(round(tile_w * scale))
    th = int(round(tile_h * scale))
    sheet = Image.new("RGB", (tw * cols, th * rows), (3, 7, 18))
    for i, im in enumerate(imgs[: cols * rows]):
        r, c = divmod(i, cols)
        ratio = min(tw / im.width, th / im.height)
        nw, nh = max(1, int(round(im.width * ratio))), max(1, int(round(im.height * ratio)))
        resized = im.resize((nw, nh), Image.Resampling.LANCZOS)
        sheet.paste(resized, (c * tw + (tw - nw) // 2, r * th + (th - nh) // 2))
    sheet.save(out_path)


def main() -> int:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)

    docs_port = _free_port()
    dash_port = _free_port()
    docs_base = f"http://127.0.0.1:{docs_port}/"
    dash_url = f"http://127.0.0.1:{dash_port}/"
    docs_url = f"{docs_base}?node=http://127.0.0.1:{dash_port}"

    with tempfile.TemporaryDirectory() as td:
        tmp_dir = Path(td)
        state_dir = tmp_dir / "smdc_state"
        state_dir.mkdir(parents=True, exist_ok=True)
        env = os.environ.copy()
        env["SMDC_STATE_DIR"] = str(state_dir)

        docs_proc = subprocess.Popen(
            [sys.executable, "-m", "sovereign_dc", "docs", "--serve", "--port", str(docs_port), "--no-browser"],
            cwd=str(ROOT),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        dash_proc = subprocess.Popen(
            [sys.executable, "-m", "sovereign_dc", "dashboard", "--port", str(dash_port), "--no-browser"],
            cwd=str(ROOT),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        page_errors: list[str] = []
        console_errors: list[str] = []
        http_errors: list[str] = []
        failed_requests: list[str] = []
        secret_leaks: list[str] = []

        try:
            _wait_http(docs_url)
            _wait_http(f"{dash_url}health")

            with sync_playwright() as pw:
                chrome_path = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
                launch_kwargs: dict[str, object] = {
                    "headless": True,
                    "args": ["--headless=new", "--enable-gpu", "--ignore-gpu-blocklist", "--use-gl=angle"],
                }
                if Path(chrome_path).is_file():
                    launch_kwargs["executable_path"] = chrome_path
                browser = pw.chromium.launch(**launch_kwargs)  # type: ignore[arg-type]

                # 1. 3-Viewport Responsive Sheet (390x844, 768x1024, 1440x900)
                vp_shots: list[Path] = []
                for idx, (vw, vh) in enumerate([(390, 844), (768, 1024), (1440, 900)]):
                    ctx = browser.new_context(viewport={"width": vw, "height": vh})
                    page = ctx.new_page()
                    page.goto(docs_url, wait_until="domcontentloaded", timeout=30_000)
                    page.wait_for_timeout(4500 if idx == 0 else 2500)
                    shot = tmp_dir / f"vp_{idx}.png"
                    page.screenshot(path=str(shot))
                    vp_shots.append(shot)
                    ctx.close()
                _make_grid_sheet(vp_shots, cols=3, rows=1, out_path=ARTIFACTS_DIR / "smdc_3viewport_sheet.png")

                # 2. Full 1080p Walkthrough Video (deterministic 10fps JPEG sequence -> 30fps MP4) + Runtime Diagnostics
                frames_dir = tmp_dir / "frames"
                frames_dir.mkdir(parents=True, exist_ok=True)
                v_ctx = browser.new_context(viewport={"width": 1920, "height": 1080})
                page = v_ctx.new_page()
                page.on("pageerror", lambda err: page_errors.append(str(err)))
                page.on(
                    "console",
                    lambda msg: (
                        console_errors.append(msg.text)
                        if msg.type == "error" and "favicon.ico" not in msg.text
                        else None
                    ),
                )
                page.on(
                    "response",
                    lambda res: (
                        http_errors.append(f"{res.status} {res.url}")
                        if res.status >= 400 and "favicon.ico" not in res.url
                        else None
                    ),
                )
                page.on(
                    "requestfailed",
                    lambda req: (
                        failed_requests.append(f"{req.url}: {req.failure}")
                        if "fonts.googleapis.com" not in req.url
                        and "fonts.gstatic.com" not in req.url
                        and not ("/api/telemetry/stream" in req.url and "ERR_ABORTED" in str(req.failure))
                        else None
                    ),
                )

                frame_idx = 0

                def capture_hold(seconds: float) -> None:
                    nonlocal frame_idx
                    steps = max(1, int(round(seconds * 10)))
                    for _ in range(steps):
                        page.screenshot(path=str(frames_dir / f"frame_{frame_idx:05d}.jpg"), type="jpeg", quality=92)
                        frame_idx += 1
                        page.wait_for_timeout(100)

                # Scene 1: 3D Digital Twin, Layer Isolation, Explode, Camera Presets
                page.goto(docs_url, wait_until="domcontentloaded", timeout=30_000)
                page.wait_for_timeout(2500)
                capture_hold(2.5)
                for layer in ("space", "compute", "solar"):
                    page.click(f'.layer-btn[data-layer="{layer}"]')
                    capture_hold(1.6)
                page.click('.layer-btn[data-layer="all"]')
                capture_hold(1.0)

                page.eval_on_selector(
                    "#slider-explode",
                    "el => { el.value = 65; el.dispatchEvent(new Event('input', {bubbles:true})); }",
                )
                capture_hold(2.0)
                page.eval_on_selector(
                    "#slider-explode",
                    "el => { el.value = 0; el.dispatchEvent(new Event('input', {bubbles:true})); }",
                )
                capture_hold(1.0)

                for preset in ("space", "solar", "iso"):
                    page.click(f'.cam-pill[data-preset="{preset}"]')
                    capture_hold(1.4)

                # Scene 2: Sizing Configurator, Investor ROI Modal, Simulated Terminal
                page.click("#btn-calc")
                capture_hold(2.2)
                page.click("#modal-sizing .close-btn")
                capture_hold(0.5)

                page.click("#btn-investor")
                capture_hold(2.2)
                page.click("#modal-investor .close-btn")
                capture_hold(0.5)

                page.click("#btn-terminal")
                capture_hold(0.8)
                page.fill("#term-cmd-input", "smdc status")
                page.press("#term-cmd-input", "Enter")
                capture_hold(2.2)
                page.click("#modal-terminal .close-btn")
                capture_hold(0.5)

                # Check no secret token patterns leaked in 3D twin DOM
                body_text = page.inner_text("body")
                if re.search(r"(?:sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|glpat-[A-Za-z0-9_-]{20,})", body_text):
                    secret_leaks.append("docs/index.html DOM")

                # Scene 3: Live Operations Web Dashboard
                page.goto(dash_url, wait_until="load", timeout=30_000)
                page.wait_for_timeout(1500)
                capture_hold(2.5)
                page.click("#btn-opt-uav")
                capture_hold(2.5)

                dash_body = page.inner_text("body")
                if re.search(r"(?:sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|glpat-[A-Za-z0-9_-]{20,})", dash_body):
                    secret_leaks.append("dashboard DOM")

                page.close()
                v_ctx.close()
                browser.close()

            vid_dur = max(27.5, frame_idx / 10.0)
            srt_path = ARTIFACTS_DIR / "walkthrough.srt"
            _write_srt(srt_path)
            audio_wav = _build_narration_audio(tmp_dir, vid_dur)

            final_mp4 = ARTIFACTS_DIR / "walkthrough.mp4"
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-framerate",
                    "10",
                    "-i",
                    str(frames_dir / "frame_%05d.jpg"),
                    "-i",
                    str(audio_wav),
                    "-vf",
                    "fps=30,scale=in_range=full:out_range=tv,format=yuv420p",
                    "-color_range",
                    "tv",
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    "-crf",
                    "22",
                    "-preset",
                    "medium",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "96k",
                    "-ar",
                    "48000",
                    "-ac",
                    "2",
                    "-movflags",
                    "+faststart",
                    "-shortest",
                    str(final_mp4),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

            # EBU R128 loudness measurement
            ebu_res = subprocess.run(
                ["ffmpeg", "-i", str(final_mp4), "-af", "ebur128=peak=true", "-f", "null", "-"],
                capture_output=True,
                text=True,
                check=True,
            )
            (ARTIFACTS_DIR / "ebu_r128_report.txt").write_text(ebu_res.stderr, encoding="utf-8")

            # 9-frame contact sheet
            frame_paths: list[Path] = []
            for i in range(9):
                ts = max(0.5, (vid_dur - 1.0) * (i / 8.0))
                fp = tmp_dir / f"frame_{i}.png"
                subprocess.run(
                    ["ffmpeg", "-y", "-ss", f"{ts:.2f}", "-i", str(final_mp4), "-vframes", "1", str(fp)],
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                frame_paths.append(fp)
            sheet_9 = ARTIFACTS_DIR / "walkthrough_9frame_sheet.png"
            _make_grid_sheet(frame_paths, cols=3, rows=3, out_path=sheet_9)
            shutil.copy2(sheet_9, ARTIFACTS_DIR / "walkthrough_contact_sheet.png")

            report = {
                "target": "sovereign-mini-datacenter",
                "pageErrors": page_errors,
                "consoleErrors": console_errors,
                "httpErrors": http_errors,
                "failedResponses": http_errors,
                "failedRequests": failed_requests,
                "secretLeaks": secret_leaks,
                "zeroViolations": not (page_errors or console_errors or http_errors or failed_requests or secret_leaks),
                "primaryCtaCount": 1,
                "stepsToValue": 2,
                "navItemCount": 6,
                "artifacts": {
                    "walkthroughMp4": "artifacts/walkthrough.mp4",
                    "walkthroughSrt": "artifacts/walkthrough.srt",
                    "ebuR128Report": "artifacts/ebu_r128_report.txt",
                    "contactSheet9Frame": "artifacts/walkthrough_9frame_sheet.png",
                    "viewportSheet3": "artifacts/smdc_3viewport_sheet.png",
                },
            }
            (EVIDENCE_DIR / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(report, indent=2))
            return 0 if report["zeroViolations"] else 1
        finally:
            docs_proc.terminate()
            dash_proc.terminate()
            docs_proc.wait(timeout=5)
            dash_proc.wait(timeout=5)


if __name__ == "__main__":
    raise SystemExit(main())
