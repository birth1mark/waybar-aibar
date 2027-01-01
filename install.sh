#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="${XDG_BIN_HOME:-${HOME}/.local/bin}"

if ! python3 -I -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
  echo "waybar-aibar requires python3 >= 3.11" >&2
  exit 1
fi

mkdir -p "${BIN_DIR}"
TARGET="${BIN_DIR}/waybar-aibar"
if [[ -d "${TARGET}" ]]; then
  echo "Refusing to install: ${TARGET} is a directory" >&2
  exit 1
fi
EXISTED=0
if [[ -e "${TARGET}" || -L "${TARGET}" ]]; then
  EXISTED=1
fi

printf -v QUOTED_SRC '%q' "${REPO_DIR}/src"
TMP_WRAPPER="$(mktemp "${BIN_DIR}/.waybar-aibar.XXXXXX")"
trap 'rm -f "${TMP_WRAPPER}"' EXIT
cat > "${TMP_WRAPPER}" <<EOF
#!/usr/bin/env bash
PYTHONPATH=${QUOTED_SRC}\${PYTHONPATH:+:\${PYTHONPATH}} exec python3 -P -m waybar_aibar.cli "\$@"
EOF
chmod 755 "${TMP_WRAPPER}"
# Replaces an old symlink itself instead of writing through to its target.
mv -f "${TMP_WRAPPER}" "${TARGET}"

echo "Installed executable: ${TARGET}"
if ! "${TARGET}" --init; then
  if [[ "${EXISTED}" -eq 0 ]]; then
    rm -f "${TARGET}"
  fi
  echo "Initialization failed" >&2
  exit 1
fi
echo ""
echo "Generate Waybar config and CSS snippets with:"
echo "  waybar-aibar --print-waybar-snippet"
