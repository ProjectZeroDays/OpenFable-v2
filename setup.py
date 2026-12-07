#!/usr/bin/env python3
"""
OpenFable Setup Script - Installs and configures OpenFable CLI globally.
Supports multi-key rotation for providers with automatic rate-limit failover.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import platform
import shutil
import stat
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HOME = Path.home()
LOCAL_BIN = HOME / ".local" / "bin"
OPENFABLE_BIN = LOCAL_BIN / "openfable"
CONFIG_DIR = HOME / ".openfable"
CONFIG_FILE = CONFIG_DIR / "openfable.jsonc"
ENV_FILE = HOME / ".env"


def run(cmd: list[str], check: bool = True, cwd: Path | None = None, env: dict | None = None):
    print(f"+ {' '.join(cmd)}")
    return subprocess.run(cmd, check=check, text=True, cwd=str(cwd) if cwd else None, env=env)


def have(cmd: str) -> bool:
    return shutil.which(cmd) is not None


import shutil  # noqa: E402


def shell_rc_files() -> list[Path]:
    candidates = [HOME / ".bashrc", HOME / ".zshrc", HOME / ".profile"]
    found = []
    seen: set[Path] = set()
    for f in candidates:
        if f.exists() or f.name in (".bashrc", ".zshrc", ".profile"):
            f.parent.mkdir(parents=True, exist_ok=True)
            if not f.exists():
                f.touch()
            if f not in seen:
                found.append(f)
                seen.add(f)
    return found


def ensure_line(path: Path, line: str, marker: str | None = None) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = path.read_text() if path.exists() else ""
    needle = marker or line
    if needle in content:
        return False
    prefix = "" if (not content or content.endswith("\n")) else "\n"
    path.write_text(content + prefix + line + "\n")
    return True


def add_to_path() -> list[str]:
    LOCAL_BIN.mkdir(parents=True, exist_ok=True)
    export_line = f'export PATH="{LOCAL_BIN}:$PATH"'
    changed: list[str] = []
    for rc in shell_rc_files():
        if ensure_line(rc, export_line, marker=str(LOCAL_BIN)):
            changed.append(str(rc))
    return changed


def install_alias(launcher: Path) -> list[str]:
    alias_line = f'alias openfable="{launcher}"'
    changed: list[str] = []
    for rc in shell_rc_files():
        if ensure_line(rc, alias_line, marker="alias openfable="):
            changed.append(str(rc))
    return changed


def install_bun_if_missing() -> None:
    if have("bun"):
        print("bun already installed")
        return
    print("bun not found; installing bun...")
    if platform.system().lower() == "windows":
        run(["powershell", "-ExecutionPolicy", "Bypass", "-Command", "irm https://bun.sh/install.ps1 | iex"], check=False)
    else:
        run(["bash", "-lc", "curl -fsSL https://bun.sh/install | bash"], check=False)
    bun_bin = HOME / ".bun" / "bin"
    if bun_bin.exists():
        os.environ["PATH"] = str(bun_bin) + os.pathsep + os.environ.get("PATH", "")


def build_openfable(skip_build: bool = False) -> Path | None:
    install_bun_if_missing()
    if not have("bun"):
        print("bun not found; will use source launcher")
        return None

    try:
        run(["bun", "install"], cwd=ROOT)
    except subprocess.CalledProcessError as e:
        print(f"[WARN] bun install exited {e.returncode}; continuing anyway")

    if not skip_build:
        print("Building OpenFable native binary...")
        try:
            run(["bun", "run", "script/build.ts", "--single"], cwd=ROOT / "packages" / "opencode")
        except subprocess.CalledProcessError as e:
            print(f"[Warn] Build failed: {e}; looking for prebuilt binary")

    dist = ROOT / "packages" / "opencode" / "dist"
    if dist.exists():
        candidates = sorted(dist.glob("openfable-*/bin/openfable*"))
        if candidates:
            sysname = {"Darwin": "darwin", "Linux": "linux", "Windows": "windows"}.get(platform.system(), platform.system().lower())
            machine = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine().lower(), platform.machine().lower())
            preferred = [c for c in candidates if sysname in c.parts[-3] and machine in c.parts[-3]]
            if preferred:
                return preferred[0]
            return candidates[0]

    src_bin = ROOT / "packages" / "opencode" / "bin" / "mimo"
    if src_bin.exists():
        return src_bin

    print("No built binary found; will use JS launcher fallback")
    return None


def install_openfable_binary(built: Path | None) -> Path:
    LOCAL_BIN.mkdir(parents=True, exist_ok=True)
    target = LOCAL_BIN / "openfable"
    if target.exists() or target.is_symlink():
        target.unlink()

    if built is None or not built.is_file():
        launcher = f"""#!/usr/bin/env bash
set -euo pipefail
ROOT="{ROOT}"
export PATH="$HOME/.bun/bin:$PATH"
exec bun run --conditions=browser "$ROOT/packages/opencode/src/index.ts" "$@"
"""
        target.write_text(launcher)
        mode = target.stat().st_mode
        target.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        print(f"Installed openfable binary (launcher): {target}")
    elif built.suffix == ".exe":
        try:
            target.symlink_to(built)
        except OSError:
            shutil.copy2(built, target)
            mode = target.stat().st_mode
            target.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        print(f"Installed openfable binary: {target} -> {built}")
    else:
        try:
            target.symlink_to(built)
        except OSError:
            shutil.copy2(built, target)
            mode = target.stat().st_mode
            target.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        print(f"Installed openfable binary: {target} -> {built}")
    return target


def install_tailscale(configure: bool = False, authkey: str | None = None, ssh: bool = False) -> None:
    system = platform.system().lower()
    if have("tailscale"):
        print("tailscale already installed")
        return
    print("Installing Tailscale...")
    if system == "linux":
        run(["bash", "-lc", "curl -fsSL https://tailscale.com/install.sh | sh"], check=True)
    elif system == "darwin":
        if have("brew"):
            run(["brew", "install", "tailscale"], check=False)
            if not have("tailscale"):
                run(["brew", "install", "--cask", "tailscale"], check=False)
        else:
            print("Homebrew not found. Install Tailscale manually: https://tailscale.com/download/mac")
    elif system == "windows":
        if have("winget"):
            run(["winget", "install", "-e", "--id", "Tailscale.Tailscale"], check=False)
        elif have("choco"):
            run(["choco", "install", "tailscale", "-y"], check=False)
        else:
            print("Install Tailscale manually: https://tailscale.com/download/windows")

    if not configure:
        print("Skipping Tailscale configuration.")
        return

    if not have("tailscale"):
        print("tailscale command not found; cannot configure.")
        return

    cmd = ["tailscale", "up"]
    if authkey:
        cmd += ["--authkey", authkey]
    if ssh:
        cmd += ["--ssh"]
    if system == "linux" and hasattr(os, "geteuid") and os.geteuid() != 0 and have("sudo"):
        cmd = ["sudo"] + cmd
    run(cmd, check=False)


# ── Provider key rotation system ──

PROVIDER_FALLBACK_CHAIN = [
    ("nvidia", 7),   # NVIDIA: 7 keys
    ("opencode", 6),  # Opencode: 6 keys
    ("openrouter", 6),  # OpenRouter: 6 keys (free tier)
    ("nemotron", 6),  # Nemotron: 6 keys (free tier)
]


PROVIDER_CONFIGS = {
    "nvidia": {
        "name": "NVIDIA",
        "api": "https://integrate.api.nvidia.com/v1",
        "env_prefix": "NVIDIA_API_KEY",
        "models": {
            "nemotron-3-5-super-vl": {
                "id": "nvidia/nemotron-3.5-super-vl",
                "name": "Nemotron 3.5 Super VL (NVIDIA)"
            },
            "nemotron-3-5-super-vl-free": {
                "id": "nvidia/nemotron-3.5-super-vl:free",
                "name": "Nemotron 3.5 Super VL (free)"
            }
        }
    },
    "opencode": {
        "name": "OpenCode Inference",
        "api": "https://opencode.ai/inference/openai/v1",
        "env_prefix": "OPENCODE_API_KEY",
        "models": {
            "kimi-k2.5-free": {
                "id": "kimi-k2.5-free",
                "name": "OpenCode Kimi K2.5 (free)"
            }
        }
    },
    "openrouter": {
        "name": "OpenRouter",
        "api": "https://openrouter.ai/api/v1",
        "env_prefix": "OPENROUTER_API_KEY",
        "models": {
            "kimi-k2-free": {
                "id": "moonshotai/kimi-k2:free",
                "name": "Moonshot Kimi K2 (free)"
            }
        }
    },
    "nemotron": {
        "name": "Nemotron (NVIDIA Free)",
        "api": "https://integrate.api.nvidia.com/v1",
        "env_prefix": "NEMOTRON_API_KEY",
        "models": {
            "nemotron-3-5-super-vl-free": {
                "id": "nvidia/nemotron-3.5-super-vl:free",
                "name": "Nemotron 3.5 Super VL (free)"
            }
        }
    },
}


def collect_keys(provider: str, count: int, prefill: list[str] | None = None) -> list[str]:
    """Interactively collect API keys for a provider."""
    keys: list[str] = []
    prefill = prefill or []
    print(f"\n{'=' * 60}")
    print(f"  {provider.upper()} API Keys ({count} keys for rotation)")
    print(f"{'=' * 60}")
    print(f"Enter up to {count} API keys for {provider}. Press Enter on empty to skip remaining.")
    for i in range(count):
        default = prefill[i] if i < len(prefill) else ""
        prompt = f"  Key {i + 1}/{count}"
        if default:
            prompt += f" (press Enter to keep existing)"
        try:
            val = getpass.getpass(f"{prompt}: ").strip()
        except (EOFError, ImportError):
            val = ""
        if not val:
            if default:
                keys.append(default)
            else:
                print(f"  Skipping remaining {provider} keys.")
                break
        else:
            keys.append(val)
    return keys


def request_provider_keys(provider_keys_env: dict[str, str | None]) -> dict[str, list[str]]:
    """Collect keys for all providers in the fallback chain."""
    all_keys: dict[str, list[str]] = {}
    for provider, count in PROVIDER_FALLBACK_CHAIN:
        env_var = f"{provider.upper()}_API_KEYS"
        prefill_env = provider_keys_env.get(provider)
        prefill = prefill_env.split(",") if prefill_env else []
        keys = collect_keys(provider, count, prefill)
        if keys:
            all_keys[provider] = keys
    return all_keys


def write_provider_config(keys: dict[str, list[str]]) -> None:
    """Write provider key rotation config to .openfable/openfable.jsonc and .env."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)

    # Build provider entries with key arrays
    providers: dict[str, dict] = {}
    env_lines: list[str] = []

    for provider, count in PROVIDER_FALLBACK_CHAIN:
        provider_keys = keys.get(provider, [])
        if not provider_keys:
            continue

        cfg = PROVIDER_CONFIGS[provider]
        env_vars = []
        for i, key in enumerate(provider_keys):
            env_name = f"{cfg['env_prefix']}_{i + 1}"
            env_vars.append(env_name)
            env_lines.append(f'export {env_name}="{key}"')

        # Use the first key as the default for the env var reference
        providers[provider] = {
            "name": cfg["name"],
            "api": cfg["api"],
            "env": env_vars,
            "key_rotation": True,
            "key_count": len(provider_keys),
            "current_key_index": 0,
            "options": {
                "apiKey": f"${{{env_vars[0]}}}",
                "baseURL": cfg["api"]
            },
            "models": cfg["models"]
        }

    # Load existing config if present
    existing: dict = {}
    if CONFIG_FILE.exists():
        try:
            existing = json.loads(CONFIG_FILE.read_text())
        except json.JSONDecodeError:
            existing = {}

    # Merge provider configs
    existing.setdefault("provider", {})
    existing["provider"].update(providers)

    # Write JSONC (strip comments for valid JSON write)
    CONFIG_FILE.write_text(json.dumps(existing, indent=2) + "\n")

    # Write .env exports
    if env_lines:
        ENV_FILE.parent.mkdir(parents=True, exist_ok=True)
        env_content = ENV_FILE.read_text() if ENV_FILE.exists() else ""
        for line in env_lines:
            var_name = line.split("=")[0].replace("export ", "")
            if var_name not in env_content:
                env_content += (("\n" if env_content and not env_content.endswith("\n") else "") + line + "\n")
        ENV_FILE.write_text(env_content)

        # Also export to shell rc files
        for rc in shell_rc_files():
            for line in env_lines:
                var_name = line.split("=")[0].replace("export ", "")
                if var_name not in rc.read_text():
                    ensure_line(rc, line, marker=f'export {var_name}=')

    print(f"\nProvider config written to {CONFIG_FILE}")
    print(f"Environment exports written to {ENV_FILE} and shell rc files")


def show_rotation_status() -> None:
    """Display current key rotation status."""
    if not CONFIG_FILE.exists():
        print("No provider config found. Run setup with --setup-provider-keys first.")
        return
    try:
        config = json.loads(CONFIG_FILE.read_text())
    except json.JSONDecodeError:
        print("Invalid config file.")
        return

    providers = config.get("provider", {})
    print("\n=== Provider Key Rotation Status ===")
    for provider, count in PROVIDER_FALLBACK_CHAIN:
        p = providers.get(provider)
        if not p:
            print(f"  {provider}: not configured")
            continue
        key_count = p.get("key_count", 0)
        current = p.get("current_key_index", 0)
        print(f"  {provider}: {key_count} keys, current index {current}")


def request_github_pat(provided: str | None = None) -> str | None:
    if provided:
        return provided
    env_val = os.environ.get("GITHUB_PAT") or os.environ.get("GH_TOKEN")
    if env_val:
        return env_val
    try:
        pat = getpass.getpass("GitHub PAT (https://github.com/settings/tokens, hidden input): ").strip()
    except (EOFError, ImportError):
        pat = ""
    return pat or None


def export_github_pat(pat: str, system: str) -> list[str]:
    os.environ["GITHUB_PAT"] = pat
    export_line = f'export GITHUB_PAT="{pat}"'
    changed = []
    for rc in shell_rc_files():
        if ensure_line(rc, export_line, marker="export GITHUB_PAT="):
            changed.append(str(rc))
    if changed:
        masked = pat[:4] + "…" + pat[-4:] if len(pat) > 8 else "****"
        print(f"Exported GITHUB_PAT ({masked}) to: {', '.join(changed)}")
    else:
        print("GITHUB_PAT already in shell rc files")
    return changed


def install_wapiti() -> None:
    """Install wapiti web vulnerability scanner"""
    if have("w3af-console") or have("w3af-console"):
        print("wapiti already installed")
        return
    print("Installing Wapiti (web vulnerability scanner)...")
    try:
        run(["pip", "install", "w3af"], check=False)
    except Exception:
        print("[WARN] Could not install wapiti via pip")
    print("Wapiti installation attempted")


def install_nikto() -> None:
    """Install nikto web server scanner"""
    if have("nikto"):
        print("nikto already installed")
        return
    print("Installing nikto web server scanner...")
    try:
        run(["apt-get", "install", "-y", "nikto"], check=False)
    except Exception:
        try:
            run(["brew", "install", "nikto"], check=False)
        except Exception:
            print("[WARN] Could not install nikto via brew")
    print("nikto installation attempted")


def install_sqlmap() -> None:
    """Install sqlmap SQL injection tool"""
    if have("sqlmap"):
        print("sqlmap already installed")
        return
    print("Installing sqlmap SQL injection tool...")
    try:
        run(["git", "clone", "https://github.com/sqlmapproject/sqlmap.git", f"{LOCAL_BIN}/sqlmap"], check=False)
    except Exception:
        print("[WARN] Could not clone sqlmap repo")


def install_anomali() -> None:
    """Install anomali threat intelligence tool"""
    if have("anomali"):
        print("anomali already installed")
        return
    print("Installing anomali threat intelligence...")
    try:
        run(["git", "clone", "https://github.com/Anomali-Labs/Anomali", f"{LOCAL_BIN}/anomali"], check=False)
    except Exception:
        print("[WARN] Could not clone anomali repo")


def install_rudlo() -> None:
    """Install Ruflo agent harness"""
    if have("ruflo"):
        print("ruflo already installed")
        return
    print("Installing Ruflo agent harness...")
    try:
        run(["git", "clone", "https://github.com/ProjectZeroDays/ruflo", f"{LOCAL_BIN}/ruflo"], check=False)
    except Exception:
        print("[WARN] Could not clone ruflo repo")


def install_wayfinder() -> None:
    """Install wayfinder agent"""
    if have("wayfinder"):
        print("wayfinder already installed")
        return
    print("Installing wayfinder agent...")
    try:
        run(["git", "clone", "https://github.com/ProjectZeroDays/wayfinder", f"{LOCAL_BIN}/wayfinder"], check=False)
    except Exception:
        print("[WARN] Could not clone wayfinder repo")


def install_sandbox() -> None:
    """Install sandbox environment for testing files"""
    if have("firejail"):
        print("firejail sandbox already installed")
        return
    print("Installing firejail sandbox...")
    try:
        run(["apt-get", "install", "-y", "firejail"], check=False)
    except Exception:
        try:
            run(["brew", "install", "firejail"], check=False)
        except Exception:
            print("[WARN] Could not install firejail sandbox")


def install_all_tools() -> None:
    """Install all additional tools"""
    print("\n=== Installing Additional Tools ===")
    install_wapiti()
    install_nikto()
    install_sqlmap()
    install_anomali()
    install_rudlo()
    install_wayfinder()
    install_sandbox()


def main():
    parser = argparse.ArgumentParser(description="Set up OpenFable CLI with multi-key provider rotation")
    parser.add_argument("--skip-build", action="store_true", help="Skip building the native binary")
    parser.add_argument("--skip-tailscale", action="store_true", help="Skip Tailscale installation")
    parser.add_argument("--skip-alias", action="store_true", help="Skip adding alias/PATH")
    parser.add_argument("--configure-tailscale", action="store_true", help="Configure tailscale up after install")
    parser.add_argument("--tailscale-authkey", default=os.environ.get("TAILSCALE_AUTHKEY"), help="Tailscale auth key")
    parser.add_argument("--tailscale-ssh", action="store_true", help="Enable Tailscale SSH")
    parser.add_argument("--github-pat", default=None, help="GitHub PAT (or set GITHUB_PAT/GH_TOKEN env var)")
    parser.add_argument("--skip-github-pat", action="store_true", help="Skip GitHub PAT setup")
    parser.add_argument("--install-all-tools", action="store_true", help="Install all additional tools (wapiti, nikto, sqlmap, etc.)")
    parser.add_argument("--setup-provider-keys", action="store_true", help="Interactively set up provider API keys with rotation")
    parser.add_argument("--rotation-status", action="store_true", help="Show current key rotation status")
    args = parser.parse_args()

    if args.rotation_status:
        show_rotation_status()
        return

    print("==> OpenFable setup")
    print(f"Repo: {ROOT}\n")

    # Install bun if missing
    install_bun_if_missing()

    # Build openfable binary (skip if fails, fall back to source launcher)
    built = build_openfable(skip_build=args.skip_build)

    # Install binary to ~/.local/bin/openfable
    target = install_openfable_binary(built)

    # Add PATH and alias
    if not args.skip_alias:
        add_to_path()
        install_alias(target)

    # GitHub PAT
    system = platform.system().lower()
    if not args.skip_github_pat:
        pat = request_github_pat(args.github_pat)
        if pat:
            export_github_pat(pat, system)

    # Tailscale
    if not args.skip_tailscale:
        install_tailscale(configure=args.configure_tailscale, authkey=args.tailscale_authkey, ssh=args.tailscale_ssh)

    # Install all additional tools
    if args.install_all_tools:
        install_all_tools()

    # Provider key setup with rotation
    if args.setup_provider_keys:
        provider_keys_env = {}
        for provider, _ in PROVIDER_FALLBACK_CHAIN:
            env_var = f"{provider.upper()}_API_KEYS"
            provider_keys_env[provider] = os.environ.get(env_var)
        all_keys = request_provider_keys(provider_keys_env)
        if all_keys:
            write_provider_config(all_keys)
            print("\nProvider keys configured with automatic rotation!")
            print("When a key hits rate limit (429), OpenFable will rotate to the next key.")
            print("When all keys for a provider are exhausted, it falls back to the next provider.")
        else:
            print("No provider keys configured.")

    print("\nSetup complete!")
    print("Open a new shell or run: source ~/.bashrc (or ~/.zshrc)")
    print("Then run: openfable")


if __name__ == "__main__":
    main()
