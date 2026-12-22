#!/usr/bin/env python3
"""Miku Circle to Search — Material 3 x Google Lens overlay for Hyprland."""

from __future__ import annotations

import argparse
import base64
import fcntl
import json
import math
import os
import re
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCRIPTS_DIR = Path(__file__).resolve().parent


def _preload_layer_shell() -> bool:
    """Preload libgtk4-layer-shell before GTK/libwayland initializes."""
    from ctypes import CDLL

    for name in ("libgtk4-layer-shell.so", "libgtk4-layer-shell.so.0"):
        try:
            CDLL(name)
            return True
        except OSError:
            continue
    return False


_preload_layer_shell()

HOME = Path.home()
LOCK_FILE = Path("/tmp/mikucts_ui.lock")
SCREEN_PNG = Path("/tmp/mikucts_screen.png")
CROP_PNG = Path("/tmp/mikucts_crop.png")
SAVE_DIR = HOME / "Pictures" / "CircleToSearch"
TESSDATA_DIR = HOME / ".local" / "share" / "mikucts" / "tessdata"
MIKUTEXT_CFG = HOME / ".config" / "mikutext" / "config.json"
LOCALD_SCRIPT = SCRIPTS_DIR / "mikutext_locald.py"
CTS_CFG_PATH = HOME / ".config" / "mikucts" / "config.json"
MUSIC_SCRIPT = SCRIPTS_DIR / "cts_music_id.py"
MUSIC_PYTHON = HOME / ".local" / "share" / "mikucts" / "venv" / "bin" / "python"

BROWSER_TOKENS = ("zen", "brave", "firefox", "chrom", "edge", "vivaldi", "opera", "librewolf")

OVERLAY_CSS = """
window, window.background {
    background-color: transparent;
}
.hint-pill {
    background-color: alpha(#141026, 0.80);
    border: 1px solid alpha(#ffffff, 0.24);
    border-radius: 999px;
    padding: 7px 16px;
    color: #f4eeff;
    font-size: 13px;
    font-weight: 700;
}
.action-pill {
    background-color: alpha(#16112a, 0.88);
    border: 1px solid alpha(#ffffff, 0.26);
    border-radius: 22px;
    padding: 6px 8px;
}
button.cts-btn {
    background-color: alpha(#2a2146, 0.88);
    color: #f6f1ff;
    border-radius: 16px;
    border: 1px solid alpha(#ffffff, 0.16);
    padding: 8px 13px;
    font-size: 12.5px;
    font-weight: 700;
}
button.cts-btn:hover {
    background-color: alpha(#3e3168, 0.96);
    border-color: #70f0ff;
}
button.cts-primary {
    background-image: linear-gradient(135deg, #4285f4, #a855f7, #ff7ad9);
    color: #ffffff;
    border: 1px solid alpha(#ffffff, 0.45);
}
button.cts-close {
    padding: 8px 11px;
    background-color: alpha(#401a2d, 0.88);
    color: #ff9ab5;
    border: 1px solid alpha(#ff5d8f, 0.45);
}
.google-bar {
    background-color: alpha(#161228, 0.90);
    border: 1.5px solid alpha(#9b72cb, 0.65);
    border-radius: 999px;
    padding: 6px 10px 6px 16px;
    box-shadow: 0 10px 30px alpha(#000000, 0.50);
}
.g-badge {
    font-size: 18px;
    font-weight: 900;
    color: #70f0ff;
    margin-right: 4px;
}
entry.google-entry {
    background-color: transparent;
    color: #f6f2ff;
    border: none;
    box-shadow: none;
    font-size: 14px;
    font-weight: 600;
    min-height: 36px;
    caret-color: #ff7ad9;
}
entry.google-entry:focus {
    outline: none;
    border: none;
    box-shadow: none;
}
button.bar-icon-btn {
    background-color: alpha(#2c234b, 0.90);
    color: #f4eeff;
    border-radius: 999px;
    border: 1px solid alpha(#ffffff, 0.16);
    min-width: 38px;
    min-height: 38px;
    padding: 0 10px;
    font-size: 16px;
}
button.bar-icon-btn:hover {
    background-color: alpha(#463675, 0.96);
    border-color: #70f0ff;
}
button.bar-icon-active {
    background-image: linear-gradient(135deg, #4285f4, #a855f7, #ff7ad9);
    border-color: #ffffff;
}
.music-card {
    background-color: alpha(#161228, 0.94);
    border: 1.5px solid alpha(#70f0ff, 0.55);
    border-radius: 20px;
    padding: 12px 16px;
    box-shadow: 0 10px 30px alpha(#000000, 0.55);
}
.music-title {
    font-size: 14.5px;
    font-weight: 800;
    color: #ffffff;
}
.music-artist {
    font-size: 12.5px;
    color: #a9efff;
}
.music-meta {
    font-size: 11px;
    color: #b7a8d6;
}
"""

AI_CSS = """
window, window.background {
    background-color: alpha(#140f24, 0.94);
    color: #f5efff;
}
headerbar {
    background-color: alpha(#1b1433, 0.95);
    border-bottom: 1px solid alpha(#ffffff, 0.14);
}
.ai-title {
    font-size: 14px;
    font-weight: 800;
    color: #70f0ff;
}
.ai-meta {
    font-size: 11.5px;
    color: #c2b3e6;
}
.ai-body {
    background-color: alpha(#1e1738, 0.80);
    border: 1px solid alpha(#ffffff, 0.14);
    border-radius: 14px;
    padding: 12px 14px;
    font-size: 13.5px;
    color: #f8f3ff;
}
button.ai-copy {
    background-image: linear-gradient(135deg, #ff7ad9, #70f0ff);
    color: #0d0718;
    font-weight: 800;
    border-radius: 12px;
    padding: 8px 14px;
}
"""


def notify(title: str, body: str, urgency: str = "normal") -> None:
    try:
        subprocess.Popen(
            ["notify-send", "-u", urgency, "-t", "3600", title, body],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception:
        pass


def _load_cts_cfg() -> Dict[str, Any]:
    defaults: Dict[str, Any] = {
        "translate_target": "tr",
        "ocr_langs": "",
        "gemini_api_key": "",
        "gemini_model": "gemini-2.5-flash",
        "local_port": 18088,
    }
    for path in (MIKUTEXT_CFG, CTS_CFG_PATH):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                for k, v in data.items():
                    if k == "gemini_api_key" and not v:
                        continue
                    defaults[k] = v
        except Exception:
            pass
    if not str(defaults.get("gemini_api_key", "")).strip():
        env_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if env_key:
            defaults["gemini_api_key"] = env_key
    return defaults


def _load_mikutext_cfg() -> Dict[str, Any]:
    return _load_cts_cfg()


def _wl_copy_png(png_path: Path) -> None:
    data = png_path.read_bytes()
    proc = subprocess.Popen(
        ["wl-copy", "--type", "image/png"],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    assert proc.stdin is not None
    proc.stdin.write(data)
    proc.stdin.close()
    try:
        proc.wait(timeout=1.5)
    except subprocess.TimeoutExpired:
        pass


def _wl_copy_text(text: str) -> None:
    proc = subprocess.Popen(
        ["wl-copy"],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    assert proc.stdin is not None
    proc.stdin.write(text.encode("utf-8"))
    proc.stdin.close()
    try:
        proc.wait(timeout=1.5)
    except subprocess.TimeoutExpired:
        pass


def _run_ocr(png_path: Path) -> str:
    cmd = ["tesseract", str(png_path), "stdout"]
    if (TESSDATA_DIR / "tur.traineddata").exists():
        cmd += ["--tessdata-dir", str(TESSDATA_DIR), "-l", "tur+eng"]
    else:
        cmd += ["-l", "eng"]
    cmd += ["--psm", "6"]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or "Tesseract OCR hatası")
    return res.stdout.strip()


def _send_ctrl_v() -> None:
    from evdev import UInput, ecodes as E

    ui = UInput({E.EV_KEY: [E.KEY_LEFTCTRL, E.KEY_V]}, name="mikucts-uinput")
    try:
        time.sleep(0.06)
        ui.write(E.EV_KEY, E.KEY_LEFTCTRL, 1)
        ui.syn()
        time.sleep(0.02)
        ui.write(E.EV_KEY, E.KEY_V, 1)
        ui.syn()
        time.sleep(0.03)
        ui.write(E.EV_KEY, E.KEY_V, 0)
        ui.syn()
        time.sleep(0.02)
        ui.write(E.EV_KEY, E.KEY_LEFTCTRL, 0)
        ui.syn()
        time.sleep(0.03)
    finally:
        ui.close()


def _active_window_class() -> str:
    try:
        res = subprocess.run(["hyprctl", "activewindow", "-j"], capture_output=True, text=True, timeout=1.0)
        if res.returncode == 0 and res.stdout.strip():
            data = json.loads(res.stdout)
            return str(data.get("class") or data.get("initialClass") or "").lower()
    except Exception:
        pass
    return ""


def _find_chromium_browser() -> Optional[str]:
    for cand in ("brave", "chromium", "google-chrome", "google-chrome-stable"):
        if subprocess.run(["which", cand], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
            return cand
    return None


def _close_hypr_window(addr: str) -> None:
    if not addr:
        return
    r = subprocess.run(
        ["hyprctl", "dispatch", "closewindow", f"address:{addr}"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=1.0,
    )
    if r.returncode != 0:
        subprocess.run(
            ["hyprctl", "dispatch", f'hl.dsp.window.close({{ address = "{addr}" }})'],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=1.0,
        )


def _list_lens_widgets() -> List[Dict[str, Any]]:
    try:
        res = subprocess.run(["hyprctl", "clients", "-j"], capture_output=True, text=True, timeout=1.0)
        if res.returncode == 0 and res.stdout.strip():
            clients = json.loads(res.stdout)
            out: List[Dict[str, Any]] = []
            for c in clients:
                cls = str(c.get("class") or "").lower()
                if "mikucts_lens" in cls or any(
                    f"{b}-{host}__" in cls
                    for b in ("brave", "chromium", "google-chrome", "chrome")
                    for host in ("www.google.com", "lens.google.com")
                ):
                    out.append(c)
            return out
    except Exception:
        pass
    return []


def _png_dimensions(png_bytes: bytes) -> Tuple[int, int]:
    if len(png_bytes) >= 24 and png_bytes[:8] == b"\x89PNG\r\n\x1a\n":
        try:
            w, h = struct.unpack(">II", png_bytes[16:24])
            if w > 0 and h > 0:
                return int(w), int(h)
        except Exception:
            pass
    return 0, 0


def _encode_compact_for_lens(png_path: Path) -> Tuple[bytes, str, str, int, int]:
    """Scale image to <=1000px JPEG q=88 for blazing-fast Lens upload (fallback: raw PNG)."""
    try:
        import gi

        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf  # noqa: E402

        pb = GdkPixbuf.Pixbuf.new_from_file(str(png_path))
        w, h = pb.get_width(), pb.get_height()
        max_dim = 1000
        if max(w, h) > max_dim:
            scale = max_dim / float(max(w, h))
            nw = max(1, int(round(w * scale)))
            nh = max(1, int(round(h * scale)))
            pb = pb.scale_simple(nw, nh, GdkPixbuf.InterpType.BILINEAR)
            w, h = nw, nh
        ok, buf = pb.save_to_bufferv("jpeg", ["quality"], ["88"])
        if ok and buf:
            return bytes(buf), "image/jpeg", "crop.jpg", int(w), int(h)
    except Exception:
        pass
    raw = png_path.read_bytes()
    w, h = _png_dimensions(raw)
    return raw, "image/png", "crop.png", w, h


def cmd_lens_helper(png_path_str: str) -> int:
    """Open Google Lens from Brave's own session via file:// Origin:null auto-POST."""
    png_path = Path(png_path_str)
    if not png_path.exists():
        return 1

    _wl_copy_png(png_path)
    img_bytes, mime_type, file_name, img_w, img_h = _encode_compact_for_lens(png_path)
    b64 = base64.b64encode(img_bytes).decode("ascii")
    now_ms = int(time.time() * 1000)
    upload_url = f"https://lens.google.com/v3/upload?hl=tr&st={now_ms}"

    html_path = Path("/tmp/mikucts_lens.html")
    html_content = f"""<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="UTF-8">
<meta name="referrer" content="no-referrer">
<title>MikuLensLoader</title>
<style>
  html, body {{
    margin: 0; padding: 0; width: 100%; height: 100%;
    background: #120e21; color: #f4eeff;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    display: flex; align-items: center; justify-content: center;
  }}
  .box {{ text-align: center; padding: 24px; }}
  .spark {{ font-size: 36px; margin-bottom: 12px; }}
  .msg {{ font-size: 15px; font-weight: 600; opacity: 0.92; }}
  .sub {{ font-size: 12px; color: #a9efff; margin-top: 8px; opacity: 0.8; }}
</style>
</head>
<body>
<div class="box">
  <div class="spark">✨</div>
  <div class="msg" id="msg">Google Lens'e gönderiliyor...</div>
  <div class="sub">Kırpılan alan yükleniyor</div>
</div>
<form id="f" method="POST" enctype="multipart/form-data" action="{upload_url}" style="display:none">
  <input id="fileInput" type="file" name="encoded_image">
  <input type="hidden" name="processed_image_dimensions" value="{img_w},{img_h}">
</form>
<script>
(() => {{
  try {{
    const bin = atob("{b64}");
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    const dt = new DataTransfer();
    dt.items.add(new File([bytes], "{file_name}", {{ type: "{mime_type}" }}));
    document.getElementById("fileInput").files = dt.files;
    document.getElementById("f").submit();
  }} catch (err) {{
    document.getElementById("msg").textContent = "Yükleme hatası: " + err;
  }}
}})();
</script>
</body>
</html>
"""
    html_path.write_text(html_content, encoding="utf-8")
    os.chmod(html_path, 0o600)

    # Close any previous Lens side widget so sidebars don't pile up
    for c in _list_lens_widgets():
        addr = str(c.get("address") or "")
        if addr:
            _close_hypr_window(addr)

    file_url = html_path.as_uri()
    browser = _find_chromium_browser()
    if browser:
        launch_cmd = [browser, f"--app={file_url}", "--window-size=470,980"]
    else:
        launch_cmd = ["xdg-open", file_url]

    subprocess.Popen(
        launch_cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    return 0


def cmd_search_helper(query: str) -> int:
    """Open Google Search in the chromeless right-side floating widget."""
    q = query.strip()
    if not q:
        return 0
    url = f"https://www.google.com/search?q={urllib.parse.quote_plus(q)}"
    old_addrs = {str(c.get("address") or "") for c in _list_lens_widgets()}
    for addr in old_addrs:
        if addr:
            _close_hypr_window(addr)
    browser = _find_chromium_browser()
    if browser:
        launch_cmd = [browser, f"--app={url}", "--window-size=470,980"]
    else:
        launch_cmd = ["xdg-open", url]
    subprocess.Popen(
        launch_cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    return 0


def _norm_cmp(text: str) -> str:
    return re.sub(r"[^a-z0-9çğıöşü]+", "", text.lower())


def _batch_translate_gtx(lines: List[str]) -> List[str]:
    if not lines:
        return []
    sep = "\n<<<CTS_SEP>>>\n"
    out: List[str] = []
    chunk: List[str] = []
    chunk_len = 0

    def _flush(items: List[str]) -> None:
        if not items:
            return
        joined = sep.join(items)
        url = (
            "https://translate.googleapis.com/translate_a/single"
            + f"?client=gtx&sl=auto&tl={urllib.parse.quote(str(_load_cts_cfg().get('translate_target', 'tr')))}&dt=t&q=" + urllib.parse.quote(joined)
        )
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        translated = "".join(str(seg[0]) for seg in (data[0] or []) if seg and seg[0])
        parts = re.split(r"\s*<<<\s*CTS_SEP\s*>>>\s*", translated)
        if len(parts) == len(items):
            out.extend(p.strip() for p in parts)
        else:
            # Safe per-line fallback if separator count ever drifted
            for single in items:
                u2 = (
                    "https://translate.googleapis.com/translate_a/single"
                    + f"?client=gtx&sl=auto&tl={urllib.parse.quote(str(_load_cts_cfg().get('translate_target', 'tr')))}&dt=t&q=" + urllib.parse.quote(single)
                )
                r2 = urllib.request.Request(u2, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(r2, timeout=6.0) as resp2:
                    d2 = json.loads(resp2.read().decode("utf-8"))
                t2 = "".join(str(seg[0]) for seg in (d2[0] or []) if seg and seg[0]).strip()
                out.append(t2 or single)

    for ln in lines:
        if chunk and (chunk_len + len(ln) + len(sep)) > 1700:
            _flush(chunk)
            chunk = []
            chunk_len = 0
        chunk.append(ln)
        chunk_len += len(ln) + len(sep)
    _flush(chunk)
    return out


def _translate_screen(png_path: Path) -> List[Tuple[int, int, int, int, str]]:
    """Run Tesseract TSV on full screen and return (x1, y1, x2, y2, tr_text) boxes for foreign lines."""
    cmd = ["tesseract", str(png_path), "stdout"]
    if (TESSDATA_DIR / "tur.traineddata").exists():
        cmd += ["--tessdata-dir", str(TESSDATA_DIR), "-l", "eng+tur"]
    else:
        cmd += ["-l", "eng"]
    cmd += ["--psm", "11", "tsv"]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=25)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or "Tesseract TSV hatası")

    groups: Dict[Tuple[str, str, str, str], List[Tuple[int, int, int, int, str]]] = {}
    for idx, row in enumerate(res.stdout.splitlines()):
        if idx == 0:
            continue
        cols = row.split("\t")
        if len(cols) < 12:
            continue
        try:
            level = int(cols[0])
            conf = float(cols[10])
            x, y, w, h = int(cols[6]), int(cols[7]), int(cols[8]), int(cols[9])
        except ValueError:
            continue
        txt = cols[11].strip()
        if level != 5 or conf < 45 or not txt or w < 4 or h < 6:
            continue
        key = (cols[1], cols[2], cols[3], cols[4])
        groups.setdefault(key, []).append((x, y, x + w, y + h, txt))

    candidates: List[Tuple[int, int, int, int, str]] = []
    for words in groups.values():
        x1 = min(w[0] for w in words)
        y1 = min(w[1] for w in words)
        x2 = max(w[2] for w in words)
        y2 = max(w[3] for w in words)
        if (x2 - x1) < 14 or (y2 - y1) < 8:
            continue
        line_text = " ".join(w[4] for w in words).strip()
        alpha_cnt = sum(1 for ch in line_text if ch.isalpha())
        if alpha_cnt < 2:
            continue
        candidates.append((x1, y1, x2, y2, line_text))

    if not candidates:
        return []

    src_lines = [c[4] for c in candidates]
    tr_lines = _batch_translate_gtx(src_lines)
    translated_boxes: List[Tuple[int, int, int, int, str]] = []
    for (x1, y1, x2, y2, orig), tr in zip(candidates, tr_lines):
        if not tr or _norm_cmp(tr) == _norm_cmp(orig):
            continue
        translated_boxes.append((x1, y1, x2, y2, tr))
    return translated_boxes


def _ask_gemini_vision(png_path: Path, api_key: str) -> Tuple[str, str]:
    b64 = base64.b64encode(png_path.read_bytes()).decode("ascii")
    prompt = (
        "Ekrandan daire içine alınmış bu görseli incele. "
        "Soru, matematik problemi veya kod varsa adım adım çöz; yabancı metinse Türkçeye çevir; "
        "nesne, karakter, ürün veya hata mesajıysa ne olduğunu kısa ve net Türkçe olarak açıkla."
    )
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {"inlineData": {"mimeType": "image/png", "data": b64}},
                ]
            }
        ],
        "generationConfig": {"temperature": 0.2},
    }
    for model in ("gemini-2.5-flash", "gemini-2.5-flash-lite"):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=20.0) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            parts = data["candidates"][0]["content"]["parts"]
            text = "".join(str(p.get("text", "")) for p in parts).strip()
            if text:
                return text, f"Gemini Vision ({model})"
        except Exception:
            continue
    raise RuntimeError("Gemini Vision isteği başarısız oldu")


def _ask_local_with_ocr(png_path: Path, cfg: Dict[str, Any]) -> Tuple[str, str]:
    ocr_text = ""
    try:
        ocr_text = _run_ocr(png_path)
    except Exception:
        ocr_text = ""
    if not ocr_text:
        return (
            "Seçili alanda okunabilir metin bulunamadı.\n\n"
            "Görsel/nesne/karakter analizi için Ctrl+Alt+B menüsünden ücretsiz bir "
            "Gemini API Key eklersen doğrudan görüntü üzerinden yanıt verebilirim. "
            "Şimdilik 🔍 Google Lens butonunu kullanabilirsin!",
            "Çevrimdışı (OCR)",
        )
    res = subprocess.run([sys.executable, str(LOCALD_SCRIPT), "ensure"], capture_output=True, text=True)
    if res.returncode != 0:
        return f"Çıkarılan metin:\n\n{ocr_text}", "Çevrimdışı OCR"

    port = int(cfg.get("local_port", 18088))
    payload = {
        "model": "qwen2.5-3b-instruct",
        "messages": [
            {
                "role": "system",
                "content": (
                    "Ekrandan OCR ile alınan bu metni kısaca ve net Türkçe açıkla; "
                    "yabancı dilse Türkçeye çevir, soru ise çözmeye çalış."
                ),
            },
            {"role": "user", "content": ocr_text},
        ],
        "temperature": 0.2,
        "max_tokens": 512,
    }
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60.0) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    ans = str(data["choices"][0]["message"]["content"]).strip()
    return f"{ans}\n\n— OCR Metni —\n{ocr_text}", "Yerel OCR + Qwen2.5-3B"


def cmd_ai_popup(png_path_str: str) -> int:
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    gi.require_version("Gdk", "4.0")
    from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

    png_path = Path(png_path_str)

    class AiPopupApp(Adw.Application):
        def __init__(self) -> None:
            super().__init__(application_id="com.miku.cts.ai")
            self._answer = ""
            self.connect("activate", self.on_activate)

        def on_activate(self, _app: Adw.Application) -> None:
            prov = Gtk.CssProvider()
            prov.load_from_string(AI_CSS) if hasattr(prov, "load_from_string") else prov.load_from_data(AI_CSS.encode())
            disp = Gdk.Display.get_default()
            if disp:
                Gtk.StyleContext.add_provider_for_display(disp, prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

            win = Adw.ApplicationWindow(application=self, title="Circle to Search — AI")
            win.set_default_size(520, 440)
            win.set_resizable(True)

            root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            win.set_content(root)

            hdr = Adw.HeaderBar()
            t = Gtk.Label(label="✨ AI'ya Sor")
            t.add_css_class("ai-title")
            hdr.set_title_widget(t)
            root.append(hdr)

            body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            body.set_margin_top(12)
            body.set_margin_bottom(12)
            body.set_margin_start(14)
            body.set_margin_end(14)
            body.set_vexpand(True)
            root.append(body)

            meta_lbl = Gtk.Label(label="⏳ Seçili alan analiz ediliyor...")
            meta_lbl.add_css_class("ai-meta")
            meta_lbl.set_halign(Gtk.Align.START)
            body.append(meta_lbl)

            scroll = Gtk.ScrolledWindow()
            scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            scroll.set_vexpand(True)
            scroll.add_css_class("ai-body")
            body.append(scroll)

            out_lbl = Gtk.Label(label="Düşünüyorum...")
            out_lbl.set_wrap(True)
            out_lbl.set_selectable(True)
            out_lbl.set_halign(Gtk.Align.START)
            out_lbl.set_valign(Gtk.Align.START)
            scroll.set_child(out_lbl)

            btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            btn_row.set_halign(Gtk.Align.END)
            copy_btn = Gtk.Button(label="📋 Yanıtı Kopyala")
            copy_btn.add_css_class("ai-copy")
            copy_btn.connect("clicked", lambda _b: self._copy_answer())
            btn_row.append(copy_btn)
            close_btn = Gtk.Button(label="Kapat")
            close_btn.connect("clicked", lambda _b: win.close())
            btn_row.append(close_btn)
            body.append(btn_row)

            key_ctrl = Gtk.EventControllerKey()
            key_ctrl.connect("key-pressed", lambda _c, kv, *_a: (win.close(), True)[1] if kv == Gdk.KEY_Escape else False)
            win.add_controller(key_ctrl)

            win.present()

            def _apply(ans: str, engine: str, elapsed: float) -> bool:
                self._answer = ans
                meta_lbl.set_text(f"✅ {engine}  •  {elapsed:.1f} sn")
                out_lbl.set_text(ans)
                return False

            def _worker() -> None:
                t0 = time.time()
                cfg = _load_mikutext_cfg()
                api_key = str(cfg.get("gemini_api_key", "")).strip()
                try:
                    if api_key:
                        ans, eng = _ask_gemini_vision(png_path, api_key)
                    else:
                        ans, eng = _ask_local_with_ocr(png_path, cfg)
                except Exception as exc:
                    ans, eng = f"Hata oluştu: {exc}", "Hata"
                GLib.idle_add(_apply, ans, eng, time.time() - t0)

            threading.Thread(target=_worker, daemon=True).start()

        def _copy_answer(self) -> None:
            if self._answer:
                _wl_copy_text(self._answer)
                notify("📋 Kopyalandı", "AI yanıtı panoya alındı.", "low")

    return AiPopupApp().run([])


def _run_overlay(auto_close_s: Optional[float]) -> int:
    # Single-instance lock
    lock_fh = open(LOCK_FILE, "w+")
    try:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return 0

    try:
        # Capture frozen desktop screenshot BEFORE mapping overlay
        rc = subprocess.run(["grim", str(SCREEN_PNG)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
        if rc != 0 or not SCREEN_PNG.exists():
            notify("❌ Ekran Yakalanamadı", "grim başarısız oldu.", "critical")
            return 1

        import cairo
        import gi

        gi.require_version("Gtk", "4.0")
        gi.require_version("Gdk", "4.0")
        gi.require_version("GdkPixbuf", "2.0")
        gi.require_version("Pango", "1.0")
        gi.require_version("PangoCairo", "1.0")
        gi.require_version("Gtk4LayerShell", "1.0")

        from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango, PangoCairo, Gtk4LayerShell as LayerShell  # noqa: E402

        bg_surface = cairo.ImageSurface.create_from_png(str(SCREEN_PNG))
        pixbuf = GdkPixbuf.Pixbuf.new_from_file(str(SCREEN_PNG))
        img_w = bg_surface.get_width()
        img_h = bg_surface.get_height()

        def _initial_cursor_pos() -> Tuple[float, float]:
            try:
                res = subprocess.run(["hyprctl", "cursorpos"], capture_output=True, text=True, timeout=0.6)
                if res.returncode == 0 and "," in res.stdout:
                    px_s, py_s = res.stdout.strip().split(",", 1)
                    return float(px_s.strip()), float(py_s.strip())
            except Exception:
                pass
            return img_w * 0.5, img_h * 0.5

        init_mx, init_my = _initial_cursor_pos()

        class CtsOverlayApp(Gtk.Application):
            def __init__(self) -> None:
                super().__init__(application_id="com.miku.cts.overlay")
                self.stroke: List[Tuple[float, float]] = []
                self.selection: Optional[Tuple[int, int, int, int]] = None  # x1, y1, x2, y2 in widget coords
                self.dragging = False
                self.drag_start = (0.0, 0.0)
                self.mouse_x = init_mx
                self.mouse_y = init_my
                self.shift_held = False
                self.translated_boxes: List[Tuple[int, int, int, int, str]] = []
                self.show_translate = False
                self.translating = False
                self.listening_music = False
                self.phase = 0.0
                self.win: Optional[Gtk.Window] = None
                self.darea: Optional[Gtk.DrawingArea] = None
                self.pill: Optional[Gtk.Box] = None
                self.hint: Optional[Gtk.Label] = None
                self.search_entry: Optional[Gtk.Entry] = None
                self.music_btn: Optional[Gtk.Button] = None
                self.translate_btn: Optional[Gtk.Button] = None
                self.music_card: Optional[Gtk.Box] = None
                self._closing = False
                self._anim_id: Optional[int] = None
                self.connect("activate", self.on_activate)

            def _widget_to_img_box(self) -> Optional[Tuple[int, int, int, int]]:
                if not self.selection or not self.darea:
                    return None
                ww = max(1, self.darea.get_width())
                wh = max(1, self.darea.get_height())
                sx = img_w / ww
                sy = img_h / wh
                x1, y1, x2, y2 = self.selection
                ix1 = max(0, min(img_w - 2, int(round(x1 * sx))))
                iy1 = max(0, min(img_h - 2, int(round(y1 * sy))))
                ix2 = max(ix1 + 1, min(img_w, int(round(x2 * sx))))
                iy2 = max(iy1 + 1, min(img_h, int(round(y2 * sy))))
                return (ix1, iy1, ix2, iy2)

            def _save_crop(self) -> Optional[Path]:
                box = self._widget_to_img_box()
                if not box:
                    return None
                ix1, iy1, ix2, iy2 = box
                cw, ch = ix2 - ix1, iy2 - iy1
                if cw < 12 or ch < 12:
                    return None
                sub = pixbuf.new_subpixbuf(ix1, iy1, cw, ch)
                sub.savev(str(CROP_PNG), "png", [], [])
                return CROP_PNG

            def _close(self) -> None:
                if self._closing:
                    return
                self._closing = True
                if self._anim_id is not None:
                    GLib.source_remove(self._anim_id)
                    self._anim_id = None
                self.quit()

            def _do_action(self, action: str) -> None:
                if action == "cancel":
                    self._close()
                    return
                if not self.selection:
                    notify("✨ Önce Daire İçine Al", "Fareyle ekranda aratmak istediğin yeri çiz.", "low")
                    return
                crop = self._save_crop()
                if not crop:
                    return

                if action == "lens":
                    self._close()
                    subprocess.Popen(
                        [sys.executable, str(Path(__file__).resolve()), "--lens-helper", str(crop)],
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        start_new_session=True,
                    )
                elif action == "ocr":
                    self._close()
                    def _ocr_bg() -> None:
                        try:
                            txt = _run_ocr(crop)
                            if txt:
                                _wl_copy_text(txt)
                                prev = " ".join(txt.split())[:90]
                                notify("📝 Metin Kopyalandı", prev)
                            else:
                                notify("📝 Metin Bulunamadı", "Seçili alanda okunabilir yazı yok.", "low")
                        except Exception as exc:
                            notify("❌ OCR Hatası", str(exc)[:140], "critical")
                    subprocess.Popen(
                        [sys.executable, "-c",
                         f"import sys; sys.path.insert(0,{str(SCRIPTS_DIR)!r}); import circle_to_search as c; "
                         f"t=c._run_ocr(c.Path({str(crop)!r})); "
                         f"c._wl_copy_text(t) if t else None; "
                         f"c.notify('📝 Metin Kopyalandı', ' '.join(t.split())[:90]) if t else c.notify('📝 Metin Bulunamadı', 'Seçili alanda yazı yok.', 'low')"],
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        start_new_session=True,
                    )
                    del _ocr_bg
                elif action == "ai":
                    self._close()
                    subprocess.Popen(
                        [sys.executable, str(Path(__file__).resolve()), "--ai-popup", str(crop)],
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        start_new_session=True,
                    )
                elif action == "copy":
                    SAVE_DIR.mkdir(parents=True, exist_ok=True)
                    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                    out_file = SAVE_DIR / f"cts_{ts}.png"
                    out_file.write_bytes(crop.read_bytes())
                    _wl_copy_png(crop)
                    self._close()
                    notify("📋 Görsel Kopyalandı", f"Panoya alındı & kaydedildi: {out_file.name}")

            def _place_pill(self) -> None:
                if not self.pill or not self.darea or not self.selection:
                    return
                x1, y1, x2, y2 = self.selection
                ww = max(1, self.darea.get_width())
                wh = max(1, self.darea.get_height())
                try:
                    _min_w, nat_w, _, _ = self.pill.measure(Gtk.Orientation.HORIZONTAL, -1)
                    _min_h, nat_h, _, _ = self.pill.measure(Gtk.Orientation.VERTICAL, -1)
                    pill_w = max(460, int(nat_w))
                    pill_h = max(48, int(nat_h))
                except Exception:
                    pill_w = 560
                    pill_h = 54
                px = int(max(14, min(ww - pill_w - 14, (x1 + x2 - pill_w) * 0.5)))
                if y2 + pill_h + 18 <= wh:
                    py = int(y2 + 12)
                elif y1 - pill_h - 14 >= 54:
                    py = int(y1 - pill_h - 12)
                else:
                    py = int(max(54, wh - pill_h - 24))
                self.pill.set_margin_start(px)
                self.pill.set_margin_top(py)
                self.pill.set_visible(True)

            def _draw_gemini_star(
                self,
                cr: cairo.Context,
                cx: float,
                cy: float,
                radius: float,
                angle: float = 0.0,
            ) -> None:
                """Draw the iconic 4-point concave cubic-Bezier Gemini sparkle."""
                k = radius * 0.18
                cr.save()
                cr.translate(cx, cy)
                cr.rotate(angle)
                cr.new_path()
                cr.move_to(0.0, -radius)
                cr.curve_to(k, -k, k, -k, radius, 0.0)
                cr.curve_to(k, k, k, k, 0.0, radius)
                cr.curve_to(-k, k, -k, k, -radius, 0.0)
                cr.curve_to(-k, -k, -k, -k, 0.0, -radius)
                cr.close_path()
                cr.restore()

            def _draw_rounded_rect(self, cr: cairo.Context, x: float, y: float, w: float, h: float, r: float) -> None:
                r = max(0.0, min(r, w * 0.5, h * 0.5))
                cr.new_sub_path()
                cr.arc(x + w - r, y + r, r, -math.pi * 0.5, 0)
                cr.arc(x + w - r, y + h - r, r, 0, math.pi * 0.5)
                cr.arc(x + r, y + h - r, r, math.pi * 0.5, math.pi)
                cr.arc(x + r, y + r, r, math.pi, math.pi * 1.5)
                cr.close_path()

            def _on_draw(self, area: Gtk.DrawingArea, cr: cairo.Context, width: int, height: int) -> None:
                # 1) Frozen screenshot
                cr.save()
                cr.scale(width / img_w, height / img_h)
                cr.set_source_surface(bg_surface, 0, 0)
                cr.paint()
                cr.restore()

                # 2) Subtle tinted scrim
                active_box = None
                if self.selection:
                    active_box = self.selection
                elif self.dragging and len(self.stroke) >= 2:
                    xs = [p[0] for p in self.stroke]
                    ys = [p[1] for p in self.stroke]
                    active_box = (min(xs), min(ys), max(xs), max(ys))

                cr.set_source_rgba(0.05, 0.03, 0.11, 0.34)
                if active_box:
                    x1, y1, x2, y2 = active_box
                    cr.rectangle(0, 0, width, height)
                    self._draw_rounded_rect(cr, x1, y1, max(1, x2 - x1), max(1, y2 - y1), 16)
                    cr.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
                    cr.fill()
                    cr.set_fill_rule(cairo.FILL_RULE_WINDING)
                else:
                    cr.rectangle(0, 0, width, height)
                    cr.fill()

                # 2b) Full-screen Turkish translate overlays (PangoCairo)
                if self.show_translate and self.translated_boxes:
                    sx_w = width / img_w
                    sy_w = height / img_h
                    for bx1, by1, bx2, by2, tr_text in self.translated_boxes:
                        wx1 = bx1 * sx_w - 3.0
                        wy1 = by1 * sy_w - 2.0
                        bw = max(36.0, (bx2 - bx1) * sx_w + 8.0)
                        bh = max(16.0, (by2 - by1) * sy_w + 4.0)
                        font_px = max(9, min(22, int(bh * 0.62)))
                        layout = PangoCairo.create_layout(cr)
                        layout.set_width(int(max(bw, 80.0) * Pango.SCALE))
                        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
                        fdesc = Pango.FontDescription()
                        fdesc.set_family("Sans")
                        fdesc.set_weight(Pango.Weight.SEMIBOLD)
                        fdesc.set_absolute_size(font_px * Pango.SCALE)
                        layout.set_font_description(fdesc)
                        layout.set_text(tr_text, -1)
                        _ink, logical = layout.get_pixel_extents()
                        draw_w = max(bw, logical.width + 10.0)
                        draw_h = max(bh, logical.height + 6.0)
                        cr.save()
                        self._draw_rounded_rect(cr, wx1, wy1, draw_w, draw_h, 6.0)
                        cr.set_source_rgba(0.06, 0.04, 0.14, 0.91)
                        cr.fill_preserve()
                        cr.set_source_rgba(0.44, 0.94, 1.00, 0.55)
                        cr.set_line_width(1.1)
                        cr.stroke()
                        cr.set_source_rgba(0.97, 0.96, 1.00, 0.98)
                        cr.move_to(wx1 + 5.0, wy1 + (draw_h - logical.height) * 0.5)
                        PangoCairo.show_layout(cr, layout)
                        cr.restore()

                # 3) Animated Google x Miku glowing screen border
                grad = cairo.LinearGradient(
                    0, 0,
                    width * (0.5 + 0.5 * math.cos(self.phase)),
                    height * (0.5 + 0.5 * math.sin(self.phase)),
                )
                grad.add_color_stop_rgba(0.00, 0.26, 0.52, 0.96, 0.85)  # Google Blue
                grad.add_color_stop_rgba(0.28, 1.00, 0.48, 0.85, 0.85)  # Miku Pink
                grad.add_color_stop_rgba(0.55, 0.44, 0.94, 1.00, 0.85)  # Miku Cyan
                grad.add_color_stop_rgba(0.80, 0.20, 0.66, 0.33, 0.85)  # Google Green
                grad.add_color_stop_rgba(1.00, 0.98, 0.74, 0.02, 0.85)  # Google Yellow

                cr.save()
                cr.set_source(grad)
                cr.set_line_width(10.0)
                cr.rectangle(0, 0, width, height)
                cr.stroke()
                cr.restore()

                # 4) Highlight box around selected area
                if active_box:
                    x1, y1, x2, y2 = active_box
                    cr.save()
                    self._draw_rounded_rect(cr, x1, y1, max(1, x2 - x1), max(1, y2 - y1), 16)
                    cr.set_source(grad)
                    cr.set_line_width(3.6)
                    cr.stroke()
                    cr.restore()

                # 5) Freehand glowing neon stroke while circling
                if self.dragging and len(self.stroke) >= 2:
                    cr.save()
                    cr.set_line_cap(cairo.LINE_CAP_ROUND)
                    cr.set_line_join(cairo.LINE_JOIN_ROUND)
                    cr.move_to(self.stroke[0][0], self.stroke[0][1])
                    for px, py in self.stroke[1:]:
                        cr.line_to(px, py)
                    cr.set_source_rgba(1.0, 0.48, 0.85, 0.35)
                    cr.set_line_width(13.0)
                    cr.stroke_preserve()
                    cr.set_source(grad)
                    cr.set_line_width(5.0)
                    cr.stroke()
                    cr.restore()

                # 6) Animated Gemini 4-point star logo + twinkling mini-sparkles next to cursor
                ox = 26.0 if self.mouse_x + 56.0 <= width else -26.0
                oy = 26.0 if self.mouse_y + 56.0 <= height else -26.0
                gx = self.mouse_x + ox
                gy = self.mouse_y + oy

                # Soft breathing halo
                halo_r = 26.0 + 4.0 * math.sin(self.phase * 2.2)
                halo = cairo.RadialGradient(gx, gy, 2.0, gx, gy, halo_r)
                halo.add_color_stop_rgba(0.0, 0.56, 0.45, 0.96, 0.46)
                halo.add_color_stop_rgba(0.55, 0.26, 0.52, 0.96, 0.18)
                halo.add_color_stop_rgba(1.0, 0.44, 0.94, 1.00, 0.0)
                cr.save()
                cr.set_source(halo)
                cr.arc(gx, gy, halo_r, 0.0, 2.0 * math.pi)
                cr.fill()
                cr.restore()

                # Main Gemini sparkle gradient (blue -> violet -> coral/pink -> cyan)
                gem_grad = cairo.LinearGradient(
                    gx - 14.0 * math.cos(self.phase),
                    gy - 14.0 * math.sin(self.phase),
                    gx + 14.0 * math.cos(self.phase),
                    gy + 14.0 * math.sin(self.phase),
                )
                gem_grad.add_color_stop_rgba(0.00, 0.26, 0.52, 0.96, 0.98)  # #4285f4
                gem_grad.add_color_stop_rgba(0.36, 0.61, 0.45, 0.80, 0.98)  # #9b72cb
                gem_grad.add_color_stop_rgba(0.70, 0.85, 0.40, 0.44, 0.98)  # #d96570
                gem_grad.add_color_stop_rgba(1.00, 0.44, 0.94, 1.00, 0.98)  # #70f0ff

                main_r = 13.5 + 2.2 * math.sin(self.phase * 2.2)
                main_ang = (self.phase * 2.4) if self.dragging else (0.22 * math.sin(self.phase * 1.4))

                cr.save()
                self._draw_gemini_star(cr, gx, gy, main_r, main_ang)
                cr.set_source(gem_grad)
                cr.fill_preserve()
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.55)
                cr.set_line_width(1.0)
                cr.stroke()
                cr.restore()

                # Two twinkling secondary mini-sparkles
                for sx_off, sy_off, phase_shift, col in (
                    (14.0, -12.0, 0.0, (0.44, 0.94, 1.00)),
                    (-12.0, 11.0, math.pi * 0.85, (1.00, 0.58, 0.86)),
                ):
                    tw = 0.5 + 0.5 * math.sin(self.phase * 3.1 + phase_shift)
                    mini_r = 3.2 + 3.0 * tw
                    cr.save()
                    self._draw_gemini_star(cr, gx + sx_off, gy + sy_off, mini_r, -main_ang * 0.8 + phase_shift)
                    cr.set_source_rgba(col[0], col[1], col[2], 0.35 + 0.65 * tw)
                    cr.fill()
                    cr.restore()

            def _on_motion(self, _c: Gtk.EventControllerMotion, x: float, y: float) -> None:
                self.mouse_x = x
                self.mouse_y = y

            def _on_drag_begin(self, _g: Gtk.GestureDrag, x: float, y: float) -> None:
                if self.win:
                    self.win.set_focus(None)
                self.mouse_x = x
                self.mouse_y = y
                self.dragging = True
                self.drag_start = (x, y)
                self.stroke = [(x, y)]
                self.selection = None
                if self.pill:
                    self.pill.set_visible(False)
                if self.darea:
                    self.darea.queue_draw()

            def _on_drag_update(self, _g: Gtk.GestureDrag, ox: float, oy: float) -> None:
                if not self.dragging:
                    return
                sx, sy = self.drag_start
                self.mouse_x = sx + ox
                self.mouse_y = sy + oy
                self.stroke.append((self.mouse_x, self.mouse_y))
                if self.darea:
                    self.darea.queue_draw()

            def _on_drag_end(self, _g: Gtk.GestureDrag, _ox: float, _oy: float) -> None:
                if not self.dragging:
                    return
                self.dragging = False
                if len(self.stroke) >= 2 and self.darea:
                    ww = self.darea.get_width()
                    wh = self.darea.get_height()
                    xs = [p[0] for p in self.stroke]
                    ys = [p[1] for p in self.stroke]
                    pad = 8
                    x1 = max(0, int(min(xs) - pad))
                    y1 = max(0, int(min(ys) - pad))
                    x2 = min(ww, int(max(xs) + pad))
                    y2 = min(wh, int(max(ys) + pad))
                    if (x2 - x1) >= 24 and (y2 - y1) >= 24:
                        self.selection = (x1, y1, x2, y2)
                        self.stroke = []
                        if self.shift_held:
                            self._place_pill()
                            self.darea.queue_draw()
                            return
                        # Instant zero-prompt Google Lens side widget!
                        self._do_action("lens")
                        return
                self.stroke = []
                if self.darea:
                    self.darea.queue_draw()

            def _on_key(self, _c: Gtk.EventControllerKey, keyval: int, _kc: int, state: object) -> bool:
                if keyval in (Gdk.KEY_Shift_L, Gdk.KEY_Shift_R):
                    self.shift_held = True
                    return False
                try:
                    self.shift_held = bool(state & Gdk.ModifierType.SHIFT_MASK)  # type: ignore[operator]
                except Exception:
                    pass
                if self.search_entry and self.search_entry.has_focus():
                    if keyval == Gdk.KEY_Escape:
                        if self.search_entry.get_text():
                            self.search_entry.set_text("")
                            if self.win:
                                self.win.set_focus(None)
                        else:
                            self._close()
                        return True
                    return False
                if keyval == Gdk.KEY_Escape:
                    self._close()
                    return True
                if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_1):
                    self._do_action("lens")
                    return True
                if keyval == Gdk.KEY_2:
                    self._do_action("ocr")
                    return True
                if keyval == Gdk.KEY_3:
                    self._do_action("ai")
                    return True
                if keyval == Gdk.KEY_4:
                    self._do_action("copy")
                    return True
                return False

            def _on_key_release(self, _c: Gtk.EventControllerKey, keyval: int, _kc: int, _state: object) -> None:
                if keyval in (Gdk.KEY_Shift_L, Gdk.KEY_Shift_R):
                    self.shift_held = False

            def on_activate(self, _app: Gtk.Application) -> None:
                prov = Gtk.CssProvider()
                prov.load_from_string(OVERLAY_CSS) if hasattr(prov, "load_from_string") else prov.load_from_data(OVERLAY_CSS.encode())
                disp = Gdk.Display.get_default()
                if disp:
                    Gtk.StyleContext.add_provider_for_display(disp, prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

                win = Gtk.Window(application=self)
                win.set_decorated(False)
                win.set_title("Miku Circle to Search")
                self.win = win

                LayerShell.init_for_window(win)
                LayerShell.set_layer(win, LayerShell.Layer.OVERLAY)
                LayerShell.set_namespace(win, "miku-circle-to-search")
                LayerShell.set_exclusive_zone(win, -1)
                LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.EXCLUSIVE)
                for edge in (
                    LayerShell.Edge.TOP,
                    LayerShell.Edge.BOTTOM,
                    LayerShell.Edge.LEFT,
                    LayerShell.Edge.RIGHT,
                ):
                    LayerShell.set_anchor(win, edge, True)

                overlay = Gtk.Overlay()
                win.set_child(overlay)

                darea = Gtk.DrawingArea()
                darea.set_hexpand(True)
                darea.set_vexpand(True)
                darea.set_draw_func(self._on_draw)
                try:
                    darea.set_cursor(Gdk.Cursor.new_from_name("crosshair", None))
                except Exception:
                    pass
                overlay.set_child(darea)
                self.darea = darea

                motion = Gtk.EventControllerMotion()
                motion.connect("motion", self._on_motion)
                motion.connect("enter", self._on_motion)
                darea.add_controller(motion)

                drag = Gtk.GestureDrag()
                drag.set_button(1)
                drag.connect("drag-begin", self._on_drag_begin)
                drag.connect("drag-update", self._on_drag_update)
                drag.connect("drag-end", self._on_drag_end)
                darea.add_controller(drag)

                rclick = Gtk.GestureClick()
                rclick.set_button(3)
                rclick.connect("pressed", lambda *_a: self._close())
                darea.add_controller(rclick)

                hint = Gtk.Label(label="✨ Daire içine al → Direkt Yan Panelde Google Lens  •  Shift+Çiz: OCR / AI / Kopyala  •  ESC: İptal")
                hint.add_css_class("hint-pill")
                hint.set_halign(Gtk.Align.CENTER)
                hint.set_valign(Gtk.Align.START)
                hint.set_margin_top(20)
                hint.set_can_target(False)
                overlay.add_overlay(hint)
                self.hint = hint

                pill = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                pill.add_css_class("action-pill")
                pill.set_halign(Gtk.Align.START)
                pill.set_valign(Gtk.Align.START)
                pill.set_visible(False)

                buttons = (
                    ("🔍 Google Lens", "lens", "cts-primary"),
                    ("📝 Metin Kopyala", "ocr", ""),
                    ("✨ AI'ya Sor", "ai", ""),
                    ("📋 Görseli Kopyala", "copy", ""),
                    ("✕", "cancel", "cts-close"),
                )
                for label, act, extra_cls in buttons:
                    btn = Gtk.Button(label=label)
                    btn.add_css_class("cts-btn")
                    if extra_cls:
                        btn.add_css_class(extra_cls)
                    btn.connect("clicked", lambda _b, a=act: self._do_action(a))
                    pill.append(btn)

                overlay.add_overlay(pill)
                self.pill = pill

                # Music result / listening card (shown just above bottom Google Search bar)
                music_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                music_card.add_css_class("music-card")
                music_card.set_halign(Gtk.Align.CENTER)
                music_card.set_valign(Gtk.Align.END)
                music_card.set_margin_bottom(88)
                music_card.set_visible(False)
                overlay.add_overlay(music_card)
                self.music_card = music_card

                def _clear_music_card() -> None:
                    while (child := music_card.get_first_child()) is not None:
                        music_card.remove(child)

                def _show_music_status(msg: str) -> None:
                    _clear_music_card()
                    lbl = Gtk.Label(label=msg)
                    lbl.add_css_class("music-title")
                    music_card.append(lbl)
                    music_card.set_visible(True)

                def _open_url_widget(url_str: str) -> None:
                    self._close()
                    browser = _find_chromium_browser()
                    if browser and "google.com" in url_str:
                        subprocess.Popen([browser, f"--app={url_str}", "--window-size=470,980"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
                    else:
                        subprocess.Popen(["xdg-open", url_str], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

                def _show_music_result(data: Dict[str, Any]) -> None:
                    self.listening_music = False
                    if self.music_btn:
                        self.music_btn.remove_css_class("bar-icon-active")
                    _clear_music_card()
                    if not data.get("found"):
                        lbl = Gtk.Label(label="🎵 Çalan şarkı bulunamadı")
                        lbl.add_css_class("music-title")
                        sub = Gtk.Label(label="Ses seviyesini biraz açıp tekrar dene.")
                        sub.add_css_class("music-meta")
                        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                        row.set_halign(Gtk.Align.CENTER)
                        row.append(lbl)
                        xbtn = Gtk.Button(label="✕")
                        xbtn.add_css_class("cts-btn")
                        xbtn.add_css_class("cts-close")
                        xbtn.connect("clicked", lambda _b: music_card.set_visible(False))
                        row.append(xbtn)
                        music_card.append(row)
                        music_card.append(sub)
                        music_card.set_visible(True)
                        return

                    title = str(data.get("title") or "")
                    artist = str(data.get("artist") or "")
                    source = str(data.get("source") or "")
                    query = f"{artist} {title}".strip()

                    hdr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                    info_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                    info_col.set_hexpand(True)
                    tl = Gtk.Label(label=f"🎵 {title}")
                    tl.add_css_class("music-title")
                    tl.set_halign(Gtk.Align.START)
                    al = Gtk.Label(label=artist or "Bilinmeyen Sanatçı")
                    al.add_css_class("music-artist")
                    al.set_halign(Gtk.Align.START)
                    ml = Gtk.Label(label=source)
                    ml.add_css_class("music-meta")
                    ml.set_halign(Gtk.Align.START)
                    info_col.append(tl)
                    info_col.append(al)
                    info_col.append(ml)
                    hdr_row.append(info_col)
                    xbtn = Gtk.Button(label="✕")
                    xbtn.add_css_class("cts-btn")
                    xbtn.add_css_class("cts-close")
                    xbtn.set_valign(Gtk.Align.START)
                    xbtn.connect("clicked", lambda _b: music_card.set_visible(False))
                    hdr_row.append(xbtn)
                    music_card.append(hdr_row)

                    act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                    b_g = Gtk.Button(label="🔍 Google'da Ara")
                    b_g.add_css_class("cts-btn")
                    b_g.add_css_class("cts-primary")
                    b_g.connect("clicked", lambda _b, q=query: (
                        self._close(),
                        subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--search-helper", q], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True),
                    ))
                    b_yt = Gtk.Button(label="▶️ YouTube")
                    b_yt.add_css_class("cts-btn")
                    b_yt.connect("clicked", lambda _b, q=query: _open_url_widget(f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(q)}"))
                    b_cp = Gtk.Button(label="📋 Kopyala")
                    b_cp.add_css_class("cts-btn")
                    b_cp.connect("clicked", lambda _b, q=query: (_wl_copy_text(q), notify("📋 Kopyalandı", q, "low")))
                    act_row.append(b_g)
                    act_row.append(b_yt)
                    act_row.append(b_cp)
                    music_card.append(act_row)
                    music_card.set_visible(True)

                def _on_music_click(_b: Gtk.Button) -> None:
                    if self.listening_music:
                        return
                    self.listening_music = True
                    music_btn.add_css_class("bar-icon-active")
                    _show_music_status("🎵 Dinleniyor (5 sn)... Şarkıyı açık tut")

                    def _worker() -> None:
                        try:
                            res = subprocess.run(
                                [str(MUSIC_PYTHON) if MUSIC_PYTHON.exists() else sys.executable, str(MUSIC_SCRIPT), "--duration", "5.0"],
                                capture_output=True,
                                text=True,
                                timeout=20,
                            )
                            data = json.loads(res.stdout.strip()) if res.stdout.strip() else {"found": False}
                        except Exception:
                            data = {"found": False}
                        if not self._closing:
                            GLib.idle_add(_show_music_result, data)

                    threading.Thread(target=_worker, daemon=True).start()

                def _on_translate_click(_b: Gtk.Button) -> None:
                    if self.translating:
                        return
                    if self.translated_boxes:
                        self.show_translate = not self.show_translate
                        if self.show_translate:
                            translate_btn.add_css_class("bar-icon-active")
                        else:
                            translate_btn.remove_css_class("bar-icon-active")
                        if self.darea:
                            self.darea.queue_draw()
                        return

                    self.translating = True
                    translate_btn.add_css_class("bar-icon-active")
                    _show_music_status("🌐 Ekrandaki yazılar Türkçeye çevriliyor...")

                    def _finish_tr(boxes: List[Tuple[int, int, int, int, str]], err: str) -> bool:
                        self.translating = False
                        if err:
                            translate_btn.remove_css_class("bar-icon-active")
                            _show_music_status(f"❌ Çeviri hatası: {err[:70]}")
                            return False
                        self.translated_boxes = boxes
                        if boxes:
                            self.show_translate = True
                            music_card.set_visible(False)
                        else:
                            translate_btn.remove_css_class("bar-icon-active")
                            _show_music_status("🌐 Çevrilecek yabancı yazı bulunamadı")
                        if self.darea:
                            self.darea.queue_draw()
                        return False

                    def _worker() -> None:
                        try:
                            boxes = _translate_screen(SCREEN_PNG)
                            if not self._closing:
                                GLib.idle_add(_finish_tr, boxes, "")
                        except Exception as exc:
                            if not self._closing:
                                GLib.idle_add(_finish_tr, [], str(exc))

                    threading.Thread(target=_worker, daemon=True).start()

                # Android-style bottom floating Google Search pill
                gbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                gbar.add_css_class("google-bar")
                gbar.set_halign(Gtk.Align.CENTER)
                gbar.set_valign(Gtk.Align.END)
                gbar.set_margin_bottom(24)

                g_lbl = Gtk.Label(label="G")
                g_lbl.add_css_class("g-badge")
                gbar.append(g_lbl)

                search_entry = Gtk.Entry()
                search_entry.add_css_class("google-entry")
                search_entry.set_placeholder_text("Google'da ara...")
                search_entry.set_width_chars(30)

                def _on_search_submit(_e: Gtk.Entry) -> None:
                    q = search_entry.get_text().strip()
                    if not q:
                        return
                    self._close()
                    subprocess.Popen(
                        [sys.executable, str(Path(__file__).resolve()), "--search-helper", q],
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        start_new_session=True,
                    )

                search_entry.connect("activate", _on_search_submit)
                gbar.append(search_entry)
                self.search_entry = search_entry

                music_btn = Gtk.Button(label="🎵")
                music_btn.add_css_class("bar-icon-btn")
                music_btn.set_tooltip_text("Çalan müziği bul (Shazam)")
                music_btn.connect("clicked", _on_music_click)
                gbar.append(music_btn)
                self.music_btn = music_btn

                translate_btn = Gtk.Button(label="🌐")
                translate_btn.add_css_class("bar-icon-btn")
                translate_btn.set_tooltip_text("Ekrandaki yabancı yazıları Türkçeye çevir")
                translate_btn.connect("clicked", _on_translate_click)
                gbar.append(translate_btn)
                self.translate_btn = translate_btn

                overlay.add_overlay(gbar)

                key_ctrl = Gtk.EventControllerKey()
                key_ctrl.connect("key-pressed", self._on_key)
                key_ctrl.connect("key-released", self._on_key_release)
                win.add_controller(key_ctrl)

                win.present()

                def _tick() -> bool:
                    self.phase = (self.phase + 0.09) % (2.0 * math.pi)
                    if self.darea and not self._closing:
                        self.darea.queue_draw()
                    return not self._closing

                self._anim_id = GLib.timeout_add(25, _tick)

                if auto_close_s is not None:
                    GLib.timeout_add(max(100, int(auto_close_s * 1000)), lambda: (self._close(), False)[1])

        return CtsOverlayApp().run([])
    finally:
        try:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
            lock_fh.close()
        except Exception:
            pass


def main() -> int:
    parser = argparse.ArgumentParser(description="Miku Circle to Search")
    parser.add_argument("--auto-close", type=float, default=None)
    parser.add_argument("--ai-popup", default=None)
    parser.add_argument("--lens-helper", default=None)
    parser.add_argument("--search-helper", default=None)
    args = parser.parse_args()

    if args.lens_helper:
        return cmd_lens_helper(args.lens_helper)
    if args.search_helper:
        return cmd_search_helper(args.search_helper)
    if args.ai_popup:
        return cmd_ai_popup(args.ai_popup)
    return _run_overlay(args.auto_close)


if __name__ == "__main__":
    raise SystemExit(main())
