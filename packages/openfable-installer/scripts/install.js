#!/usr/bin/env node
"use strict";

const { execSync, spawnSync } = require("child_process");
const fs = require("fs");
const path = require("path");
const os = require("os");
const readline = require("readline");

const HOME = os.homedir();
const OPENFABLE_DIR = path.join(HOME, ".openfable");
const CONFIG_FILE = path.join(OPENFABLE_DIR, "openfable.jsonc");
const ENV_FILE = path.join(HOME, ".env");
const BIN_NAME = process.platform === "win32" ? "openfable.exe" : "openfable";
const LOCAL_BIN = path.join(HOME, ".local", "bin");
const REPO_ROOT = path.resolve(__dirname, "../..");

const rl = readline.createInterface({ input: process.stdin, output: process.stdout });

function log(msg) {
  console.log(msg);
}

function warn(msg) {
  console.warn("[warn] " + msg);
}

function question(prompt) {
  return new Promise((resolve) => rl.question(prompt, resolve));
}

function ensureDir(dir) {
  fs.mkdirSync(dir, { recursive: true });
}

function readConfig() {
  if (!fs.existsSync(CONFIG_FILE)) return { provider: {} };
  const content = fs.readFileSync(CONFIG_FILE, "utf8");
  const stripped = content.replace(/\/\/.*/g, "").replace(/\/\*[\s\S]*?\*\//g, "");
  try {
    return JSON.parse(stripped);
  } catch {
    return { provider: {} };
  }
}

function writeConfig(config) {
  ensureDir(OPENFABLE_DIR);
  fs.writeFileSync(CONFIG_FILE, JSON.stringify(config, null, 2) + "\n");
}

function appendEnv(key, value) {
  let content = "";
  if (fs.existsSync(ENV_FILE)) {
    content = fs.readFileSync(ENV_FILE, "utf8");
  }
  const lines = content.split("\n");
  const keyLine = lines.find((l) => l.startsWith(`${key}=`));
  if (keyLine) {
    content = content.replace(keyLine, `${key}=${value}`);
  } else {
    content = (content.endsWith("\n") ? content : content + "\n") + `${key}=${value}\n`;
  }
  fs.writeFileSync(ENV_FILE, content);
}

function addToPathRc() {
  ensureDir(LOCAL_BIN);
  const shellRc = path.join(HOME, ".bashrc");
  const pathExport = `export PATH="${LOCAL_BIN}:$PATH"`;
  let content = "";
  if (fs.existsSync(shellRc)) {
    content = fs.readFileSync(shellRc, "utf8");
  }
  if (!content.includes(LOCAL_BIN)) {
    content += (content.endsWith("\n") ? "" : "\n") + `# OpenFable\n${pathExport}\n`;
    fs.writeFileSync(shellRc, content);
    log(`Added ${LOCAL_BIN} to PATH in ${shellRc}`);
  }
}

function copyLocalBinary() {
  // Prefer a prebuilt dist binary, fall back to the repo's bin wrapper.
  const candidates = [
    path.join(REPO_ROOT, "packages/opencode/dist/openfable-linux-x64/bin/openfable"),
    path.join(REPO_ROOT, "packages/opencode/dist/openfable-linux-arm64/bin/openfable"),
    path.join(REPO_ROOT, "packages/opencode/bin/mimo"),
  ];
  const target = path.join(LOCAL_BIN, BIN_NAME);
  ensureDir(LOCAL_BIN);
  for (const src of candidates) {
    if (fs.existsSync(src)) {
      fs.copyFileSync(src, target);
      fs.chmodSync(target, 0o755);
      log(`Installed openfable binary: ${target} <- ${src}`);
      return target;
    }
  }
  log("No local openfable binary found; run setup.py or build first.");
  return null;
}

async function installOpenFable() {
  log("Installing OpenFable CLI globally...");
  let installed = false;

  // Try npm global install (may 404 if not published); never hard-fail.
  try {
    execSync("npm install -g @openfable/cli", { stdio: "pipe" });
    log("OpenFable installed via npm.");
    installed = true;
  } catch (e) {
    warn("npm install -g @openfable/cli not available (not published or no network).");
  }

  // Always try to place a usable local binary so `openfable` works immediately.
  const bin = copyLocalBinary();
  if (bin) installed = true;

  addToPathRc();

  if (!installed) {
    warn("Could not install openfable automatically. Build it first: cd packages/opencode && bun run build");
  } else {
    log("OpenFable CLI ready. Open a new shell and run: openfable");
  }
}

async function setupNumesProvider() {
  log("\nSetting up numes.ai provider...");
  const apiKey = await question("Enter your numes.ai API key (or press Enter to skip): ");
  if (!apiKey) {
    log("Skipping numes.ai setup.");
    rl.close();
    return;
  }

  const config = readConfig();
  config.provider = config.provider || {};

  config.provider.numes = {
    name: "Numes AI",
    api: "https://api.numes.ai/api/v1",
    env: ["NUMES_API_KEY"],
    options: {
      apiKey,
      baseURL: "https://api.numes.ai/api/v1",
    },
    models: {
      "uniboshi/kimi-k3-abliterated-v1:free": {
        id: "uniboshi/kimi-k3-abliterated-v1:free",
        name: "Numes Kimi K3 Abliterated (free)",
      },
    },
  };

  writeConfig(config);
  appendEnv("NUMES_API_KEY", apiKey);

  log("numes.ai provider configured in openfable.jsonc");
  log("NUMES_API_KEY added to ~/.env");
  log("You can now run: openfable");
  log("To select numes.ai: openfable providers login --provider numes");
  rl.close();
}

async function main() {
  log("=== OpenFable Installer ===\n");
  await installOpenFable();
  await setupNumesProvider();
}

main().catch((e) => {
  warn(e.message);
  rl.close();
});
