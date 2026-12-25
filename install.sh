#!/usr/bin/env sh
set -eu

BASE_URL="${AUTODOCKER_BASE_URL:-https://github.com/chavalasantosh/AutoDocker/releases/latest/download}"
BASE_URL="${BASE_URL%/}"

OS="$(uname -s)"
ARCH="$(uname -m)"

case "${OS}:${ARCH}" in
  Linux:x86_64|Linux:amd64)
    BIN_NAME="autodocker-linux-x86_64"
    ;;
  Darwin:arm64|Darwin:aarch64)
    BIN_NAME="autodocker-macos-arm64"
    ;;
  *)
    echo "Unsupported OS/architecture: ${OS}/${ARCH}" >&2
    exit 1
    ;;
esac

INSTALL_DIR="${AUTODOCKER_INSTALL_DIR:-$HOME/.local/bin}"
DEST_PATH="${INSTALL_DIR}/autodocker"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

mkdir -p "$INSTALL_DIR"

echo "Downloading ${BIN_NAME} from ${BASE_URL} ..."
curl -fsSL "${BASE_URL}/${BIN_NAME}" -o "${TMP_DIR}/${BIN_NAME}"

if curl -fsSL "${BASE_URL}/SHA256SUMS.txt" -o "${TMP_DIR}/SHA256SUMS.txt" 2>/dev/null; then
  EXPECTED="$(grep -F "${BIN_NAME}" "${TMP_DIR}/SHA256SUMS.txt" | awk '{print $1}' | head -n 1 || true)"
  if [ -n "$EXPECTED" ]; then
    if command -v sha256sum >/dev/null 2>&1; then
      ACTUAL="$(sha256sum "${TMP_DIR}/${BIN_NAME}" | awk '{print $1}')"
    elif command -v shasum >/dev/null 2>&1; then
      ACTUAL="$(shasum -a 256 "${TMP_DIR}/${BIN_NAME}" | awk '{print $1}')"
    else
      ACTUAL=""
    fi
    if [ -n "$ACTUAL" ] && [ "$ACTUAL" != "$EXPECTED" ]; then
      echo "SHA256 verification failed! Expected ${EXPECTED}, got ${ACTUAL}" >&2
      exit 1
    fi
    [ -n "$ACTUAL" ] && echo "SHA256 verified (${ACTUAL})."
  fi
fi

chmod +x "${TMP_DIR}/${BIN_NAME}"
mv "${TMP_DIR}/${BIN_NAME}" "$DEST_PATH"

echo ""
echo "Installed AutoDocker to: ${DEST_PATH}"
case ":${PATH}:" in
  *":${INSTALL_DIR}:"*) ;;
  *) echo "Add to PATH: export PATH=\"${INSTALL_DIR}:\$PATH\"" ;;
esac
echo "Run 'autodocker .' inside any project folder."
