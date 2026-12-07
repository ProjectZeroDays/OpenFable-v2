#!/usr/bin/env python3
"""openfable-remote — expose a terminal session to the internet, safely.

Installs and launches a browser terminal (ttyd) plus one or more tunnels
(Cloudflare Tunnel and/or opentunnel.xyz), protected by HTTP Basic auth.
Works on Windows, macOS and Linux with Python 3.8+ and only the stdlib.

Typical use on your VPS:

    python3 openfable_remote.py up
    # -> https://random-words.trycloudflare.com
    #    username: openfable
    #    password: <generated>

Other commands:

    python3 openfable_remote.py status
    python3 openfable_remote.py link
    python3 openfable_remote.py logs
    python3 openfable_remote.py down
    python3 openfable_remote.py install

Security model:
  * ttyd binds to 127.0.0.1 only; the tunnel is the only public ingress.
  * Basic auth is mandatory; a strong password is generated per session.
  * HTTPS is provided by the tunnel (Cloudflare / opentunnel terminate TLS).
  * The session auto-stops after --hours (default 24) unless --hours 0.
  * The public link grants terminal access. Treat it like an SSH password.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import secrets
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request
from pathlib import Path

APP = "openfable-remote"
VERSION = "1.0.0"
DEFAULT_USER = "openfable"
DEFAULT_HOURS = 24.0

TTYD_VERSION = "1.7.7"
TTYD_BASE = f"https://github.com/tsl0922/ttyd/releases/download/{TTYD_VERSION}"
CLOUDFLARED_BASE = "https://github.com/cloudflare/cloudflared/releases/latest/download"
OPENTUNNEL_INSTALL = "https://opentunnel.xyz/install"

CF_QUICK_URL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
OT_URL_RE = re.compile(r"https://[A-Za-z0-9._-]+\.opentunnel\.xyz[^\s\"']*")


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #


def info(message: str) -> None:
    print(f"[*] {message}", flush=True)


def ok(message: str) -> None:
    print(f"[+] {message}", flush=True)


def warn(message: str) -> None:
    print(f"[!] {message}", flush=True)


def die(message: str, code: int = 1) -> "None":
    print(f"[x] {message}", file=sys.stderr, flush=True)
    raise SystemExit(code)


def os_name() -> str:
    system = platform.system().lower()
    if system == "darwin":
        return "darwin"
    if system == "windows":
        return "windows"
    return "linux"


def arch_name() -> str:
    machine = platform.machine().lower()
    if machine in ("x86_64", "amd64", "x64"):
        return "amd64"
    if machine in ("aarch64", "arm64"):
        return "arm64"
    if machine in ("armv7l", "armv6l", "arm"):
        return "arm"
    if machine in ("i386", "i686", "x86"):
        return "x86"
    return machine


def exe(name: str) -> str:
    return f"{name}.exe" if os_name() == "windows" else name


def home_dir() -> Path:
    configured = os.environ.get("OPENFABLE_HOME") or os.environ.get("OPENCODE_HOME")
    return Path(configured).expanduser() if configured else Path.home() / ".openfable"


STATE_DIR = home_dir() / "remote"
BIN_DIR = home_dir() / "bin"
STATE_FILE = STATE_DIR / "state.json"


def secure_mkdir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    if os_name() != "windows":
        try:
            os.chmod(path, 0o700)
        except OSError:
            pass


def load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text())
    except (FileNotFoundError, ValueError):
        return {}


def save_state(state: dict) -> None:
    secure_mkdir(STATE_DIR)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2))
    if os_name() != "windows":
        os.chmod(tmp, 0o600)
    os.replace(tmp, STATE_FILE)


def run(command: list, check: bool = True, capture: bool = False, timeout: int | None = None):
    printable = " ".join(str(part) for part in command)
    info(f"$ {printable}")
    try:
        return subprocess.run(
            [str(part) for part in command],
            check=check,
            text=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE if capture else None,
            stderr=subprocess.STDOUT if capture else None,
        )
    except subprocess.CalledProcessError as error:
        if capture and error.stdout:
            print(error.stdout, end="", file=sys.stderr)
        raise


def _open(url: str):
    request = urllib.request.Request(url, headers={"User-Agent": f"{APP}/{VERSION}"})
    return urllib.request.urlopen(request, timeout=180)


def download(url: str, dest: Path, mode: int = 0o755) -> None:
    secure_mkdir(dest.parent)
    tmp = dest.with_name(dest.name + ".part")
    info(f"downloading {url}")
    try:
        with _open(url) as response, open(tmp, "wb") as handle:
            shutil.copyfileobj(response, handle)
    except urllib.error.HTTPError as error:
        die(f"download failed ({error.code}): {url}")
    except urllib.error.URLError as error:
        die(f"download failed ({error.reason}): {url}")
    os.replace(tmp, dest)
    if os_name() != "windows":
        os.chmod(dest, mode)


def download_tgz_member(url: str, member: str, dest: Path) -> None:
    secure_mkdir(dest.parent)
    tmp_dir = STATE_DIR / "tmp"
    secure_mkdir(tmp_dir)
    archive = tmp_dir / Path(url).name
    download(url, archive, mode=0o600)
    info(f"extracting {member}")
    with tarfile.open(archive, "r:gz") as tar:
        tar.extractall(tmp_dir)
    source = tmp_dir / member
    if not source.exists():
        die(f"{member} not found in {archive.name}")
    shutil.copy2(source, dest)
    if os_name() != "windows":
        os.chmod(dest, 0o755)


# --------------------------------------------------------------------------- #
# dependency installation
# --------------------------------------------------------------------------- #


def installed(name: str) -> Path | None:
    found = shutil.which(name)
    if found:
        return Path(found)
    candidate = BIN_DIR / exe(name)
    if candidate.exists():
        return candidate
    return None


def ensure_ttyd() -> Path:
    found = installed("ttyd")
    if found:
        return found

    target = BIN_DIR / exe("ttyd")
    if target.exists():
        return target

    system = os_name()
    if system == "darwin":
        if shutil.which("brew"):
            run(["brew", "install", "ttyd"], check=False)
            for candidate in ("/opt/homebrew/bin/ttyd", "/usr/local/bin/ttyd"):
                if Path(candidate).exists():
                    return Path(candidate)
            found = shutil.which("ttyd")
            if found:
                return Path(found)
        die(
            "ttyd has no prebuilt macOS binary. Install Homebrew "
            "(https://brew.sh) and run: brew install ttyd"
        )

    if system == "windows":
        asset = "ttyd.win32.exe"
    else:
        assets = {
            "amd64": "ttyd.x86_64",
            "arm64": "ttyd.aarch64",
            "arm": "ttyd.arm",
            "x86": "ttyd.i686",
        }
        asset = assets.get(arch_name())
        if not asset:
            die(f"no ttyd build for {system}/{arch_name()}")

    download(f"{TTYD_BASE}/{asset}", target)
    return target


def ensure_cloudflared() -> Path:
    found = installed("cloudflared")
    if found:
        return found

    target = BIN_DIR / exe("cloudflared")
    if target.exists():
        return target

    system = os_name()
    machine = arch_name()

    if system == "linux":
        assets = {
            "amd64": "cloudflared-linux-amd64",
            "arm64": "cloudflared-linux-arm64",
            "arm": "cloudflared-linux-arm",
            "x86": "cloudflared-linux-386",
        }
        asset = assets.get(machine)
        if not asset:
            die(f"no cloudflared build for linux/{machine}")
        download(f"{CLOUDFLARED_BASE}/{asset}", target)
        return target

    if system == "darwin":
        assets = {
            "amd64": "cloudflared-darwin-amd64.tgz",
            "arm64": "cloudflared-darwin-arm64.tgz",
        }
        asset = assets.get(machine)
        if not asset:
            die(f"no cloudflared build for darwin/{machine}")
        download_tgz_member(f"{CLOUDFLARED_BASE}/{asset}", "cloudflared", target)
        return target

    if system == "windows":
        # arm64 has a native build; fall back to amd64 under emulation.
        candidates = ["cloudflared-windows-amd64.exe"]
        if machine == "arm64":
            candidates.insert(0, "cloudflared-windows-arm64.exe")
        last_error = None
        for asset in candidates:
            try:
                download(f"{CLOUDFLARED_BASE}/{asset}", target)
                return target
            except SystemExit as error:
                last_error = error
                warn(f"{asset} unavailable, trying next")
        die(f"could not download cloudflared for windows/{machine}: {last_error}")

    die(f"unsupported platform: {system}")


def ensure_opentunnel() -> Path | None:
    found = installed("opentunnel")
    if found:
        return found

    if os_name() == "windows":
        warn("opentunnel.xyz has no Windows build; using Cloudflare Tunnel only")
        return None

    if shutil.which("npm"):
        result = run(["npm", "install", "-g", "opentunnel"], check=False, capture=True, timeout=300)
        if result.returncode != 0:
            warn("npm install -g opentunnel failed, falling back to the official installer")
        else:
            found = installed("opentunnel")
            if found:
                return found

    if shutil.which("curl") and shutil.which("sh"):
        run(["sh", "-c", f"curl -fsSL {OPENTUNNEL_INSTALL} | sh"], check=False, timeout=300)
    else:
        warn("neither npm nor curl is available; skipping opentunnel.xyz")

    found = installed("opentunnel")
    if not found:
        warn("opentunnel is not installed; continuing with Cloudflare Tunnel only")
    return found


# --------------------------------------------------------------------------- #
# process management
# --------------------------------------------------------------------------- #


def spawn(command: list, log_path: Path, env: dict | None = None) -> subprocess.Popen:
    secure_mkdir(log_path.parent)
    handle = open(log_path, "ab")
    kwargs = dict(
        stdin=subprocess.DEVNULL,
        stdout=handle,
        stderr=subprocess.STDOUT,
        env=env or os.environ.copy(),
    )
    if os_name() == "windows":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen([str(part) for part in command], **kwargs)


def pid_alive(pid) -> bool:
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os_name() == "windows":
        result = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}"],
            capture_output=True,
            text=True,
        )
        return str(pid) in (result.stdout or "")
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def stop_pid(pid) -> None:
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return
    if pid <= 0 or not pid_alive(pid):
        return

    if os_name() == "windows":
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            text=True,
        )
        return

    try:
        os.killpg(os.getpgid(pid), signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        return

    deadline = time.time() + 5
    while time.time() < deadline and pid_alive(pid):
        time.sleep(0.2)
    if pid_alive(pid):
        try:
            os.killpg(os.getpgid(pid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


def free_port(preferred: int = 7681) -> int:
    for candidate in (preferred, 0):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind(("127.0.0.1", candidate))
            return sock.getsockname()[1]
        except OSError:
            continue
        finally:
            sock.close()
    die("could not find a free local port")


def port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


def wait_for_port(port: int, timeout: float = 25.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if port_open("127.0.0.1", port):
            return True
        time.sleep(0.25)
    return False


def wait_for_url(log_path: Path, pattern: re.Pattern, timeout: float = 90.0) -> str | None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            text = log_path.read_text(errors="ignore")
        except FileNotFoundError:
            text = ""
        match = pattern.search(text)
        if match:
            return match.group(0)
        time.sleep(0.5)
    return None


# --------------------------------------------------------------------------- #
# commands
# --------------------------------------------------------------------------- #


def find_agent() -> list[str] | None:
    for name in ("openfable", "opencode"):
        found = shutil.which(name)
        if found:
            return [found]
    return None


def resolve_terminal_command(args) -> list[str]:
    if args.terminal_command:
        return shlex.split(args.terminal_command, posix=os_name() != "windows")
    if not args.shell:
        agent = find_agent()
        if agent:
            return agent
    if os_name() == "windows":
        return ["powershell.exe", "-NoLogo"]
    return [os.environ.get("SHELL") or "/bin/bash"]


def provider_list(requested: str) -> list[str]:
    providers: list[str] = []
    if requested in ("both", "cloudflared"):
        providers.append("cloudflared")
    if requested in ("both", "opentunnel"):
        if os_name() == "windows":
            warn("opentunnel.xyz is not available on Windows; skipping it")
        else:
            providers.append("opentunnel")
    return providers


def cmd_install(args) -> None:
    ensure_ttyd()
    ensure_cloudflared()
    if args.provider in ("both", "opentunnel"):
        ensure_opentunnel()
    ok("dependencies installed")
    info(f"binaries: {BIN_DIR}")


def cmd_up(args) -> None:
    state = load_state()
    if state and not args.restart:
        alive = [pid for pid in (state.get("pids") or {}).values() if pid_alive(pid)]
        if alive:
            warn("a remote session is already running; use --restart to replace it")
            print_summary(state)
            return
    if state and args.restart:
        cmd_down(argparse.Namespace())

    providers = provider_list(args.provider)
    if not args.no_install:
        ttyd = ensure_ttyd()
        cloudflared = ensure_cloudflared() if "cloudflared" in providers else None
    else:
        ttyd = installed("ttyd")
        cloudflared = installed("cloudflared")
        if not ttyd:
            die("ttyd not found and --no-install was given")
    opentunnel = ensure_opentunnel() if ("opentunnel" in providers and not args.no_install) else installed("opentunnel")

    terminal = resolve_terminal_command(args)
    port = args.port or free_port()
    if args.port and not port_open_free(port):
        die(f"port {port} is already in use")

    username = args.username or DEFAULT_USER
    password = args.password or secrets.token_urlsafe(18)
    if ":" in username or ":" in password:
        die("username and password must not contain ':'")

    secure_mkdir(STATE_DIR)
    for stale in ("ttyd.log", "cloudflared.log", "opentunnel.log", "watchdog.log"):
        try:
            (STATE_DIR / stale).unlink()
        except FileNotFoundError:
            pass

    ttyd_log = STATE_DIR / "ttyd.log"
    ttyd_cmd = [
        ttyd,
        "--port",
        str(port),
        "--interface",
        "127.0.0.1",
        "--credential",
        f"{username}:{password}",
        "--writable",
        *terminal,
    ]
    info(f"starting terminal: {' '.join(str(part) for part in terminal)}")
    ttyd_proc = spawn(ttyd_cmd, ttyd_log)
    if not wait_for_port(port, timeout=30):
        stop_pid(ttyd_proc.pid)
        tail(ttyd_log)
        die(f"ttyd failed to start on 127.0.0.1:{port}; see {ttyd_log}")
    ok(f"terminal listening on http://127.0.0.1:{port}")

    urls: dict[str, str] = {}
    pids: dict[str, int] = {"ttyd": ttyd_proc.pid}
    ot_name = None
    ot_binary = opentunnel

    if "cloudflared" in providers and cloudflared:
        cf_log = STATE_DIR / "cloudflared.log"
        token = os.environ.get("CF_TUNNEL_TOKEN")
        if token:
            cf_cmd = [cloudflared, "tunnel", "--no-autoupdate", "run", "--token", token]
            if args.public_hostname:
                urls["cloudflared"] = args.public_hostname
        else:
            cf_cmd = [
                cloudflared,
                "tunnel",
                "--no-autoupdate",
                "--url",
                f"http://127.0.0.1:{port}",
            ]
        info("starting Cloudflare Tunnel")
        cf_proc = spawn(cf_cmd, cf_log)
        pids["cloudflared"] = cf_proc.pid
        if not token:
            url = wait_for_url(cf_log, CF_QUICK_URL_RE, timeout=90)
            if url:
                urls["cloudflared"] = url
                ok(f"Cloudflare Tunnel: {url}")
            else:
                warn(f"could not read the Cloudflare URL yet; check {cf_log}")
        elif "cloudflared" not in urls:
            warn("CF_TUNNEL_TOKEN set but --public-hostname not given; URL unknown")

    if "opentunnel" in providers:
        if not ot_binary:
            warn("opentunnel requested but not installed; skipping")
        else:
            ot_name = args.name or f"openfable-{secrets.token_hex(4)}"
            ot_log = STATE_DIR / "opentunnel.log"
            info(f"adding opentunnel route '{ot_name}' -> 127.0.0.1:{port}")
            result = run(
                [ot_binary, "route", "add", str(port), "--name", ot_name],
                check=False,
                capture=True,
                timeout=180,
            )
            output = result.stdout or ""
            ot_log.write_text(output)
            match = OT_URL_RE.search(output)
            if match:
                urls["opentunnel"] = match.group(0).rstrip(".,")
                ok(f"opentunnel.xyz: {urls['opentunnel']}")
            else:
                warn("could not read the opentunnel URL; may already be provisioned")
                status = run([ot_binary, "route", "list"], check=False, capture=True, timeout=60)
                (ot_log.open("a")).write(status.stdout or "")
                match = OT_URL_RE.search(status.stdout or "")
                if match:
                    urls["opentunnel"] = match.group(0).rstrip(".,")
                    ok(f"opentunnel.xyz: {urls['opentunnel']}")

    started = time.time()
    expires = started + args.hours * 3600 if args.hours and args.hours > 0 else None
    watchdog_pid = None
    if expires and not args.foreground:
        watchdog_pid = spawn_watchdog(expires)

    state = {
        "version": VERSION,
        "started_at": started,
        "expires_at": expires,
        "port": port,
        "username": username,
        "password": password,
        "command": terminal,
        "pids": pids,
        "watchdog_pid": watchdog_pid,
        "urls": urls,
        "providers": providers,
        "opentunnel_name": ot_name,
        "logs": {
            "ttyd": str(ttyd_log),
            "cloudflared": str(STATE_DIR / "cloudflared.log"),
            "opentunnel": str(STATE_DIR / "opentunnel.log"),
        },
    }
    save_state(state)
    print()
    print_summary(state)

    if args.foreground:
        info("running in the foreground; press Ctrl+C to stop")
        try:
            while expires is None or time.time() < expires:
                time.sleep(2)
        except KeyboardInterrupt:
            print()
        cmd_down(argparse.Namespace())


def port_open_free(port: int) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def spawn_watchdog(expires: float) -> int:
    command = [
        sys.executable,
        os.path.abspath(__file__),
        "_watchdog",
        "--state",
        str(STATE_FILE),
        "--at",
        str(expires),
    ]
    process = spawn(command, STATE_DIR / "watchdog.log")
    return process.pid


def cmd_down(args) -> None:
    state = load_state()
    if not state:
        info("no active remote session")
        return

    for name, pid in (state.get("pids") or {}).items():
        if pid and pid_alive(pid):
            info(f"stopping {name} (pid {pid})")
            stop_pid(pid)

    watchdog_pid = state.get("watchdog_pid")
    if watchdog_pid and pid_alive(watchdog_pid):
        stop_pid(watchdog_pid)

    ot_name = state.get("opentunnel_name")
    opentunnel = installed("opentunnel")
    if ot_name and opentunnel:
        info(f"removing opentunnel route '{ot_name}'")
        run([opentunnel, "route", "remove", ot_name], check=False, capture=True, timeout=60)
        run([opentunnel, "down"], check=False, capture=True, timeout=60)

    try:
        STATE_FILE.unlink()
    except FileNotFoundError:
        pass
    ok("remote session stopped")


def cmd_status(args) -> None:
    state = load_state()
    if not state:
        info("no active remote session")
        return
    if state.get("expires_at"):
        remaining = max(0, int(state["expires_at"] - time.time()))
        state["remaining_seconds"] = remaining
    print_summary(state, detailed=True)


def cmd_link(args) -> None:
    state = load_state()
    if not state:
        die("no active remote session; run 'up' first")
    urls = state.get("urls") or {}
    if not urls:
        die("no tunnel URL recorded; check logs")
    for provider, url in urls.items():
        print(f"{provider}: {url}")
    print(f"username: {state.get('username')}")
    print(f"password: {state.get('password')}")


def cmd_logs(args) -> None:
    state = load_state()
    if not state:
        die("no active remote session")
    for name, path in (state.get("logs") or {}).items():
        print(f"== {name}: {path} ==")
        tail(Path(path), lines=args.lines)
        print()


def cmd_watchdog(args) -> None:
    state_path = Path(args.state)
    while time.time() < args.at:
        time.sleep(min(30, max(1, args.at - time.time())))
    try:
        global STATE_FILE
        STATE_FILE = state_path
        cmd_down(argparse.Namespace())
    except Exception as error:  # noqa: BLE001 - watchdog must never wedge
        print(f"[x] watchdog failed: {error}", file=sys.stderr, flush=True)


# --------------------------------------------------------------------------- #
# presentation
# --------------------------------------------------------------------------- #


def tail(path: Path, lines: int = 40) -> None:
    try:
        content = path.read_text(errors="ignore").splitlines()
    except FileNotFoundError:
        print(f"(missing: {path})")
        return
    for line in content[-lines:]:
        print(line)


def print_summary(state: dict, detailed: bool = False) -> None:
    urls = state.get("urls") or {}
    print("=" * 68)
    print("  OpenFable remote terminal")
    print("=" * 68)
    if urls:
        for provider, url in urls.items():
            print(f"  {provider:12} {url}")
    else:
        print("  (no tunnel URL recorded)")
    print(f"  username     {state.get('username')}")
    print(f"  password     {state.get('password')}")
    print(f"  local port   {state.get('port')}")
    print(f"  command      {' '.join(str(part) for part in (state.get('command') or []))}")
    expires = state.get("expires_at")
    if expires:
        remaining = max(0, int(expires - time.time()))
        hours, remainder = divmod(remaining, 3600)
        minutes = remainder // 60
        print(f"  expires in   {hours}h {minutes}m")
    elif expires == 0:
        print("  expires      never")
    if detailed:
        for name, pid in (state.get("pids") or {}).items():
            print(f"  {name:12} pid {pid} ({'alive' if pid_alive(pid) else 'dead'})")
    print("-" * 68)
    print("  The link grants terminal access. Keep the password private.")
    print("  Stop with: python3 openfable_remote.py down")
    print("=" * 68)


# --------------------------------------------------------------------------- #
# entrypoint
# --------------------------------------------------------------------------- #


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="openfable-remote",
        description="Expose a terminal to the internet safely (ttyd + tunnels).",
    )
    sub = parser.add_subparsers(dest="subcommand")

    up = sub.add_parser("up", help="install dependencies, launch, and print the link")
    up.add_argument("--port", type=int, default=0, help="local terminal port (default: auto)")
    up.add_argument(
        "--hours",
        type=float,
        default=DEFAULT_HOURS,
        help="auto-stop after N hours; 0 disables (default: 24)",
    )
    up.add_argument(
        "--provider",
        choices=["both", "cloudflared", "opentunnel"],
        default="both",
        help="tunnel provider(s) to launch (default: both)",
    )
    up.add_argument("--shell", action="store_true", help="run a shell instead of the agent")
    up.add_argument("--command", dest="terminal_command", help="explicit command to run in the terminal")
    up.add_argument("--name", help="opentunnel route name")
    up.add_argument("--username", default=DEFAULT_USER)
    up.add_argument("--password", help="fixed password (default: generated)")
    up.add_argument("--public-hostname", help="public URL for a named Cloudflare tunnel")
    up.add_argument("--foreground", action="store_true", help="stay attached and stream until stopped")
    up.add_argument("--no-install", action="store_true", help="do not download/install missing tools")
    up.add_argument("--restart", action="store_true", help="stop an existing session first")

    sub.add_parser("down", help="stop the session and tear down tunnels")
    sub.add_parser("status", help="show session state and liveness")
    sub.add_parser("link", help="print the public URL and credentials")

    logs = sub.add_parser("logs", help="show recent tunnel logs")
    logs.add_argument("-n", "--lines", type=int, default=40)

    install = sub.add_parser("install", help="install dependencies only")
    install.add_argument(
        "--provider",
        choices=["both", "cloudflared", "opentunnel"],
        default="both",
    )

    watchdog = sub.add_parser("_watchdog")
    watchdog.add_argument("--state", required=True)
    watchdog.add_argument("--at", type=float, required=True)

    return parser


SUBCOMMANDS = {"up", "down", "status", "link", "logs", "install", "_watchdog"}


def main(argv: list[str]) -> int:
    parser = build_parser()
    if not argv or argv[0] not in SUBCOMMANDS:
        if argv and argv[0] in ("-h", "--help"):
            parser.print_help()
            return 0
        argv = ["up", *argv]
    args = parser.parse_args(argv)

    handlers = {
        "up": cmd_up,
        "down": cmd_down,
        "status": cmd_status,
        "link": cmd_link,
        "logs": cmd_logs,
        "install": cmd_install,
        "_watchdog": cmd_watchdog,
    }
    handlers[args.subcommand](args)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        print()
        raise SystemExit(130)
