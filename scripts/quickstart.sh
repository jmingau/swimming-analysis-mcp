#!/bin/bash
# Quick start script for new setup

set -e

echo "🏊 Swimming Analysis MCP - Quick Start"
echo ""

# Check UV installation
if ! command -v uv &> /dev/null; then
    echo "❌ UV is not installed"
    echo "Please install UV first:"
    echo "  curl -LsSf https://astral.sh/uv/install.sh | sh"
    exit 1
fi

echo "✓ UV is installed"

# Setup project
echo ""
echo "Setting up project..."
make setup

# Install dependencies
echo ""
echo "Installing dependencies..."
make dev

# Initialize database
echo ""
echo "Initializing database..."
make init-db

echo ""
echo "✅ Setup complete!"
echo ""
echo "Next steps:"
echo "  1. Review configuration files:"
echo "     - .env"
echo "     - conf/db.yaml"
echo "  2. Run tests: make test"
echo "  3. Start developing! 🚀"