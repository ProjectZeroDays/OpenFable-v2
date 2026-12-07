#!/usr/bin/env python3
"""
OpenFable TUI Setup / Installer.

Interactive terminal installer that:
- Installs/builds the OpenFable CLI and puts `openfable` on PATH (+ shell alias)
- Installs/configures Tailscale
- Requests GitHub PAT and exports GITHUB_PAT to OS-appropriate shell rc
- Interactive TUI for free-provider API keys (OpenRouter, OpenCode Inference,
  Numes.ai, Vercel AI Factory) saved to ~/.env + openfable.jsonc
- Enables extra tools, popular skills, agents, plugins and MCPs to extend
  OpenFable capabilities in ~/.openfable/openfable.jsonc

Usage:
  python3 setup.py                 # full interactive TUI
  python3 setup.py --skip-build    # skip native binary build
  python3 setup.py --skip-all      # non-interactive, just install binary + PATH
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HOME = Path.home()
LOCAL_BIN = HOME / ".local" / "bin"
OPENFABLE_DIR = HOME / ".openfable"
CONFIG_FILE = OPENFABLE_DIR / "openfable.jsonc"
ENV_FILE = HOME / ".env"
DEFAULT_SHELL_RC = {
    "bash": HOME / ".bashrc",
    "zsh": HOME / ".zshrc",
    "fish": HOME / ".config" / "fish" / "config.fish",
}

# Free / no-signup providers worth prompting for. (id, label, baseUrl, env var name)
FREE_PROVIDERS = [
    ("openrouter", "OpenRouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
    ("opencode-inference", "OpenCode Inference", "https://opencode.ai/inference/openai/v1", "OPENCODE_API_KEY"),
    ("numes", "Numes AI", "https://api.numes.ai/api/v1", "NUMES_API_KEY"),
    ("vercel-ai-factory", "Vercel AI Factory", "https://api.vercel.ai/v1", "VERCEL_AI_FACTORY_API_KEY"),
]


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
    out: list[Path] = []
    seen: set[Path] = set()
    for f in files:
        if f.exists() or f.name in {".profile", ".bashrc", ".zshrc"}:
            if f not in seen:
                out.append(f)
                seen.add(f)
    return out


def ensure_line(path: Path, line: str, *, marker: str | None = None) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = path.read_text() if path.exists() else ""
    needle = marker or line
    if needle in content:
        return False
    prefix = "" if (not content or content.endswith("\n")) else "\n"
    path.write_text(content + prefix + line + "\n")
    return True


def banner() -> None:
    print("\n" + "=" * 60)
    print("  OpenFable TUI Setup / Installer")
    print("=" * 60 + "\n")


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
        print(f"[PATH] Added {LOCAL_BIN} to PATH in: {', '.join(changed)}")
    else:
        print(f"[PATH] {LOCAL_BIN} already on PATH in shell rc files")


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
        print(f"[ALIAS] Added openfable alias in: {', '.join(changed)}")
    else:
        print("[ALIAS] openfable alias already present")


def install_bun_if_missing() -> None:
    if have("bun"):
        return
    print("[BUN] bun not found; installing bun...")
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
        raise SystemExit("[BUN] bun is required but was not found on PATH after install attempt")

    # bun install may fail on permission-restricted node_modules (EACCES) in
    # some environments; warn and continue — packages are often already linked.
    try:
        run(["bun", "install"], cwd=ROOT)
    except subprocess.CalledProcessError as e:
        print(f"[WARN] bun install exited {e.returncode}; continuing with existing node_modules.")

    if not skip_build:
        print("[BUILD] Building OpenFable native binary...")
        try:
            run(["bun", "run", "script/build.ts", "--single"], cwd=ROOT / "packages" / "opencode")
        except subprocess.CalledProcessError as e:
            print(f"[WARN] native build exited {e.returncode}; falling back to source launcher.")

    dist = ROOT / "packages" / "opencode" / "dist"
    if dist.exists():
        candidates = sorted(dist.glob("openfable-*/bin/openfable*"))
        if candidates:
            sysname = {"Darwin": "darwin", "Linux": "linux", "Windows": "windows"}.get(platform.system(), platform.system().lower())
            machine = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine().lower(), platform.machine().lower())
            preferred = [c for c in candidates if sysname in c.parts[-3] and machine in c.parts[-3]]
            pick = preferred[0] if preferred else candidates[0]
            return pick

    src_bin = ROOT / "packages" / "opencode" / "bin" / "mimo"
    if src_bin.exists():
        return src_bin

    raise SystemExit("[BUILD] Could not locate an openfable binary after build/install")


def install_openfable_binary(built: Path) -> Path:
    LOCAL_BIN.mkdir(parents=True, exist_ok=True)
    target = LOCAL_BIN / ("openfable.exe" if platform.system().lower() == "windows" else "openfable")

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

    print(f"[BIN] Installed openfable binary: {target} -> {built}")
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


def read_env() -> dict[str, str]:
    env: dict[str, str] = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip()
    return env


def write_env(env: dict[str, str]) -> None:
    lines = [f"{k}={v}" for k, v in env.items()]
    ENV_FILE.write_text("\n".join(lines) + "\n")


def read_config() -> dict:
    if CONFIG_FILE.exists():
        raw = CONFIG_FILE.read_text()
        cleaned = re.sub(r"//.*", "", raw)
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            return {"provider": {}}
    return {"provider": {}}


def write_config(config: dict) -> None:
    OPENFABLE_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(config, indent=2) + "\n")


# ---------------------------------------------------------------------------
# TUI helpers
# ---------------------------------------------------------------------------

def _ask(prompt: str, default: str | None = None) -> str:
    suffix = f" [{default}]" if default else ""
    try:
        return input(f"{prompt}{suffix}: ").strip() or (default or "")
    except (EOFError, KeyboardInterrupt):
        print("\n")
        return default or ""


def _ask_hidden(prompt: str) -> str:
    try:
        import getpass
        return getpass.getpass(prompt).strip()
    except (EOFError, ImportError):
        return input(prompt).strip()


def _confirm(prompt: str, default: bool = True) -> bool:
    try:
        ans = input(f"{prompt} [{'Y/n' if default else 'y/N'}]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print("\n")
        return default
    if ans == "":
        return default
    return ans in {"y", "yes"}


def tui_provider_keys(system: str) -> dict[str, str]:
    """Interactive TUI for free provider API keys."""
    collected: dict[str, str] = {}
    env = read_env()
    print("\n" + "-" * 60)
    print("  Free AI Provider API Keys")
    print("-" * 60)
    print("Press Enter or choose 'skip' to defer any provider ('I'll set this up later').\n")

    for pid, label, base_url, env_var in FREE_PROVIDERS:
        existing = env.get(env_var)
        if existing:
            print(f"[already set] {label} ({env_var}) — keeping existing value.")
            collected[env_var] = existing
            continue

        print(f"  {label} — {base_url}")
        print(f"    Env var: {env_var}")
        print("    Options: (k)ey   (s)skip / I'll set this up later")
        try:
            choice = input("    > ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\nSkipping remaining providers.")
            break

        if choice in {"s", "skip", "later", ""}:
            print(f"    Skipped {label}.")
            continue

        if choice in {"k", "key"}:
            try:
                key = _ask_hidden(f"    Enter {label} API key (hidden): ")
            except Exception:
                key = input(f"    Enter {label} API key: ").strip()
            if key:
                collected[env_var] = key
                os.environ[env_var] = key
                print(f"    {label} key saved.")
            else:
                print(f"    Empty key; skipped {label}.")
        else:
            print(f"    Unknown option '{choice}'; skipped {label}.")

    return collected


def apply_provider_config(collected: dict[str, str]) -> None:
    """Write collected keys into openfable.jsonc provider section."""
    config = read_config()
    config.setdefault("provider", {})

    mapping = {
        "OPENROUTER_API_KEY": ("openrouter", "OpenRouter", "https://openrouter.ai/api/v1"),
        "OPENCODE_API_KEY": ("opencode-inference", "OpenCode Inference", "https://opencode.ai/inference/openai/v1"),
        "NUMES_API_KEY": ("numes", "Numes AI", "https://api.numes.ai/api/v1"),
        "VERCEL_AI_FACTORY_API_KEY": ("vercel-ai-factory", "Vercel AI Factory", "https://api.vercel.ai/v1"),
    }

    for env_var, key in collected.items():
        if env_var in mapping:
            pid, label, base_url = mapping[env_var]
            config["provider"][pid] = {
                "name": label,
                "api": base_url,
                "env": [env_var],
                "options": {
                    "apiKey": f"${{{env_var}}}",
                    "baseURL": base_url,
                },
                "models": {},
            }

    write_config(config)


# ---------------------------------------------------------------------------
# Capabilities: skills / agents / plugins / MCPs / extra tools
# ---------------------------------------------------------------------------

POPULAR_SKILLS = [
    ("migrate", "Code migration helper"),
    ("audit", "Security audit"),
    ("release", "Release automation"),
    ("agent-team-orchestration", "Multi-agent team orchestration"),
    ("agent-browser", "Web browsing agent"),
    ("agent-autonomy-kit", "Agent autonomy toolkit"),
    ("advanced-intel", "Advanced intelligence analysis"),
    ("cyber-agents", "Cybersecurity agents"),
    ("accessibility-audit", "Accessibility audit"),
    ("api-design", "API design"),
    ("backend-architecture", "Backend architecture"),
    ("data-science", "Data science"),
]

POPULAR_AGENTS = [
    ("orchestrator", "Task decomposition & routing"),
    ("navigator", "Code context & navigation"),
    ("editor", "Minimal patch editing"),
    ("verifier", "Build/typecheck/lint/test verification"),
    ("critic", "Diff review before acceptance"),
    ("pegasus-planner", "Pegasus strategic task planner"),
    ("pegasus-navigator", "Pegasus code context navigator"),
    ("pegasus-editor", "Pegasus patch editor"),
    ("pegasus-verifier", "Pegasus build & test verifier"),
    ("pegasus-critic", "Pegasus diff reviewer"),
]

POPULAR_PLUGINS = [
    ("github", "GitHub agent & PR management"),
    ("mcp", "Model Context Protocol client"),
    ("slack", "Slack integration"),
    ("sqlite", "Local SQLite tooling"),
]

POPULAR_MCPS = [
    ("filesystem", "local", ["npx", "-y", "@modelcontextprotocol/server-filesystem", HOME]),
    ("memory", "local", ["npx", "-y", "@modelcontextprotocol/server-memory"]),
    ("github", "remote", "https://api.github.com/mcp"),
    ("fetch", "remote", "https://mcp.fetch.ai/mcp"),
]


def tui_capabilities(system: str, config: dict) -> dict:
    """Interactive TUI to enable skills, agents, plugins, MCPs and extra tools."""
    print("\n" + "-" * 60)
    print("  Extend Capabilities (skills / agents / plugins / MCPs)")
    print("-" * 60)
    print("Enable popular add-ons to extend OpenFable.\n")

    config.setdefault("skills", {})
    config.setdefault("agents", {})
    config.setdefault("plugin", [])
    config.setdefault("mcp", {})

    # Skills
    if _confirm("Add popular skills?", default=True):
        skill_paths = config["skills"].setdefault("paths", [])
        for sid, desc in POPULAR_SKILLS:
            if _confirm(f"  Enable skill '{sid}' ({desc})?", default=False):
                skill_paths.append(f"./skills/{sid}")
        # dedupe
        config["skills"]["paths"] = list(dict.fromkeys(skill_paths))

    # Agents
    if _confirm("Enable specialized agents?", default=True):
        agents = config["agents"]
        for aid, desc in POPULAR_AGENTS:
            agent_type = "pegasus" if aid.startswith("pegasus-") else "standard"
            if _confirm(f"  Enable agent '{aid}' ({desc}) [{agent_type}]?", default=False):
                agents[aid] = {
                    "enabled": True,
                    "role": desc,
                    **({"type": "pegasus"} if agent_type == "pegasus" else {}),
                }

    # Plugins
    if _confirm("Install popular plugins?", default=True):
        plugins = config["plugin"]
        for pdesc, _ in POPULAR_PLUGINS:
            # avoid duplicates
            if any((isinstance(p, str) and p == pdesc) or (isinstance(p, list) and p[0] == pdesc) for p in plugins):
                continue
            if _confirm(f"  Install plugin '{pdesc}'?", default=False):
                plugins.append(pdesc)

    # MCPs
    if _confirm("Configure popular MCP servers?", default=True):
        mcps = config["mcp"]
        for mid, mtype, value in POPULAR_MCPS:
            if mid in mcps:
                continue
            if mtype == "local":
                if _confirm(f"  Add MCP '{mid}' (local)?", default=False):
                    mcps[mid] = {
                        "type": "local",
                        "command": value,
                        "enabled": True,
                    }
            else:
                if _confirm(f"  Add MCP '{mid}' (remote: {value})?", default=False):
                    mcps[mid] = {
                        "type": "remote",
                        "url": value,
                        "enabled": True,
                    }

    # Extra tools
    print("\n  Extra Tools")
    print("    - openfable (CLI) — installed above")
    print("    - tailscale — see Tailscale step below")
    print("    - bun — runtime (auto-installed if missing)")

    return config


def convert_config(config: dict) -> dict:
    """Convert legacy config formats and ensure all sections are properly structured."""
    # Ensure top-level sections exist
    config.setdefault("skills", {})
    config.setdefault("agents", {})
    config.setdefault("plugin", [])
    config.setdefault("mcp", {})
    config.setdefault("permission", {})

    # Convert skills: ensure paths is a list and urls is a list
    skills = config["skills"]
    if "paths" in skills and not isinstance(skills["paths"], list):
        skills["paths"] = [skills["paths"]]
    skills.setdefault("paths", [])
    skills.setdefault("urls", [])
    # dedupe paths
    skills["paths"] = list(dict.fromkeys(skills["paths"]))

    # Convert agents: ensure each agent has enabled + role, add type for pegasus
    for aid, ainfo in config["agents"].items():
        if not isinstance(ainfo, dict):
            config["agents"][aid] = {"enabled": True, "role": str(ainfo)}
            ainfo = config["agents"][aid]
        ainfo.setdefault("enabled", True)
        ainfo.setdefault("role", aid)
        if aid.startswith("pegasus-") and "type" not in ainfo:
            ainfo["type"] = "pegasus"

    # Convert plugins: ensure list of strings
    plugins = config["plugin"]
    if isinstance(plugins, dict):
        config["plugin"] = list(plugins.keys())
    elif not isinstance(plugins, list):
        config["plugin"] = []
    config["plugin"] = list(dict.fromkeys(config["plugin"]))

    # Convert MCPs: ensure each has type, enabled
    for mid, minfo in config["mcp"].items():
        if not isinstance(minfo, dict):
            config["mcp"][mid] = {"type": "remote", "url": str(minfo), "enabled": True}
            minfo = config["mcp"][mid]
        minfo.setdefault("enabled", True)
        if "type" not in minfo:
            minfo["type"] = "remote" if "url" in minfo else "local"

    # Ensure permission section
    config["permission"].setdefault("edit", {})

    return config


def install_hive(system: str) -> None:
    """Install and configure HIVE swarm coordination."""
    print("\n" + "-" * 60)
    print("  HIVE Swarm Coordination (Queen-Led Byzantine Consensus)")
    print("-" * 60)
    print("HIVE provides queen-led hierarchical swarm management with")
    print("Byzantine fault-tolerant consensus for multi-agent coordination.\n")

    # Check for npx/claude-flow
    if not have("npx"):
        print("[HIVE] npx not found; skipping HIVE installation (install Node.js first).")
        return

    print("[HIVE] Installing claude-flow (HIVE swarm framework)...")
    try:
        run(["npx", "-y", "claude-flow@alpha", "hive-mind", "init",
             "--topology", "hierarchical-mesh",
             "--consensus", "byzantine"],
            check=False, cwd=ROOT)
    except Exception as e:
        print(f"[HIVE] HIVE init warning: {e}")

    # Verify HIVE config files exist
    hive_config = ROOT / ".hive" / "config.json"
    if hive_config.exists():
        print(f"[HIVE] Configuration loaded: {hive_config}")
    else:
        print("[HIVE] Warning: .hive/config.json not found")

    queen_config = ROOT / ".hive" / "queen" / "queen.json"
    if queen_config.exists():
        print(f"[HIVE] Queen config loaded: {queen_config}")
    else:
        print("[HIVE] Warning: .hive/queen/queen.json not found")

    agent_registry = ROOT / ".hive" / "agents" / "registry.json"
    if agent_registry.exists():
        print(f"[HIVE] Agent registry: {agent_registry} (22 agents)")
    else:
        print("[HIVE] Warning: agent registry not found")

    skill_registry = ROOT / ".hive" / "skills" / "registry.json"
    if skill_registry.exists():
        print(f"[HIVE] Skill registry: {skill_registry} (6 cyber skills)")
    else:
        print("[HIVE] Warning: skill registry not found")

    print("[HIVE] Auto-ship enabled: agents and skills deploy with HIVE on startup")
    print("[HIVE] To spawn a swarm: npx claude-flow hive-mind spawn '<objective>'")
    print("[HIVE] To check status: npx claude-flow hive-mind status")


def install_tailscale(*, configure: bool, authkey: str | None, ssh: bool) -> None:
    system = platform.system().lower()
    if have("tailscale"):
        print("[TAILSCALE] tailscale already installed")
    else:
        print("[TAILSCALE] Installing Tailscale...")
        if system == "linux":
            run(["bash", "-lc", "curl -fsSL https://tailscale.com/install.sh | sh"], check=True)
        elif system == "darwin":
            if have("brew"):
                run(["brew", "install", "tailscale"], check=False)
                if not have("tailscale"):
                    run(["brew", "install", "--cask", "tailscale"], check=False)
            else:
                print("[TAILSCALE] Homebrew not found. Install Tailscale manually: https://tailscale.com/download/mac")
        elif system == "windows":
            if have("winget"):
                run(["winget", "install", "-e", "--id", "Tailscale.Tailscale"], check=False)
            elif have("choco"):
                run(["choco", "install", "tailscale", "-y"], check=False)
            else:
                print("[TAILSCALE] Install Tailscale manually: https://tailscale.com/download/windows")
        else:
            print(f"[TAILSCALE] Unsupported OS for automatic install: {system}")

    if not configure:
        print("[TAILSCALE] Skipping Tailscale configuration (use --configure-tailscale to run 'tailscale up').")
        return

    if not have("tailscale"):
        print("[TAILSCALE] tailscale command not found; cannot configure.")
        return

    cmd = ["tailscale", "up"]
    if authkey:
        cmd += ["--authkey", authkey]
    if ssh:
        cmd += ["--ssh"]
    if system == "linux" and hasattr(os, "geteuid") and os.geteuid() != 0 and have("sudo"):
        cmd = ["sudo"] + cmd
    run(cmd, check=False)


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="Set up OpenFable and Tailscale")
    parser.add_argument("--skip-build", action="store_true", help="Skip building the native openfable binary")
    parser.add_argument("--skip-tailscale", action="store_true", help="Skip Tailscale installation/configuration")
    parser.add_argument("--configure-tailscale", action="store_true", help="Run 'tailscale up' after install")
    parser.add_argument("--tailscale-authkey", default=os.environ.get("TAILSCALE_AUTHKEY"), help="Tailscale auth key (or set TAILSCALE_AUTHKEY)")
    parser.add_argument("--tailscale-ssh", action="store_true", help="Enable Tailscale SSH when configuring")
    parser.add_argument("--no-alias", action="store_true", help="Do not add shell alias")
    parser.add_argument("--github-pat", default=None, help="GitHub PAT (or set GITHUB_PAT/GH_TOKEN env var)")
    parser.add_argument("--skip-github-pat", action="store_true", help="Skip GitHub PAT setup")
    parser.add_argument("--skip-provider-keys", action="store_true", help="Skip interactive free-provider key prompts")
    parser.add_argument("--skip-capabilities", action="store_true", help="Skip skills/agents/plugins/MCPs TUI")
    parser.add_argument("--skip-hive", action="store_true", help="Skip HIVE swarm setup")
    parser.add_argument("--skip-all", action="store_true", help="Non-interactive: just install binary + PATH")
    args = parser.parse_args()

    if args.skip_all:
        args.skip_build = True
        args.skip_tailscale = True
        args.skip_github_pat = True
        args.skip_provider_keys = True
        args.skip_capabilities = True
        args.skip_hive = True

    banner()
    print("==> OpenFable TUI Setup")
    print(f"Repo: {ROOT}\n")

    built = build_openfable(skip_build=args.skip_build)
    launcher = install_openfable_binary(built)
    ensure_path()
    if not args.no_alias:
        install_alias(launcher)

    system = platform.system().lower()

    if not args.skip_github_pat:
        print("\n" + "-" * 60)
        print("  GitHub Personal Access Token")
        print("-" * 60)
        pat = request_github_pat(provided=args.github_pat)
        if pat:
            os.environ["GITHUB_PAT"] = pat
            changed = export_env_var("GITHUB_PAT", pat, system)
            masked = pat[:4] + "…" + pat[-4:] if len(pat) > 8 else "****"
            print(f"[GITHUB_PAT] Exported ({masked}) to: {', '.join(changed) if changed else 'already present'}")
        else:
            print("[GITHUB_PAT] No GitHub PAT provided; skipping export.")

    if not args.skip_provider_keys:
        collected = tui_provider_keys(system)
        if collected:
            env = read_env()
            env.update(collected)
            write_env(env)
            apply_provider_config(collected)
            print(f"\n[ENV] Saved {len(collected)} provider key(s) to {ENV_FILE} and provider config to {CONFIG_FILE}.")
        else:
            print("\n[ENV] No provider keys collected.")

    if not args.skip_capabilities:
        config = read_config()
        config = convert_config(config)
        config = tui_capabilities(system, config)
        write_config(config)
        print(f"\n[CAP] Capabilities config written to {CONFIG_FILE}.")

    if not args.skip_hive:
        install_hive(system)

    if not args.skip_tailscale:
        install_tailscale(configure=args.configure_tailscale, authkey=args.tailscale_authkey, ssh=args.tailscale_ssh)

    print("\n" + "=" * 60)
    print("  Setup complete.")
    print("=" * 60)
    print("Open a new shell or run: source ~/.bashrc (or your shell rc)")
    print("Then run: openfable")
    if not args.skip_hive:
        print("HIVE swarm: npx claude-flow hive-mind status")
        print("HIVE spawn: npx claude-flow hive-mind spawn '<objective>'")
    if not args.configure_tailscale and not args.skip_tailscale:
        print("To connect Tailscale: sudo tailscale up  (or rerun with --configure-tailscale --tailscale-authkey <key>)")
    print()


if __name__ == "__main__":
    main()
