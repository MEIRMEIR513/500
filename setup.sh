#!/usr/bin/env bash
set -Eeuo pipefail

MAMBA_ROOT_PREFIX="$HOME/mamba"
ENV_PREFIX="$MAMBA_ROOT_PREFIX/envs/cloud-desktop"
BIN_DIR="$HOME/bin"
mkdir -p "$BIN_DIR" "$HOME/browser"

if [[ "$(uname -m)" != "x86_64" ]]; then
  echo "This setup currently supports x86_64 Cloud Shell only. Detected: $(uname -m)" >&2
  exit 1
fi

if [[ ! -x "$BIN_DIR/micromamba" ]]; then
  echo "== Installing micromamba in your home directory =="
  curl -Ls https://micro.mamba.pm/api/micromamba/linux-64/latest | tar -xvj -C "$HOME" bin/micromamba
fi
export MAMBA_ROOT_PREFIX

PACKAGES=(
  python=3.12 pip pillow aiohttp
  xorg-xvfb-server
  nss nspr atk-1.0 at-spi2-atk at-spi2-core libcups libgbm cairo pango
  xorg-libxcomposite xorg-libxdamage xorg-libxfixes xorg-libxrandr
  libxkbcommon libdrm alsa-lib fontconfig fonts-conda-ecosystem
)

if [[ -x "$ENV_PREFIX/bin/python" ]]; then
  echo "== Updating Cloud Desktop user-space environment =="
  "$BIN_DIR/micromamba" install -y -p "$ENV_PREFIX" -c conda-forge "${PACKAGES[@]}"
else
  echo "== Creating Cloud Desktop user-space environment =="
  "$BIN_DIR/micromamba" create -y -p "$ENV_PREFIX" -c conda-forge "${PACKAGES[@]}"
fi

"$ENV_PREFIX/bin/python" -m pip install --disable-pip-version-check --no-input python-xlib

CHROME_GLOB="$HOME/browser/chrome"/*/chrome-linux64/chrome
if ! compgen -G "$CHROME_GLOB" >/dev/null; then
  command -v npx >/dev/null 2>&1 || { echo "Node.js/npx is required to install Chrome in Cloud Shell." >&2; exit 1; }
  echo "== Installing Google Chrome Stable under $HOME/browser =="
  npx --yes @puppeteer/browsers install chrome@stable --path "$HOME/browser"
fi

CHROME_BIN="$(find "$HOME/browser/chrome" -type f -path '*/chrome-linux64/chrome' -perm -u+x 2>/dev/null | sort -V | tail -n 1)"
[[ -n "$CHROME_BIN" ]] || { echo "Chrome was not found after installation." >&2; exit 1; }

missing="$(LD_LIBRARY_PATH="$ENV_PREFIX/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" ldd "$CHROME_BIN" 2>/dev/null | grep 'not found' || true)"
if [[ -n "$missing" ]]; then
  echo "Chrome is missing shared libraries even after setup:" >&2
  echo "$missing" >&2
  exit 1
fi

[[ -x "$ENV_PREFIX/bin/Xvfb" ]] || { echo "Xvfb was not installed in the Cloud Desktop environment." >&2; exit 1; }

mkdir -p "$HOME/.cloud-desktop/profile" "$HOME/.cloud-desktop/logs"
chmod 700 "$HOME/.cloud-desktop" "$HOME/.cloud-desktop/profile"

echo
echo "Setup completed. No sudo, Docker, VM, or external tunnel was used."
echo "Next: ./start.sh"
