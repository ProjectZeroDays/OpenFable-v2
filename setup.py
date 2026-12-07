#!/usr/bin/env python3
"""
OpenFable Setup Script - Installs and configures OpenFable CLI globally.
"""

from __future__ import annotations

import argparse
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


def run(cmd: list[str], check: bool = True, cwd: Path | None = None, env: dict | None = None):
    print(f"+ {' '.join(cmd)}")
    return subprocess.run(cmd, check=check, text=True, cwd=str(cwd) if cwd else None, env=env)


def have(cmd: str) -> bool:
    return shutil.which(cmd) is not None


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


def add_to_path(system: str) -> list[str]:
    LOCAL_BIN.mkdir(parents=True, exist_ok=True)
    export_line = f'export PATH="{LOCAL_BIN}:$PATH"'
    changed: list[str] = []
    for rc in shell_rc_files():
        if ensure_line(rc, export_line, marker=str(LOCAL_BIN)):
            changed.append(str(rc))
    return changed


def install_alias(launcher: Path) -> list[str]:
    alias_line = f'alias openfable="{launcher}"'
    changed = []
    for rc in shell_rc_files():
        if ensure_line(rc, alias_line, marker='alias openfable='):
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

    return None  # Will use launcher


def install_openfable_binary(built: Path | None) -> Path:
    LOCAL_BIN.mkdir(parents=True, exist_ok=True)
    target = LOCAL_BIN / "openfable"
    if target.exists() or target.is_symlink():
        target.unlink()

    if built is None or not built.is_file():
        # Create a launcher that runs the source entrypoint via bun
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


def request_github_pat(provided: str | None = None) -> str | None:
    if provided:
        return provided
    env_val = os.environ.get("GITHUB_PAT") or os.environ.get("GH_TOKEN")
    if env_val:
        return env_val
    try:
        import getpass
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


def main():
    parser = argparse.ArgumentParser(description="Set up OpenFable CLI")
    parser.add_argument("--skip-build", action="store_true", help="Skip building the native binary")
    parser.add_argument("--skip-tailscale", action="store_true", help="Skip Tailscale installation")
    parser.add_argument("--skip-alias", action="store_true", help="Skip adding alias/PATH")
    parser.add_argument("--configure-tailscale", action="store_true", help="Configure tailscale up after install")
    parser.add_argument("--tailscale-authkey", default=os.environ.get("TAILSCALE_AUTHKEY"), help="Tailscale auth key")
    parser.add_argument("--tailscale-ssh", action="store_true", help="Enable Tailscale SSH")
    parser.add_argument("--github-pat", default=None, help="GitHub PAT (or set GITHUB_PAT/GH_TOKEN env var)")
    parser.add_argument("--skip-github-pat", action="store_true", help="Skip GitHub PAT setup")
    args = parser.parse_args()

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
        add_to_path(system := platform.system().lower())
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

    print("\nSetup complete!")
    print("Open a new shell or run: source ~/.bashrc (or ~/.zshrc)")
    print("Then run: openfable")


if __name__ == "__main__":
    main()
