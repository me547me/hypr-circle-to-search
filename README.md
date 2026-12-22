# Hyprland Circle to Search

Android-style **Circle to Search** built for **Hyprland** (Wayland) using GTK4, `gtk4-layer-shell`, Cairo, PangoCairo, Tesseract, and ShazamIO.

> Shake your mouse rapidly → an animated Gemini sparkle cursor appears → circle anything on screen → **Google Lens results open instantly** in a floating chromeless right-side widget.

---

## Features

- **Mouse-Shake Trigger (Game & Fullscreen Aware)**
  - Shake your cursor back and forth to launch instantly (`cts_shake_daemon.py` talks directly to Hyprland's UNIX socket — zero root/uinput needed).
  - Automatically ignored in fullscreen windows, games (`Minecraft`, `Steam`, `Gamescope`, `Lutris`, `Heroic`, `Wine`, `Roblox`, etc.), `mpv`, and `hyprlock`.
  - Manual hotkey everywhere: **`SUPER + SHIFT + C`**. Toggle shake on/off: **`CTRL + ALT + C`**.
- **Animated Gemini 4-Point Sparkle Cursor**
  - Glowing breathing halo, gradient 4-point sparkle, and orbiting mini-sparkles that spin while circling.
- **Instant Zero-Prompt Google Lens Side Widget**
  - Release the mouse after circling → crops & compresses to compact JPEG (`≤1000 px`) and submits via a local `file://` (`Origin: null`, `no-referrer`) form directly from your browser's own session to `lens.google.com/v3/upload`.
  - No API key required, no third-party image host, no cookie mismatch, no flaky `Ctrl+V` timing.
  - Previous Lens widgets close automatically so windows never pile up.
- **Android-Style Bottom Google Search Bar**
  - Type any query right inside the overlay and hit `Enter` to open results in the same right-side floating widget.
- **Full-Screen Live Translation (`🌐`)**
  - Runs Tesseract TSV across the frozen screen, skips text already in your target language, and overlays frosted-glass translated text directly over foreign lines using `PangoCairo`.
  - Default target language: Turkish (`"translate_target": "tr"` — change to any ISO code in `config.json`).
- **Song Recognition (`🎵`)**
  - Records 5 seconds from your active PipeWire audio sink monitor (automatic microphone fallback if desktop audio is silent), identifies the track with `shazamio` (with MPRIS fallback), and offers one-click Google Search / YouTube / Copy.
- **Power Menu (`Shift + Circle`)**
  - Hold **`Shift`** while circling to open the action bar: **Google Lens**, **OCR Copy Text**, **Ask AI (Gemini Vision / local OCR)**, or **Copy & Save PNG** (`~/Pictures/CircleToSearch/`).

---

## Requirements

- **Hyprland** (Wayland)
- **GTK4 + `gtk4-layer-shell` + PyGObject + PyCairo + PangoCairo**
- **`grim`**, **`wl-clipboard`**, **`tesseract`** (+ language data), **`ffmpeg`**, **`pactl`** (`libpulse`)
- A Chromium-based browser for the chromeless side widget (`brave`, `chromium`, or `google-chrome` — falls back to `xdg-open` if none found)
- Optional: **`shazamio`** for song recognition (installer sets up an isolated venv automatically)

### Arch / CachyOS
```bash
sudo pacman -S --needed grim wl-clipboard tesseract tesseract-data-eng ffmpeg libpulse gtk4-layer-shell python-gobject python-cairo libnotify
```

### Fedora / Debian / Ubuntu (equivalent package names)
- **Fedora:** `grim wl-clipboard tesseract tesseract-langpack-eng ffmpeg pulseaudio-utils gtk4-layer-shell python3-gobject python3-cairo libnotify`
- **Debian/Ubuntu:** `grim wl-clipboard tesseract-ocr tesseract-ocr-eng ffmpeg pulseaudio-utils libgtk4-layer-shell0 python3-gi python3-cairo libnotify-bin`

---

## Quick Install

```bash
git clone https://github.com/me547me/hypr-circle-to-search.git
cd hypr-circle-to-search
chmod +x install.sh
./install.sh
```

Then add the printed snippet to your `hyprland.conf` or `hyprland.lua` and run `hyprctl reload`.

---

## Configuration (`~/.config/mikucts/config.json`)

| Key | Default | Description |
|---|---|---|
| `shake_enabled` | `true` | Enable/disable mouse-shake trigger |
| `min_swing_px` | `60` | Minimum movement per swing to count as shake |
| `reversals_required` | `4` | Direction reversals required inside `window_sec` |
| `window_sec` | `0.65` | Time window for detecting a shake |
| `ignore_fullscreen` | `true` | Disable mouse-shake in fullscreen apps/videos |
| `translate_target` | `"tr"` | Target language code for `🌐` screen translate |
| `ocr_langs` | `"eng+tur"` | Tesseract language string |
| `gemini_api_key` | `""` | Optional Gemini API key for `✨ Ask AI` Vision (or set `GEMINI_API_KEY` env var) |
| `ignore_classes` | `[...]` | Window class/title substrings where shake is disabled |

---

## Türkçe Kısa Özet

- Fareyi hızlıca sağa-sola salla (oyunlarda ve tam ekranda otomatik kapalı) veya **`SUPER + SHIFT + C`** bas.
- İstediğin yeri **daire içine alıp bırak** → sormadan direkt sağ kenarda Google Lens widget'ında açar.
- Çizerken **`Shift`** basılı tut → **Google Lens / Metin Kopyala / AI'ya Sor / Görseli Kopyala** menüsü çıkar.
- Alttaki çubuktan: **Google'da ara**, **`🌐` tüm ekranı Türkçeye çevir**, **`🎵` çalan müziği bul (Shazam)**.

---

## License

MIT — see [LICENSE](LICENSE).
