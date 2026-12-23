#!/usr/bin/env bash
# Builds the public Linux release: dist/emojify-<version>-linux.tar.gz
# The program ships as sourceless bytecode for each supported Python (3.11-3.14), used when the
# system has PySide6, plus a self-contained build (Python + Qt, PyInstaller) for when it doesn't,
# the emoji font, prerendered icons, the KWin script, the installer and the user README.
# Needs the interpreters (e.g. `uv python install 3.11 3.12 3.13`) and, from CI:
#   BUNDLE=<PyInstaller onedir folder>  FONT=<NotoColorEmoji.ttf>
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION=$(python3 -c "import sys; sys.path.insert(0, '$ROOT'); import emojify; print(emojify.__version__)")
NAME="emojify-$VERSION-linux"
OUT="$ROOT/dist/$NAME"
PYTHONS=(3.11 3.12 3.13 3.14)

rm -rf "$OUT" "$ROOT/dist/$NAME.tar.gz"
mkdir -p "$OUT/build" "$OUT/packaging"

for v in "${PYTHONS[@]}"; do
    py=$(command -v "python$v" || uv python find "$v")
    tag="py${v/./}"
    dst="$OUT/build/$tag/emojify"
    mkdir -p "$dst"
    # Copy everything but the sources and caches, then compile each module in place (sourceless).
    (cd "$ROOT/emojify" && find . -type f ! -name '*.py' ! -path '*/__pycache__/*' ! -path './resources/fonts/*' \
        -exec install -Dm644 {} "$dst/{}" \;)
    "$py" - "$ROOT/emojify" "$dst" <<'EOF'
import pathlib, py_compile, sys
src, dst = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
for f in src.rglob("*.py"):
    if "__pycache__" in f.parts:
        continue
    out = dst / f.relative_to(src).with_suffix(".pyc")
    out.parent.mkdir(parents=True, exist_ok=True)
    py_compile.compile(str(f), cfile=str(out), dfile=f"emojify/{f.relative_to(src)}", doraise=True,
                       optimize=1, invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
print(sys.version.split()[0], "ok")
EOF
done

install -m755 "$ROOT/install.sh" "$ROOT/uninstall.sh" "$OUT/"
install -m644 "$ROOT/LICENSE" "$ROOT/THIRD-PARTY-NOTICES.md" "$ROOT/CHANGELOG.md" "$OUT/"
for f in emojify.service org.emojify.Emojify.service emojify.desktop emojify-launcher.sh 70-emojify-input.rules; do
    install -m644 "$ROOT/packaging/$f" "$OUT/packaging/"
done
# Icons rendered here, so installing doesn't need PySide6.
QT_QPA_PLATFORM=offscreen "${ICON_PYTHON:-python3}" "$ROOT/packaging/make_icons.py" \
    "$ROOT/emojify/resources/emojify.png" "$OUT/icons/hicolor"
if [[ -n "${BUNDLE:-}" ]]; then
    cp -a "$BUNDLE" "$OUT/bundle"
else
    echo "warning: no BUNDLE: this release only works with the system's Python and PySide6" >&2
fi
if [[ -n "${FONT:-}" ]]; then
    mkdir -p "$OUT/fonts"  # under its own family name: see tools/rename_font.py
    py=$( [[ -x "$ROOT/build/venv/bin/python" ]] && echo "$ROOT/build/venv/bin/python" || echo python3)
    "$py" "$ROOT/tools/rename_font.py" "$FONT" "$OUT/fonts/EmojifyColorEmoji.ttf"
    chmod 644 "$OUT/fonts/EmojifyColorEmoji.ttf"
fi
# User README: everything except the developer section.
python3 - "$ROOT/README.md" "$OUT/README.md" <<'EOF'
import re, sys
text = open(sys.argv[1], encoding="utf-8").read()
text = re.sub(r"\n## Desarrollo\n.*?(?=\n## )", "\n", text, flags=re.S)
text = re.sub(r"\n#### Opción B: paquete \(PKGBUILD\)\n.*?(?=\n## )", "\n", text, flags=re.S)
text = text.replace("#### Opción A: script de usuario (recomendado para probar)\n", "")
open(sys.argv[2], "w", encoding="utf-8").write(text)
EOF

tar -C "$ROOT/dist" -czf "$ROOT/dist/$NAME.tar.gz" "$NAME"
(cd "$ROOT/dist" && sha256sum "$NAME.tar.gz" > "$NAME.tar.gz.sha256")
echo "dist/$NAME.tar.gz"
