#!/usr/bin/env bash
# Set up the toolchain Retro's tests run on, then print the commands that use it.
#
#   bash setup_env.sh
#
# Creates a virtual environment (default ~/.cache/retro-app/venv, override with RETRO_VENV) with
# genlayer-test 0.29.2, pytest and cloudpickle (the tests check that every non-deterministic
# block pickles, as GenVM requires), and makes sure the GenVM v0.2.16 release, which holds the
# runner the contract pins (py-genlayer:1jb45aa8...), is in ~/.cache/gltest-direct/. The release
# is downloaded once (about 217 MB) from the genvm GitHub releases and checked against its sha256.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="${RETRO_VENV:-$HOME/.cache/retro-app/venv}"
CACHE="$HOME/.cache/gltest-direct"
TARBALL="$CACHE/genvm-universal-v0.2.16.tar.xz"
TARBALL_SHA256="4f0b358ec98ec148be9b95cdfb0f0e1a6cbe64da0194fdfac3fffc6f5d1d93e2"

[ -x "$VENV/bin/python" ] || python3 -m venv "$VENV"
"$VENV/bin/pip" install -q "genlayer-test==0.29.2" "pytest==9.2.0" "cloudpickle==3.1.3"
"$VENV/bin/python" -c "import gltest.direct, pytest, cloudpickle" \
  || { echo "genlayer-test did not import in $VENV" >&2; exit 1; }

mkdir -p "$CACHE"
if [ ! -f "$TARBALL" ]; then
  curl -fL --retry 3 -o "$TARBALL.part" \
    "https://github.com/genlayerlabs/genvm/releases/download/v0.2.16/genvm-universal.tar.xz"
  mv "$TARBALL.part" "$TARBALL"
fi
echo "$TARBALL_SHA256  $TARBALL" | sha256sum -c --quiet \
  || { echo "unexpected sha256 for $TARBALL" >&2; exit 1; }

echo "Toolchain ready: $VENV/bin/python"
echo "Run the tests:   cd $HERE && $VENV/bin/python -m pytest"
echo "Verify:          cd $HERE && RETRO_PY=$VENV/bin/python python3 -I verify.py"
