#!/usr/bin/env bash
# OpenFable Setup Script - One-line installer
# Usage: curl -fsSL https://raw.githubusercontent.com/ProjectZeroDays/OpenFable-v2/main/install.sh | bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "========================================="
echo "  OpenFable Setup Script"
echo "========================================="
echo ""

# Check if bun is installed
if ! command -v bun &> /dev/null; then
    echo "Installing Bun..."
    curl -fsSL https://bun.sh/install | bash
    export PATH="$HOME/.bun/bin:$PATH"
else
    echo "bun already installed"
fi

# Clone or update repo
if [ ! -d ".git" ]; then
    echo "Cloning OpenFable repository..."
    git clone https://github.com/ProjectZeroDays/OpenFable-v2.git .
fi

# Install dependencies
echo "Installing dependencies..."
bun install

# Build OpenFable
echo "Building OpenFable binary..."
bun run --cwd packages/opencode script/build.ts --single 2>/dev/null || echo "Build failed, using source launcher"

# Install openfable binary to ~/.local/bin
mkdir -p ~/.local/bin
if [ -f packages/opencode/dist/openfable-linux-x64/bin/openfable ]; then
    cp packages/opencode/dist/openfable-linux-x64/bin/openfable ~/.local/bin/openfable
elif [ -f packages/opencode/bin/mimo ]; then
    cp packages/opencode/bin/mimo ~/.local/bin/openfable
fi
chmod +x ~/.local/bin/openfable

# Add to PATH
if ! grep -q "~/.local/bin" ~/.bashrc 2>/dev/null; then
    echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc
fi
if [ -f ~/.zshrc ] && ! grep -q "~/.local/bin" ~/.zshrc 2>/dev/null; then
    echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.zshrc
fi

export PATH="$HOME/.local/bin:$PATH"

echo ""
echo "========================================="
echo "  OpenFable Setup Complete!"
echo "========================================="
echo ""
echo "Run: openfable --version"
echo "Run: openfable run 'your prompt'"
echo ""
echo "To setup provider API keys with rotation:"
echo "  python3 setup.py --setup-provider-keys"
echo ""
echo "To check rotation status:"
echo "  python3 setup.py --rotation-status"
echo ""
