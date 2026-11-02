#!/usr/bin/env bash
# Builds the public Linux release: dist/emojify-<version>-linux.tar.gz
# The program ships as sourceless bytecode for each supported Python (3.11-3.14), plus the
# resources, the KWin script, the installer and the user README. Needs the interpreters,
# e.g. `uv python install 3.11 3.12 3.13`.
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
    (cd "$ROOT/emojify" && find . -type f ! -name '*.py' ! -path '*/__pycache__/*' -exec install -Dm644 {} "$dst/{}" \;)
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
install -m644 "$ROOT/LICENSE" "$ROOT/CHANGELOG.md" "$OUT/"
for f in emojify.service org.emojify.Emojify.service emojify.desktop emojify-ydotoold.service 60-emojify-uinput.rules make_icons.py; do
    install -m644 "$ROOT/packaging/$f" "$OUT/packaging/"
done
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
