#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCRIPTS_DEST="${HOME}/.config/hypr/scripts"
CFG_DIR="${HOME}/.config/mikucts"
DATA_DIR="${HOME}/.local/share/mikucts"
TESS_DIR="${DATA_DIR}/tessdata"
VENV_DIR="${DATA_DIR}/venv"

echo "=== Hyprland Circle to Search Installer ==="

missing=()
for bin in grim wl-copy tesseract ffmpeg pactl python3; do
    if ! command -v "${bin}" >/dev/null 2>&1; then
        missing+=("${bin}")
    fi
done

if [ "${#missing[@]}" -gt 0 ]; then
    echo "[!] Missing tools: ${missing[*]}"
    echo "    Arch/CachyOS: sudo pacman -S grim wl-clipboard tesseract tesseract-data-eng ffmpeg libpulse gtk4-layer-shell python-gobject python-cairo"
    echo "    (Optional) For song ID: uv or python-venv + shazamio"
fi

if ! python3 -c "from ctypes import CDLL; CDLL('libgtk4-layer-shell.so')" >/dev/null 2>&1 && \
   ! python3 -c "from ctypes import CDLL; CDLL('libgtk4-layer-shell.so.0')" >/dev/null 2>&1; then
    echo "[!] libgtk4-layer-shell.so not found — install gtk4-layer-shell before running."
fi

mkdir -p "${SCRIPTS_DEST}" "${CFG_DIR}" "${TESS_DIR}" "${HOME}/Pictures/CircleToSearch"

install -m 755 "${REPO_DIR}/circle_to_search.py" "${SCRIPTS_DEST}/circle_to_search.py"
install -m 755 "${REPO_DIR}/cts_shake_daemon.py" "${SCRIPTS_DEST}/cts_shake_daemon.py"
install -m 755 "${REPO_DIR}/cts_music_id.py" "${SCRIPTS_DEST}/cts_music_id.py"
echo "[+] Installed scripts to ${SCRIPTS_DEST}"

if [ ! -f "${CFG_DIR}/config.json" ]; then
    cp "${REPO_DIR}/config.example.json" "${CFG_DIR}/config.json"
    chmod 600 "${CFG_DIR}/config.json"
    echo "[+] Created default config at ${CFG_DIR}/config.json"
else
    echo "[=] Keeping existing ${CFG_DIR}/config.json"
fi

# Link system Tesseract configs and eng data so custom tessdata-dir finds configs/tsv
if [ -d /usr/share/tessdata/configs ]; then
    ln -sfn /usr/share/tessdata/configs "${TESS_DIR}/configs"
fi
if [ -d /usr/share/tessdata/tessconfigs ]; then
    ln -sfn /usr/share/tessdata/tessconfigs "${TESS_DIR}/tessconfigs"
fi
if [ -f /usr/share/tessdata/eng.traineddata ]; then
    ln -sfn /usr/share/tessdata/eng.traineddata "${TESS_DIR}/eng.traineddata"
fi

if [ ! -f "${TESS_DIR}/tur.traineddata" ]; then
    read -r -p "Download Turkish OCR data (tur.traineddata, ~4.3 MB)? [Y/n] " ans_tr || ans_tr="n"
    if [[ "${ans_tr:-Y}" =~ ^[Yy]$ ]]; then
        curl -fL --retry 3 -o "${TESS_DIR}/tur.traineddata" \
            "https://github.com/tesseract-ocr/tessdata_fast/raw/main/tur.traineddata"
        echo "[+] Installed Turkish OCR traineddata"
    fi
fi

if [ ! -x "${VENV_DIR}/bin/python" ]; then
    read -r -p "Install shazamio in ${VENV_DIR} for song recognition? [Y/n] " ans_shz || ans_shz="n"
    if [[ "${ans_shz:-Y}" =~ ^[Yy]$ ]]; then
        if command -v uv >/dev/null 2>&1; then
            uv venv --python 3.12 "${VENV_DIR}" || uv venv "${VENV_DIR}"
            uv pip install --python "${VENV_DIR}/bin/python" shazamio
        else
            python3 -m venv "${VENV_DIR}"
            "${VENV_DIR}/bin/pip" install --upgrade shazamio
        fi
        echo "[+] Installed shazamio in ${VENV_DIR}"
    fi
fi

cat <<'EOF'

=== Add to your Hyprland config ===

--- Classic hyprland.conf ---
exec-once = python3 ~/.config/hypr/scripts/cts_shake_daemon.py
bind = SUPER SHIFT, C, exec, python3 ~/.config/hypr/scripts/circle_to_search.py
bind = CTRL ALT, C, exec, python3 ~/.config/hypr/scripts/cts_shake_daemon.py --toggle

windowrulev2 = float, class:^(brave|chromium|google-chrome)-(www\.google\.com|lens\.google\.com|.*mikucts_lens).*$
windowrulev2 = size 470 980, class:^(brave|chromium|google-chrome)-(www\.google\.com|lens\.google\.com|.*mikucts_lens).*$
windowrulev2 = move 100%-484 58, class:^(brave|chromium|google-chrome)-(www\.google\.com|lens\.google\.com|.*mikucts_lens).*$

windowrulev2 = float, class:^com\.miku\.cts\.ai$
windowrulev2 = size 470 760, class:^com\.miku\.cts\.ai$
windowrulev2 = move 100%-484 58, class:^com\.miku\.cts\.ai$

--- Hyprland 0.57+ Lua (hyprland.lua) ---
hl.on("hyprland.start", function()
    hl.exec_cmd("python3 " .. scriptsDir .. "/cts_shake_daemon.py")
end)

hl.bind(mainMod .. " + SHIFT + C", hl.dsp.exec_cmd("python3 " .. scriptsDir .. "/circle_to_search.py"))
hl.bind("CTRL + ALT + C",          hl.dsp.exec_cmd("python3 " .. scriptsDir .. "/cts_shake_daemon.py --toggle"))

hl.window_rule({
    name  = "cts-lens-widget",
    match = { class = "^(brave|chromium|google-chrome)-(www\\.google\\.com|lens\\.google\\.com|.*mikucts_lens).*$" },
    float = true,
    size  = "470 980",
    move  = "monitor_w-484 58",
})

hl.window_rule({
    name  = "cts-ai-widget",
    match = { class = "^com\\.miku\\.cts\\.ai$" },
    float = true,
    size  = "470 760",
    move  = "monitor_w-484 58",
})

Done! Shake your mouse (or press SUPER+SHIFT+C) to trigger Circle to Search.
EOF
