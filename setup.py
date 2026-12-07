#!/usr/bin/env python3
"""
OpenFable setup script.

- Installs project dependencies and builds the OpenFable CLI
- Installs a global `openfable` binary on PATH
- Adds a shell alias for `openfable`
- Installs and configures Tailscale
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
DEFAULT_SHELL_RC = {
    "bash": HOME / ".bashrc",
    "zsh": HOME / ".zshrc",
    "fish": HOME / ".config" / "fish" / "config.fish",
}


def run(cmd: list[str], *, check: bool = True, env: dict[str, str] | None = None, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    print(f"+ {' '.join(cmd)}")
    return subprocess.run(cmd, check=check, text=True, env=env, cwd=str(cwd) if cwd else None)


def have(cmd: str) -> bool:
    return shutil.which(cmd) is not None


def shell_name() -> str:
    return Path(os.environ.get("SHELL", "")).name or "bash"


def rc_files() -> list[Path]:
    files = [HOME / ".profile", HOME / ".bashrc", HOME / ".zshrc"]
    fish = DEFAULT_SHELL_RC["fish"]
    if fish.parent.exists():
        files.append(fish)
    # keep only files that exist or the common ones we can create
    out: list[Path] = []
    for f in files:
        if f.exists() or f.name in {".profile", ".bashrc", ".zshrc"}:
            out.append(f)
    # dedupe while preserving order
    seen: set[Path] = set()
    uniq: list[Path] = []
    for f in out:
        if f not in seen:
            uniq.append(f)
            seen.add(f)
    return uniq


def ensure_line(path: Path, line: str, *, marker: str | None = None) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = path.read_text() if path.exists() else ""
    needle = marker or line
    if needle in content:
        return False
    prefix = "" if (not content or content.endswith("\n")) else "\n"
    path.write_text(content + prefix + line + "\n")
    return True


def ensure_path() -> None:
    LOCAL_BIN.mkdir(parents=True, exist_ok=True)
    export = f'export PATH="{LOCAL_BIN}:$PATH"'
    fish_export = f'set -gx PATH "{LOCAL_BIN}" $PATH'
    changed: list[str] = []
    for rc in rc_files():
        if rc.name == "config.fish":
            if ensure_line(rc, fish_export, marker=str(LOCAL_BIN)):
                changed.append(str(rc))
        else:
            if ensure_line(rc, export, marker=str(LOCAL_BIN)):
                changed.append(str(rc))
    if changed:
        print(f"Added {LOCAL_BIN} to PATH in: {', '.join(changed)}")
    else:
        print(f"{LOCAL_BIN} already on PATH in shell rc files")


def install_alias(launcher: Path) -> None:
    alias_line = f'alias openfable="{launcher}"'
    fish_line = f'alias openfable "{launcher}"'
    changed: list[str] = []
    for rc in rc_files():
        if rc.name == "config.fish":
            if ensure_line(rc, fish_line, marker="alias openfable "):
                changed.append(str(rc))
        else:
            if ensure_line(rc, alias_line, marker="alias openfable="):
                changed.append(str(rc))
    if changed:
        print(f"Added openfable alias in: {', '.join(changed)}")
    else:
        print("openfable alias already present")


def install_bun_if_missing() -> None:
    if have("bun"):
        return
    print("bun not found; installing bun...")
    if platform.system().lower() == "windows":
        run(["powershell", "-ExecutionPolicy", "Bypass", "-Command", "irm https://bun.sh/install.ps1 | iex"], check=False)
    else:
        run(["bash", "-lc", "curl -fsSL https://bun.sh/install | bash"], check=True)
    bun_bin = HOME / ".bun" / "bin"
    if bun_bin.exists():
        os.environ["PATH"] = str(bun_bin) + os.pathsep + os.environ.get("PATH", "")


def build_openfable(*, skip_build: bool) -> Path:
    install_bun_if_missing()
    if not have("bun"):
        raise SystemExit("bun is required but was not found on PATH after install attempt")

    run(["bun", "install"], cwd=ROOT)

    if not skip_build:
        # Build a single native binary for the current platform when possible.
        run(["bun", "run", "script/build.ts", "--single"], cwd=ROOT / "packages" / "opencode")

    dist = ROOT / "packages" / "opencode" / "dist"
    if dist.exists():
        candidates = sorted(dist.glob("openfable-*/bin/openfable*"))
        if candidates:
            # prefer exact platform match
            sysname = {"Darwin": "darwin", "Linux": "linux", "Windows": "windows"}.get(platform.system(), platform.system().lower())
            machine = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine().lower(), platform.machine().lower())
            preferred = [c for c in candidates if sysname in c.parts[-3] and machine in c.parts[-3]]
            pick = preferred[0] if preferred else candidates[0]
            return pick

    # Fallback: use the source bin wrapper (runs via bun/node resolution)
    src_bin = ROOT / "packages" / "opencode" / "bin" / "mimo"
    if src_bin.exists():
        return src_bin

    raise SystemExit("Could not locate an openfable binary after build/install")


def install_openfable_binary(built: Path) -> Path:
    LOCAL_BIN.mkdir(parents=True, exist_ok=True)
    target = LOCAL_BIN / ("openfable.exe" if platform.system().lower() == "windows" else "openfable")

    # For a real compiled binary, symlink/copy it. For a JS wrapper, create a launcher.
    is_binary = False
    if built.is_file():
        if built.suffix == ".exe":
            is_binary = True
        else:
            try:
                head = built.read_bytes()[:4]
                is_binary = head.startswith(b"\x7fELF") or head.startswith(b"MZ")
            except OSError:
                is_binary = False

    if target.exists() or target.is_symlink():
        target.unlink()

    if is_binary:
        try:
            target.symlink_to(built)
        except OSError:
            shutil.copy2(built, target)
            mode = target.stat().st_mode
            target.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    else:
        # Create a stable launcher that runs the built JS entrypoint or source via bun.
        launcher = f"""#!/usr/bin/env bash
set -euo pipefail
ROOT="{ROOT}"
BIN="{built}"
export PATH="$HOME/.bun/bin:$HOME/.local/bin:$PATH"
if command -v bun >/dev/null 2>&1; then
  exec bun run --conditions=browser "$ROOT/packages/opencode/src/index.ts" "$@"
fi
if command -v node >/dev/null 2>&1; then
  exec node "$BIN" "$@"
fi
exec "$BIN" "$@"
"""
        target.write_text(launcher)
        mode = target.stat().st_mode
        target.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    print(f"Installed openfable binary: {target} -> {built}")
    return target


def rc_for_os(system: str) -> list[Path]:
    """Return OS-appropriate shell rc files for env var export."""
    if system == "darwin":
        candidates = [HOME / ".zshrc", HOME / ".bash_profile", HOME / ".profile"]
    elif system == "windows":
        candidates = [HOME / ".bashrc", HOME / ".profile", HOME / ".bash_profile"]
    else:
        candidates = [HOME / ".bashrc", HOME / ".zshrc", HOME / ".profile"]
    out: list[Path] = []
    seen: set[Path] = set()
    for f in candidates:
        if f not in seen:
            out.append(f)
            seen.add(f)
    return out


def export_env_var(name: str, value: str, system: str) -> list[str]:
    """Export an env var into OS-appropriate shell rc files without printing the value."""
    if system == "windows":
        line = f'setx {name} "{value}" /M'
        changed: list[str] = []
        for rc in rc_for_os(system):
            if ensure_line(rc, line, marker=f'setx {name} '):
                changed.append(str(rc))
        return changed

    export_line = f'export {name}="{value}"'
    changed = []
    for rc in rc_for_os(system):
        if rc.name == "config.fish":
            fish_line = f'set -gx {name} "{value}"'
            if ensure_line(rc, fish_line, marker=f'set -gx {name} '):
                changed.append(str(rc))
        else:
            if ensure_line(rc, export_line, marker=f'export {name}='):
                changed.append(str(rc))
    return changed


def request_github_pat(*, provided: str | None) -> str | None:
    """Get a GitHub PAT from arg/env/interactive prompt (value never echoed)."""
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


def install_tailscale(*, configure: bool, authkey: str | None, ssh: bool) -> None:
    system = platform.system().lower()
    if have("tailscale"):
        print("tailscale already installed")
    else:
        print("Installing Tailscale...")
        if system == "linux":
            # Official Tailscale install script (uses sudo internally when needed)
            run(["bash", "-lc", "curl -fsSL https://tailscale.com/install.sh | sh"], check=True)
        elif system == "darwin":
            if have("brew"):
                run(["brew", "install", "tailscale"], check=False)
                # also install cask for GUI if desired; CLI is enough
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
        else:
            print(f"Unsupported OS for automatic Tailscale install: {system}")

    if not configure:
        print("Skipping Tailscale configuration (use --configure-tailscale to run 'tailscale up').")
        return

    if not have("tailscale"):
        print("tailscale command not found; cannot configure.")
        return

    cmd = ["tailscale", "up"]
    if authkey:
        cmd += ["--authkey", authkey]
    if ssh:
        cmd += ["--ssh"]
    # On Linux, tailscale up usually needs root.
    if system == "linux" and hasattr(os, "geteuid") and os.geteuid() != 0 and have("sudo"):
        cmd = ["sudo"] + cmd
    run(cmd, check=False)


def main() -> None:
    parser = argparse.ArgumentParser(description="Set up OpenFable and Tailscale")
    parser.add_argument("--skip-build", action="store_true", help="Skip building the native openfable binary")
    parser.add_argument("--skip-tailscale", action="store_true", help="Skip Tailscale installation/configuration")
    parser.add_argument("--configure-tailscale", action="store_true", help="Run 'tailscale up' after install")
    parser.add_argument("--tailscale-authkey", default=os.environ.get("TAILSCALE_AUTHKEY"), help="Tailscale auth key (or set TAILSCALE_AUTHKEY)")
    parser.add_argument("--tailscale-ssh", action="store_true", help="Enable Tailscale SSH when configuring")
    parser.add_argument("--no-alias", action="store_true", help="Do not add shell alias")
    parser.add_argument("--github-pat", default=None, help="GitHub PAT (or set GITHUB_PAT/GH_TOKEN env var)")
    parser.add_argument("--skip-github-pat", action="store_true", help="Skip GitHub PAT setup")
    args = parser.parse_args()

    print("==> OpenFable setup")
    print(f"Repo: {ROOT}")

    built = build_openfable(skip_build=args.skip_build)
    launcher = install_openfable_binary(built)
    ensure_path()
    if not args.no_alias:
        install_alias(launcher)

    system = platform.system().lower()
    if not args.skip_github_pat:
        pat = request_github_pat(provided=args.github_pat)
        if pat:
            os.environ["GITHUB_PAT"] = pat
            changed = export_env_var("GITHUB_PAT", pat, system)
            masked = pat[:4] + "…" + pat[-4:] if len(pat) > 8 else "****"
            print(f"Exported GITHUB_PAT ({masked}) to: {', '.join(changed) if changed else 'already present'}")
        else:
            print("No GitHub PAT provided; skipping GITHUB_PAT export.")

    if not args.skip_tailscale:
        install_tailscale(configure=args.configure_tailscale, authkey=args.tailscale_authkey, ssh=args.tailscale_ssh)

    print("\nSetup complete.")
    print("Open a new shell or run: source ~/.bashrc (or your shell rc)")
    print("Then run: openfable")
    if not args.configure_tailscale and not args.skip_tailscale:
        print("To connect Tailscale: sudo tailscale up  (or rerun with --configure-tailscale --tailscale-authkey <key>)")


if __name__ == "__main__":
    main()
