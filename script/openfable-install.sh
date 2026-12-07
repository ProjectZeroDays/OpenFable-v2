#!/usr/bin/env bash
#
# openfable-install.sh — one-line installer for OpenFable (.deb)
#
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/ProjectZeroDays/OpenFable-v2/main/script/openfable-install.sh | bash
#
# Installs the OpenFable CLI from GitHub Releases (.deb) on Linux.
# Detects architecture (amd64/arm64), downloads the .deb, and installs via dpkg/apt.
#

set -euo pipefail

REPO="ProjectZeroDays/OpenFable-v2"
TAG="${TAG:-latest}"            # override with a specific tag, e.g. openfable-20261207
ARCH="${ARCH:-}"
FORCE="${FORCE:-0}"

log()  { printf '\033[1;32m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33mwarn:\033[0m %s\n' "$*" >&2; }
err()  { printf '\033[1;31merror:\033[0m %s\n' "$*" >&2; exit 1; }

# ---------------------------------------------------------------------------
# Detect architecture
# ---------------------------------------------------------------------------
detect_arch() {
  if [ -n "$ARCH" ]; then
    echo "$ARCH"
    return
  fi
  local uname_m
  uname_m="$(uname -m)"
  case "$uname_m" in
    x86_64|amd64) echo "amd64" ;;
    aarch64|arm64) echo "arm64" ;;
    armv7l|armv8)  echo "arm64" ;;
    *) err "Unsupported architecture: $uname_m" ;;
  esac
}

# ---------------------------------------------------------------------------
# Resolve release tag -> download URL
# ---------------------------------------------------------------------------
resolve_asset_url() {
  local tag="$1" arch="$2"
  local api_url

  if [ "$tag" = "latest" ]; then
    api_url="https://api.github.com/repos/${REPO}/releases/latest"
  else
    api_url="https://api.github.com/repos/${REPO}/releases/tags/${tag}"
  fi

  log "Fetching release info from ${api_url} ..."
  local body
  body="$(curl -fsSL "${api_url}")" || err "Failed to contact GitHub API"

  local asset_name
  asset_name="openfable-${arch}.deb"

  # Extract the browser_download_url for the matching asset
  local url
  url="$(printf '%s' "$body" | python3 -c "
import sys, json
data = json.load(sys.stdin)
for a in data.get('assets', []):
    if a['name'] == '${asset_name}':
        print(a['browser_download_url'])
        sys.exit(0)
sys.exit(1)
")" || err "No .deb asset named '${asset_name}' found in release '${tag}'"

  echo "$url"
}

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
main() {
  local arch url deb_path tmpdir
  arch="$(detect_arch)"
  log "Detected architecture: ${arch}"

  url="$(resolve_asset_url "$TAG" "$arch")"
  log "Downloading ${url} ..."

  tmpdir="$(mktemp -d)"
  trap 'rm -rf "${tmpdir}"' EXIT
  deb_path="${tmpdir}/openfable_${arch}.deb"

  curl -fsSL -o "${deb_path}" "${url}" || err "Failed to download .deb"
  log "Downloaded: ${deb_path}"

  # Install
  if command -v dpkg >/dev/null 2>&1; then
    log "Installing with dpkg (may need sudo for dependencies)..."
    if [ "$EUID" -eq 0 ]; then
      dpkg -i "${deb_path}"
    else
      sudo dpkg -i "${deb_path}" || sudo apt-get install -f -y
    fi
  elif command -v apt >/dev/null 2>&1; then
    log "Installing with apt..."
    if [ "$EUID" -eq 0 ]; then
      apt install -y "${deb_path}"
    else
      sudo apt install -y "${deb_path}"
    fi
  else
    err "Neither dpkg nor apt found; cannot install .deb on this system."
  fi

  # Verify
  if command -v openfable >/dev/null 2>&1; then
    log "OpenFable installed successfully: $(openfable --version 2>/dev/null || openfable --help 2>/dev/null | head -1)"
  else
    warn "openfable not on PATH yet. Open a new shell or run: source ~/.bashrc"
  fi

  log "Done. Run: openfable"
}

main "$@"
