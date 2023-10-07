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
open "$DIR/index.html" 2>/dev/null || xdg-open "$DIR/index.html" 2>/dev/null
echo "  If the browser didn't open, manually open:"
echo "  $DIR/index.html"
echo ""
