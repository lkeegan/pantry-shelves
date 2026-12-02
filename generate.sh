#!/usr/bin/env bash
set -euo pipefail

project_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
entrypoint=generate.py
if [[ "${1:-}" == "--animation-data" ]]; then
    shift
    entrypoint=animation_data.py
else
    for command in inkscape pdfunite; do
        if ! command -v "$command" >/dev/null; then
            printf '%s is required for printable PDF export.\n' "$command" >&2
            exit 1
        fi
    done
fi

if [[ -n "${FREECAD_APPIMAGE:-}" && -n "${FREECAD_BUNDLE:-}" ]]; then
    printf 'Set only one of FREECAD_APPIMAGE and FREECAD_BUNDLE.\n' >&2
    exit 1
fi
if [[ -n "${FREECAD_APPIMAGE:-}" ]]; then
    pantry_bundle_temp="$(mktemp -d)"
    trap 'rm -rf -- "$pantry_bundle_temp"' EXIT
    appimage="$(realpath -- "$FREECAD_APPIMAGE")"
    (cd -- "$pantry_bundle_temp" && "$appimage" --appimage-extract >/dev/null)
    FREECAD_BUNDLE="$pantry_bundle_temp/squashfs-root/usr"
fi

if [[ -n "${FREECAD_BUNDLE:-}" ]]; then
    bundle="$(realpath -- "$FREECAD_BUNDLE")"
    export PYTHONHOME="$bundle"
    export PYTHONPATH="$bundle/lib${PYTHONPATH:+:$PYTHONPATH}"
    python="$bundle/bin/python"
else
    python="${FREECAD_PYTHON:-python3}"
fi

if ! "$python" -c 'import FreeCAD, Part, Import, TechDraw'; then
    printf 'Use a FreeCAD-enabled Python or set FREECAD_APPIMAGE or FREECAD_BUNDLE.\n' >&2
    exit 1
fi
"$python" "$project_dir/pantry/$entrypoint" "$@"
