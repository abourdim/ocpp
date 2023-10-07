#!/bin/bash
# OCPP Charge Lab v8.2.0 Launcher
echo ""
echo "  ============================================="
echo "  ⚡ OCPP Charge Lab v8.2.0"
echo "  ============================================="
echo ""
echo "  Opening in your default browser..."
echo ""
DIR="$(cd "$(dirname "$0")" && pwd)"
xdg-open "$DIR/index.html" 2>/dev/null || \
sensible-browser "$DIR/index.html" 2>/dev/null || \
firefox "$DIR/index.html" 2>/dev/null || \
google-chrome "$DIR/index.html" 2>/dev/null || \
echo "  Could not detect browser. Please open manually:"
echo "  $DIR/index.html"
echo ""
