#!/usr/bin/env bun

/**
 * Build Debian (.deb) packages for the OpenFable CLI.
 *
 * Usage:
 *   bun run script/build-deb.ts               # build Linux glibc binaries, then package
 *   bun run script/build-deb.ts --skip-build  # package existing packages/opencode/dist binaries
 *
 * Requires `dpkg-deb` and `gzip` (present on Debian/Ubuntu). Only builds on Linux.
 * Output: packages/opencode/dist/deb/openfable_<version>_{amd64,arm64}.deb + SHA256SUMS
 */

import { $ } from "bun"
import crypto from "node:crypto"
import fs from "node:fs"
import path from "node:path"
import { Script } from "@openfable/script"

const ROOT = path.resolve(import.meta.dir, "..")
const PKG_DIR = path.join(ROOT, "packages/opencode")
const OUT_DIR = path.join(PKG_DIR, "dist/deb")
const SKIP_BUILD = process.argv.includes("--skip-build")
const HELP = process.argv.includes("--help") || process.argv.includes("-h")

const HOMEPAGE = process.env.DEB_HOMEPAGE ?? "https://github.com/ProjectZeroDays/OpenFable-v2"
const MAINTAINER = process.env.DEB_MAINTAINER ?? "OpenFable Contributors <maintainers@openfable.dev>"
const DESCRIPTION = "AI-powered terminal coding assistant"

const TARGETS = [
  { dist: "openfable-linux-x64", arch: "amd64" },
  { dist: "openfable-linux-arm64", arch: "arm64" },
] as const

if (HELP) {
  console.log(`Build Debian packages for the OpenFable CLI.

Usage: bun run script/build-deb.ts [--skip-build]

Outputs .deb files for amd64 and arm64 to packages/opencode/dist/deb/.
Environment:
  DEB_MAINTAINER  Maintainer field (default: ${MAINTAINER})
  DEB_HOMEPAGE    Homepage field (default: ${HOMEPAGE})`)
  process.exit(0)
}

if (process.platform !== "linux") {
  console.error("build-deb.ts must run on Linux (requires dpkg-deb).")
  process.exit(1)
}

const version = Script.version.replace(/[^0-9A-Za-z.+~-]/g, ".")

const md5 = (file: string) => crypto.createHash("md5").update(fs.readFileSync(file)).digest("hex")
const sha256 = (file: string) => crypto.createHash("sha256").update(fs.readFileSync(file)).digest("hex")

function walk(dir: string): string[] {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name)
    return entry.isDirectory() ? walk(full) : [full]
  })
}

if (!SKIP_BUILD) {
  console.log("Building Linux glibc binaries (x64 + arm64)...")
  await $`${process.execPath} run script/build.ts --linux --glibc`.cwd(PKG_DIR)
}

fs.mkdirSync(OUT_DIR, { recursive: true })
const produced: string[] = []

for (const target of TARGETS) {
  const binary = path.join(PKG_DIR, "dist", target.dist, "bin", "openfable")
  if (!fs.existsSync(binary)) {
    console.warn(`skip ${target.arch}: missing ${binary} (run without --skip-build)`)
    continue
  }

  const stage = path.join(OUT_DIR, `openfable_${version}_${target.arch}`)
  fs.rmSync(stage, { recursive: true, force: true })

  const binDir = path.join(stage, "usr/bin")
  const docDir = path.join(stage, "usr/share/doc/openfable")
  const manDir = path.join(stage, "usr/share/man/man1")
  const controlDir = path.join(stage, "DEBIAN")
  for (const dir of [binDir, docDir, manDir, controlDir]) fs.mkdirSync(dir, { recursive: true })

  const installedBinary = path.join(binDir, "openfable")
  fs.copyFileSync(binary, installedBinary)
  fs.chmodSync(installedBinary, 0o755)

  // ---- docs ----
  const licenseFile = path.join(ROOT, "LICENSE")
  const license = fs.existsSync(licenseFile) ? fs.readFileSync(licenseFile, "utf8").trim() : "MIT License"
  fs.writeFileSync(
    path.join(docDir, "copyright"),
    [
      "Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/",
      "Upstream-Name: openfable",
      `Source: ${HOMEPAGE}`,
      "",
      "Files: *",
      "Copyright: OpenFable Contributors",
      "License: MIT",
      ...license.split("\n").map((line) => (line ? ` ${line}` : " .")),
      "",
    ].join("\n"),
  )
  fs.writeFileSync(
    path.join(docDir, "changelog.Debian"),
    `openfable (${version}) unstable; urgency=medium

  * Release ${version}.

 -- ${MAINTAINER}  ${new Date().toUTCString()}
`,
  )
  fs.writeFileSync(
    path.join(manDir, "openfable.1"),
    `.TH OPENFABLE 1 "${new Date().toISOString().slice(0, 10)}" "openfable ${version}" "User Commands"
.SH NAME
openfable \\- ${DESCRIPTION}
.SH SYNOPSIS
.B openfable
[\\fIOPTIONS\\fR] [\\fICOMMAND\\fR]
.SH DESCRIPTION
OpenFable is an AI-powered terminal coding assistant.
.SH SEE ALSO
${HOMEPAGE}
`,
  )

  // Compress docs BEFORE checksums so md5sums match the installed payload.
  await $`gzip -9 -f ${path.join(docDir, "changelog.Debian")} ${path.join(manDir, "openfable.1")}`

  // ---- checksums & size (payload only, excluding DEBIAN/) ----
  const payload = walk(stage)
    .filter((file) => !file.startsWith(controlDir + path.sep))
    .map((file) => path.relative(stage, file).split(path.sep).join("/"))
    .sort()
  fs.writeFileSync(
    path.join(controlDir, "md5sums"),
    payload.map((rel) => `${md5(path.join(stage, rel))}  ${rel}`).join("\n") + "\n",
  )
  const installedSize = Math.ceil(
    payload.reduce((sum, rel) => sum + fs.statSync(path.join(stage, rel)).size, 0) / 1024,
  )

  fs.writeFileSync(
    path.join(controlDir, "control"),
    `Package: openfable
Version: ${version}
Section: devel
Priority: optional
Architecture: ${target.arch}
Maintainer: ${MAINTAINER}
Installed-Size: ${installedSize}
Homepage: ${HOMEPAGE}
Depends: libc6 (>= 2.17), ca-certificates
Recommends: ripgrep
Description: ${DESCRIPTION}
 OpenFable is an AI-powered terminal coding assistant.
`,
  )

  const deb = path.join(OUT_DIR, `openfable_${version}_${target.arch}.deb`)
  await $`dpkg-deb --build --root-owner-group ${stage} ${deb}`
  produced.push(deb)
  console.log(`built ${deb}`)
}

if (!produced.length) {
  console.error("No packages produced (no Linux binaries found).")
  process.exit(1)
}

fs.writeFileSync(
  path.join(OUT_DIR, "SHA256SUMS"),
  produced.map((file) => `${sha256(file)}  ${path.basename(file)}`).join("\n") + "\n",
)

console.log("\nPackages:")
for (const file of produced) console.log(`  ${file}`)
console.log(`  ${path.join(OUT_DIR, "SHA256SUMS")}`)
