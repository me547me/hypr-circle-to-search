#!/usr/bin/env python3
"""Ultra-low-CPU Hyprland mouse-shake daemon for Hyprland Circle to Search."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import socket
import subprocess
import sys
import time
from collections import deque
from pathlib import Path
from typing import Any, Deque, Dict, Optional, Tuple

HOME = Path.home()
CONFIG_PATH = HOME / ".config" / "mikucts" / "config.json"
CTS_SCRIPT = Path(__file__).resolve().parent / "circle_to_search.py"
UI_LOCK = Path("/tmp/mikucts_ui.lock")

DEFAULT_CFG: Dict[str, Any] = {
    "shake_enabled": True,
    "min_swing_px": 60,
    "reversals_required": 4,
    "window_sec": 0.65,
    "min_total_px": 340,
    "cooldown_sec": 2.2,
    "poll_interval_sec": 0.033,
    "ignore_fullscreen": True,
    "ignore_classes": [
        "steam_app_", "gamescope", "minecraft", "legacy", "prism", "lutris",
        "heroic", "wine", "retroarch", "ppsspp", "rpcs3", "dolphin-emu",
        "osu!", "ddlc", "sober", "roblox", "cs2", "dota2", "terraria",
        "hollow_knight", "celeste", "mpv",
    ],
}


def load_config() -> Dict[str, Any]:
    cfg = dict(DEFAULT_CFG)
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            cfg.update(data)
    except Exception:
        pass
    return cfg


def save_config(cfg: Dict[str, Any]) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_PATH.with_name(f".{CONFIG_PATH.name}.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, CONFIG_PATH)


def notify(title: str, body: str) -> None:
    try:
        subprocess.Popen(
            ["notify-send", "-t", "2400", title, body],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception:
        pass


def find_hypr_socket() -> Optional[Path]:
    xrd = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
    sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", "")
    if sig:
        cand = xrd / "hypr" / sig / ".socket.sock"
        if cand.exists():
            return cand
    hdir = xrd / "hypr"
    if hdir.exists():
        cands = sorted(
            (p / ".socket.sock" for p in hdir.iterdir() if p.is_dir() and (p / ".socket.sock").exists()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if cands:
            return cands[0]
    return None


def hypr_query(sock_path: Path, cmd: str) -> Optional[str]:
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(0.3)
            s.connect(str(sock_path))
            s.sendall(cmd.encode("utf-8"))
            chunks = []
            while True:
                data = s.recv(4096)
                if not data:
                    break
                chunks.append(data)
            return b"".join(chunks).decode("utf-8", errors="ignore")
    except OSError:
        return None


def parse_cursorpos(raw: Optional[str]) -> Optional[Tuple[int, int]]:
    if not raw:
        return None
    m = re.search(r"(-?\d+)\s*,\s*(-?\d+)", raw)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


def is_window_blocked(win: Dict[str, Any], cfg: Dict[str, Any]) -> bool:
    if bool(cfg.get("ignore_fullscreen", True)):
        if win.get("fullscreen") == 2 or win.get("fullscreenClient") == 2:
            return True
    cls = str(win.get("class") or "").lower()
    icls = str(win.get("initialClass") or "").lower()
    title = str(win.get("title") or "").lower()
    hay = f"{cls} {icls} {title}"
    for tok in cfg.get("ignore_classes", []):
        t = str(tok).lower().strip()
        if t and t in hay:
            return True
    if "java" in f"{cls} {icls}" and any(k in title for k in ("minecraft", "fabric", "forge", "legacy")):
        return True
    return False


class ShakeDetector:
    """Detects rapid back-and-forth mouse shake gestures within a sliding time window."""

    def __init__(self) -> None:
        self._samples: Deque[Tuple[float, float, float]] = deque()
        self._last_fire = -1e9

    def _axis_stats(self, vals: list[float], min_swing: float) -> Tuple[int, float]:
        if len(vals) < 3:
            return 0, 0.0
        reversals = 0
        total = 0.0
        direction = 0
        anchor = vals[0]
        last = vals[0]
        for v in vals[1:]:
            total += abs(v - last)
            last = v
            delta = v - anchor
            if direction == 0:
                if abs(delta) >= min_swing:
                    direction = 1 if delta > 0 else -1
                    anchor = v
            elif direction == 1:
                if v > anchor:
                    anchor = v
                elif anchor - v >= min_swing:
                    reversals += 1
                    direction = -1
                    anchor = v
            else:
                if v < anchor:
                    anchor = v
                elif v - anchor >= min_swing:
                    reversals += 1
                    direction = 1
                    anchor = v
        return reversals, total

    def feed(self, t: float, x: float, y: float, cfg: Dict[str, Any]) -> bool:
        window = float(cfg.get("window_sec", 0.65))
        min_swing = float(cfg.get("min_swing_px", 60))
        req_rev = int(cfg.get("reversals_required", 4))
        min_total = float(cfg.get("min_total_px", 340))
        cooldown = float(cfg.get("cooldown_sec", 2.2))

        self._samples.append((t, x, y))
        cutoff = t - window
        while self._samples and self._samples[0][0] < cutoff:
            self._samples.popleft()

        if (t - self._last_fire) < cooldown:
            return False

        xs = [s[1] for s in self._samples]
        ys = [s[2] for s in self._samples]
        rx, tx = self._axis_stats(xs, min_swing)
        ry, ty = self._axis_stats(ys, min_swing)
        if (rx >= req_rev and tx >= min_total) or (ry >= req_rev and ty >= min_total):
            self._last_fire = t
            self._samples.clear()
            return True
        return False


def _is_ui_open() -> bool:
    if not UI_LOCK.exists():
        return False
    try:
        with open(UI_LOCK, "r+") as fh:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                return False
            except BlockingIOError:
                return True
    except OSError:
        return False


def _is_hyprlock_running() -> bool:
    return subprocess.run(["pidof", "hyprlock"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def cmd_toggle() -> int:
    cfg = load_config()
    cfg["shake_enabled"] = not bool(cfg.get("shake_enabled", True))
    save_config(cfg)
    if cfg["shake_enabled"]:
        notify("✨ Circle to Search", "Fare sallama tetiği: AÇIK")
    else:
        notify("🎮 Circle to Search", "Fare sallama tetiği: KAPALI (SUPER+SHIFT+C hâlâ çalışır)")
    return 0


def run_daemon() -> int:
    det = ShakeDetector()
    sock_path: Optional[Path] = find_hypr_socket()
    cfg = load_config()
    cfg_ts = 0.0

    while True:
        now = time.monotonic()
        if (now - cfg_ts) >= 1.5:
            cfg = load_config()
            cfg_ts = now

        poll = max(0.02, min(0.1, float(cfg.get("poll_interval_sec", 0.033))))
        if not bool(cfg.get("shake_enabled", True)):
            time.sleep(0.5)
            continue

        if sock_path is None or not sock_path.exists():
            sock_path = find_hypr_socket()
            time.sleep(0.5)
            continue

        pos = parse_cursorpos(hypr_query(sock_path, "cursorpos"))
        if pos is None:
            sock_path = find_hypr_socket()
            time.sleep(0.25)
            continue

        if det.feed(now, pos[0], pos[1], cfg):
            if _is_hyprlock_running() or _is_ui_open():
                time.sleep(poll)
                continue
            raw_win = hypr_query(sock_path, "j/activewindow")
            blocked = False
            if raw_win:
                try:
                    win_data = json.loads(raw_win)
                    if isinstance(win_data, dict):
                        blocked = is_window_blocked(win_data, cfg)
                except Exception:
                    pass
            if not blocked:
                subprocess.Popen(
                    [sys.executable, str(CTS_SCRIPT)],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )

        time.sleep(poll)


def main() -> int:
    parser = argparse.ArgumentParser(description="Circle to Search mouse-shake daemon")
    parser.add_argument("--toggle", action="store_true")
    args = parser.parse_args()
    if args.toggle:
        return cmd_toggle()
    return run_daemon()


if __name__ == "__main__":
    raise SystemExit(main())
