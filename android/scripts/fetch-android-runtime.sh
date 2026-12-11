#!/usr/bin/env bash
# Bundles Freehand-Mobile's Python engine and Alpine aarch64 minirootfs into
# android/app/src/main/assets/ so the APK is self-contained on first launch.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
ASSETS_DIR="$ROOT_DIR/android/app/src/main/assets"
JNILIBS_DIR="$ROOT_DIR/android/app/src/main/jniLibs/arm64-v8a"
ALPINE_VERSION="${ALPINE_VERSION:-3.21.2}"
ALPINE_URL="https://dl-cdn.alpinelinux.org/alpine/v3.21/releases/aarch64/alpine-minirootfs-${ALPINE_VERSION}-aarch64.tar.gz"

mkdir -p "$ASSETS_DIR" "$JNILIBS_DIR"

echo "==> Packaging src/freehand into assets/python_src.zip"
python3 - "$ROOT_DIR/src" "$ASSETS_DIR/python_src.zip" << 'EOF'
import pathlib, sys, zipfile
src_dir = pathlib.Path(sys.argv[1])
out_zip = pathlib.Path(sys.argv[2])
with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
    for p in sorted(src_dir.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            zf.write(p, arcname=str(p.relative_to(src_dir)))
print(f"Wrote {out_zip} ({out_zip.stat().st_size:,} bytes)")
EOF

ROOTFS_OUT="$ASSETS_DIR/alpine-rootfs-aarch64.tgz"
if [ ! -f "$ROOTFS_OUT" ] && [ "${SKIP_ROOTFS_DOWNLOAD:-0}" != "1" ]; then
  echo "==> Downloading Alpine minirootfs (${ALPINE_VERSION} aarch64)"
  curl -fsSL "$ALPINE_URL" -o "$ROOTFS_OUT"
  ls -lh "$ROOTFS_OUT"
fi

echo "==> Android assets ready in $ASSETS_DIR"
echo "    Note: Place your compiled ARM64 libpython3.so and libproot.so in $JNILIBS_DIR before release signing."
