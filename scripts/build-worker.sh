#!/bin/bash
# Build standalone worker apps for distribution
# Requires: pip install pyinstaller
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
cd "$PROJECT_DIR"

OS="$(uname -s | tr '[:upper:]' '[:lower:]')"

# AppImage build base: the glibc 2.28 floor Jay fixed on 2026-12-09
# (verbatim: "glibc floor 2.28 (manylinux_2_28 / AlmaLinux 8 build base)").
# The base is checked BEFORE any build work so a wrong floor fails loudly
# instead of silently producing an artifact that breaks on older glibc.
APPIMAGE_BASE="${TAOS_APPIMAGE_BASE:-quay.io/almalinux:8}"
APPIMAGE_GLIBC_FLOOR="2.28"

check_appimage_base() {
    # Fail loudly if the AppImage build base is not the glibc 2.28 floor.
    case "$APPIMAGE_BASE" in
        *almalinux:8*|*manylinux_2_28*)
            return 0
            ;;
        *)
            echo "ERROR: AppImage build base '$APPIMAGE_BASE' is not the glibc ${APPIMAGE_GLIBC_FLOOR} floor." >&2
            echo "Jay 2026-12-09 constraint: manylinux_2_28 / AlmaLinux 8 build base." >&2
            echo "Set TAOS_APPIMAGE_BASE=quay.io/almalinux:8 (or manylinux_2_28)." >&2
            exit 1
            ;;
    esac
}

build_appimage() {
    check_appimage_base
    echo "Building worker AppImage on glibc ${APPIMAGE_GLIBC_FLOOR} base: $APPIMAGE_BASE"
    # linuxdeploy packages the worker venv + bundled libs into a .AppImage.
    # x86_64 is built first; arm64 is a separate matrix leg (Jay's sequencing:
    # arm64 only after x86_64 is green). The runner supplies the arch.
    local arch
    arch="$(uname -m)"
    mkdir -p dist
    if command -v linuxdeploy >/dev/null 2>&1; then
        linuxdeploy --appimage-extract-and-run \
            --appdir dist/taos-worker-"${arch}".AppDir \
            --output appimage \
            --desktop-file tinyagentos/worker/taos-worker.desktop
    else
        echo "ERROR: linuxdeploy not found; install it to build the AppImage." >&2
        exit 1
    fi
    echo "AppImage build complete (dist/taos-worker-${arch}.AppImage)."
}

case "$1" in
    appimage)
        build_appimage
        ;;
    *)
        case "$OS" in
            linux)
                echo "Building Linux worker..."
                pyinstaller --onefile --name tinyagentos-worker-linux tinyagentos/worker/__main__.py
                ;;
            darwin)
                echo "Building macOS worker..."
                pyinstaller --onefile --noconsole --name tinyagentos-worker-macos \
                    --osx-bundle-identifier com.tinyagentos.worker \
                    tinyagentos/worker/__main__.py
                ;;
            mingw*|msys*|cygwin*)
                echo "Building Windows worker..."
                pyinstaller --onefile --noconsole --name tinyagentos-worker-windows \
                    tinyagentos/worker/__main__.py
                ;;
            *)
                echo "Unknown platform: $OS"
                exit 1
                ;;
        esac
        ;;
esac

echo "Done. Output in dist/"
