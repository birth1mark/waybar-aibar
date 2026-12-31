#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="${HOME}/.local/bin"

mkdir -p "${BIN_DIR}"

cat > "${BIN_DIR}/waybar-aibar" <<EOF
#!/usr/bin/env bash
PYTHONPATH="${REPO_DIR}/src\${PYTHONPATH:+:\${PYTHONPATH}}" exec python3 -P -m waybar_aibar.cli "\$@"
EOF
chmod +x "${BIN_DIR}/waybar-aibar"

echo "Installed executable: ${BIN_DIR}/waybar-aibar"
"${BIN_DIR}/waybar-aibar" --init
echo ""
echo "Generate Waybar config and CSS snippets with:"
echo "  waybar-aibar --print-waybar-snippet"
