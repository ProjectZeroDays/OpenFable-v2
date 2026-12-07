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

const rl = readline.createInterface({ input: process.stdin, output: process.stdout });

function log(msg) {
  console.log(msg);
}

function error(msg) {
  console.error(msg);
  process.exit(1);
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
  // Strip comments for JSON parsing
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

async function installOpenFable() {
  log("Installing OpenFable CLI globally...");
  try {
    execSync("npm install -g @openfable/cli", { stdio: "inherit" });
    log("OpenFable installed via npm.");
  } catch (e) {
    log("npm install failed, trying bun...");
    try {
      execSync("bun install -g @openfable/cli", { stdio: "inherit" });
      log("OpenFable installed via bun.");
    } catch (e2) {
      error("Failed to install OpenFable. Make sure npm or bun is installed.");
    }
  }

  // Ensure openfable is on PATH
  const binPath = path.join(LOCAL_BIN, BIN_NAME);
  ensureDir(LOCAL_BIN);

  // Add PATH to shell rc if not present
  const shellRc = path.join(HOME, process.platform === "win32" ? ".bashrc" : ".bashrc");
  const pathExport = `export PATH="${LOCAL_BIN}:$PATH"`;
  if (fs.existsSync(shellRc)) {
    let content = fs.readFileSync(shellRc, "utf8");
    if (!content.includes(LOCAL_BIN)) {
      content += `\n# OpenFable\n${pathExport}\n`;
      fs.writeFileSync(shellRc, content);
    }
  } else {
    fs.writeFileSync(shellRc, `${pathExport}\n`);
  }

  log(`OpenFable binary expected at: ${binPath}`);
  log(`Added ${LOCAL_BIN} to PATH in ${shellRc}`);
}

async function setupNumesProvider() {
  log("\nSetting up numes.ai provider...");
  const apiKey = await question("Enter your numes.ai API key: ");
  if (!apiKey) {
    log("Skipping numes.ai setup (no API key provided).");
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
  log("\nYou can now run: openfable");
  log("To select numes.ai: openfable providers login --provider numes");
  rl.close();
}

async function main() {
  log("=== OpenFable Installer ===\n");
  await installOpenFable();
  await setupNumesProvider();
}

main().catch((e) => {
  error(e.message);
});
