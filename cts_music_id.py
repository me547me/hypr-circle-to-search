#!/usr/bin/env python3
"""Identify currently playing song via PipeWire monitor (with mic fallback) + ShazamIO."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import struct
import subprocess
import wave
from pathlib import Path
from typing import Dict, Optional, Tuple

TMP_WAV = Path("/tmp/mikucts_audio.wav")


def _default_sink_monitor() -> str:
    try:
        res = subprocess.run(["pactl", "get-default-sink"], capture_output=True, text=True, timeout=1.5)
        sink = res.stdout.strip()
        if sink:
            return f"{sink}.monitor"
    except Exception:
        pass
    return "default"


def _record_wav(source: str, duration_s: float) -> bool:
    TMP_WAV.unlink(missing_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-loglevel",
        "error",
        "-f",
        "pulse",
        "-i",
        source,
        "-t",
        f"{duration_s:.1f}",
        "-ar",
        "44100",
        "-ac",
        "1",
        str(TMP_WAV),
    ]
    rc = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=int(duration_s) + 8).returncode
    return rc == 0 and TMP_WAV.exists() and TMP_WAV.stat().st_size > 2000


def _wav_rms(wav_path: Path) -> float:
    try:
        with wave.open(str(wav_path), "rb") as wf:
            frames = wf.readframes(wf.getnframes())
        if len(frames) < 2:
            return 0.0
        n = len(frames) // 2
        samples = struct.unpack(f"<{n}h", frames[: n * 2])
        if not samples:
            return 0.0
        sq = sum(s * s for s in samples) / len(samples)
        return math.sqrt(sq)
    except Exception:
        return 0.0


def _mpris_fallback() -> Optional[Dict[str, object]]:
    try:
        st = subprocess.run(["playerctl", "status"], capture_output=True, text=True, timeout=1.2)
        if st.returncode != 0 or st.stdout.strip().lower() != "playing":
            return None
        meta = subprocess.run(
            ["playerctl", "metadata", "--format", "{{artist}}|||{{title}}|||{{album}}"],
            capture_output=True,
            text=True,
            timeout=1.2,
        )
        if meta.returncode == 0 and "|||" in meta.stdout:
            parts = meta.stdout.strip().split("|||")
            artist = (parts[0] if len(parts) > 0 else "").strip()
            title = (parts[1] if len(parts) > 1 else "").strip()
            album = (parts[2] if len(parts) > 2 else "").strip()
            if title:
                return {
                    "found": True,
                    "title": title,
                    "artist": artist,
                    "album": album,
                    "source": "Player (MPRIS)",
                    "url": "",
                }
    except Exception:
        pass
    return None


async def _shazam_recognize(wav_path: Path) -> Tuple[bool, Dict[str, object]]:
    from shazamio import Shazam

    shazam = Shazam()
    out = await shazam.recognize(str(wav_path))
    track = out.get("track") if isinstance(out, dict) else None
    if not isinstance(track, dict):
        return False, {}

    title = str(track.get("title") or "").strip()
    artist = str(track.get("subtitle") or "").strip()
    album = ""
    sections = track.get("sections") or []
    for sec in sections:
        if isinstance(sec, dict) and sec.get("type") == "SONG":
            for m in sec.get("metadata") or []:
                if isinstance(m, dict) and str(m.get("title", "")).lower() == "album":
                    album = str(m.get("text") or "").strip()
                    break
    share = track.get("share") or {}
    url = str((share.get("href") if isinstance(share, dict) else "") or track.get("url") or "").strip()
    if not title:
        return False, {}
    return True, {"title": title, "artist": artist, "album": album, "url": url}


def main() -> int:
    parser = argparse.ArgumentParser(description="Identify playing song with ShazamIO")
    parser.add_argument("--duration", type=float, default=5.0)
    parser.add_argument("--test-capture", action="store_true")
    args = parser.parse_args()

    monitor = _default_sink_monitor()
    if args.test_capture:
        ok = _record_wav(monitor, 1.0)
        rms = _wav_rms(TMP_WAV) if ok else 0.0
        print(json.dumps({
            "capture_ok": ok,
            "monitor": monitor,
            "rms": round(rms, 1),
            "bytes": TMP_WAV.stat().st_size if TMP_WAV.exists() else 0,
        }))
        TMP_WAV.unlink(missing_ok=True)
        return 0 if ok else 1

    source_mode = "Sistem Sesi"
    ok = _record_wav(monitor, args.duration)
    rms = _wav_rms(TMP_WAV) if ok else 0.0
    if (not ok or rms < 35.0) and monitor != "default":
        ok_mic = _record_wav("default", args.duration)
        if ok_mic:
            ok = True
            source_mode = "Mikrofon"
            rms = _wav_rms(TMP_WAV)

    if ok and rms >= 20.0:
        try:
            found, data = asyncio.run(_shazam_recognize(TMP_WAV))
            if found:
                data["found"] = True
                data["source"] = f"Shazam ({source_mode})"
                print(json.dumps(data, ensure_ascii=False))
                return 0
        except Exception:
            pass

    mpris = _mpris_fallback()
    if mpris:
        print(json.dumps(mpris, ensure_ascii=False))
        return 0

    print(
        json.dumps(
            {
                "found": False,
                "title": "",
                "artist": "",
                "album": "",
                "source": source_mode,
                "url": "",
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
