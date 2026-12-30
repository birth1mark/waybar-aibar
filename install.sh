#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="${HOME}/.local/bin"
CFG_DIR="${XDG_CONFIG_HOME:-${HOME}/.config}/waybar-aibar"
WAYBAR_ICONS_DIR="${XDG_CONFIG_HOME:-${HOME}/.config}/waybar/icons"

mkdir -p "${BIN_DIR}" "${CFG_DIR}" "${WAYBAR_ICONS_DIR}"

cat > "${BIN_DIR}/waybar-aibar" <<EOF
#!/usr/bin/env bash
PYTHONPATH="${REPO_DIR}/src\${PYTHONPATH:+:\${PYTHONPATH}}" exec python3 -m waybar_aibar.cli "\$@"
EOF
chmod +x "${BIN_DIR}/waybar-aibar"

cp "${REPO_DIR}/icons/"*.svg "${WAYBAR_ICONS_DIR}/"

if [[ ! -f "${CFG_DIR}/config.toml" ]]; then
    cp "${REPO_DIR}/config.example.toml" "${CFG_DIR}/config.toml"
    echo "Created ${CFG_DIR}/config.toml"
else
    echo "Kept existing ${CFG_DIR}/config.toml"
fi

echo "Installed executable: ${BIN_DIR}/waybar-aibar"
echo "Installed icons:      ${WAYBAR_ICONS_DIR}"
echo ""
echo "Generate Waybar config and CSS snippets with:"
echo "  waybar-aibar --print-waybar-snippet"
