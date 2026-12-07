# OpenFable remote terminal

`openfable_remote.py` exposes a terminal on your machine (a VPS, a dev box, a
container) to the internet so you can reach `openfable` / `opencode` from a
browser anywhere. It works on **Windows, macOS and Linux** with Python 3.8+ and
no third-party Python packages.

It is deliberately opinionated about safety:

- `ttyd` binds to `127.0.0.1` only — the tunnel is the only public ingress.
- HTTP Basic auth is **mandatory**; a strong password is generated per session.
- The tunnel provides HTTPS (Cloudflare / opentunnel terminate TLS).
- The session stops itself after `--hours` (default 24) unless you pass
  `--hours 0`.
- `down` tears down the terminal, the tunnel processes, and the opentunnel
  route/background service.

> The generated link grants terminal access. Treat it like an SSH password.

## Quick start

On the machine that runs openfable (e.g. your agent27.com VPS):

```bash
python3 openfable_remote.py up
```

That command:

1. detects the OS/arch and installs missing tools into `~/.openfable/bin`
   (`ttyd`, `cloudflared`, and `opentunnel` where supported);
2. starts `ttyd` on a loopback port with a generated username/password;
3. starts **Cloudflare Tunnel** (quick tunnel) and, on macOS/Linux,
   **opentunnel.xyz**;
4. prints the public URL(s) and credentials;
5. schedules an automatic shutdown 24 hours later.

Open the printed URL, enter the username/password, and you get the agent
(or a shell — see below).

## Commands

| Command | What it does |
| --- | --- |
| `up` (default) | Install, launch, print link, schedule auto-stop |
| `status` | Show URLs, credentials, PIDs and liveness |
| `link` | Print only the URL(s) and credentials |
| `logs` | Tail the ttyd/cloudflared/opentunnel logs |
| `down` | Stop everything and remove the opentunnel route |
| `install` | Install dependencies only |

## Options for `up`

| Flag | Default | Meaning |
| --- | --- | --- |
| `--port N` | auto (7681) | Local loopback port for ttyd |
| `--hours N` | `24` | Auto-stop after N hours; `0` = never |
| `--provider both\|cloudflared\|opentunnel` | `both` | Tunnel(s) to launch |
| `--shell` | off | Run a shell instead of the agent |
| `--command "..."` | auto | Explicit command to run in the terminal |
| `--name NAME` | random | opentunnel route name |
| `--username NAME` | `openfable` | Basic auth username |
| `--password PASS` | generated | Fixed password |
| `--public-hostname HOST` | – | Public URL for a named Cloudflare tunnel |
| `--foreground` | off | Stay attached instead of detaching |
| `--no-install` | off | Fail instead of downloading tools |
| `--restart` | off | Stop an existing session first |

By default the terminal runs `openfable` if it is on `PATH`, then `opencode`,
and otherwise falls back to your login shell. Use `--shell` to force a shell.

## Named Cloudflare tunnel (recommended for long-lived use)

Quick tunnels (`*.trycloudflare.com`) are fine for a day but are anonymous and
rate-limited. For a stable hostname, create a named tunnel in the Cloudflare
dashboard and export its token plus the public hostname:

```bash
export CF_TUNNEL_TOKEN="eyJhIjoi..."
python3 openfable_remote.py up --provider cloudflared --public-hostname openfable.example.com
```

`cloudflared tunnel run --token` is then used instead of the quick tunnel.

## How opentunnel is installed

On macOS/Linux the script prefers `npm install -g opentunnel` and falls back to
the official installer (`curl -fsSL https://opentunnel.xyz/install | sh`). It
then runs:

```bash
opentunnel route add <port> --name <name>
```

opentunnel has **no Windows build**, so Windows always uses Cloudflare Tunnel.
`down` runs `opentunnel route remove <name>` and `opentunnel down` to clean up
the route and its background service.

## Files

Everything lives under `$OPENFABLE_HOME` (default `~/.openfable`):

```
~/.openfable/bin/             ttyd, cloudflared, opentunnel
~/.openfable/remote/state.json  session state (mode 0600)
~/.openfable/remote/ttyd.log
~/.openfable/remote/cloudflared.log
~/.openfable/remote/opentunnel.log
~/.openfable/remote/watchdog.log
```

`state.json` contains the generated password, so it is written `0600` and the
directory `0700` on POSIX systems.

## Notes / limitations

- `ttyd` ships prebuilt binaries for Linux and Windows; on macOS it is installed
  with Homebrew (`brew install ttyd`).
- Cloudflare quick tunnels are intended for testing and have no uptime SLA. Use
  a named tunnel for anything important.
- The auto-stop uses a detached watchdog process. If you reboot or kill the
  machine, run `down` to clean up the opentunnel route.
