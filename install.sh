#!/bin/sh
# Copies the two tools to ~/.local/bin. Needs no sudo and never overwrites existing files.
set -eu
cd "$(dirname "$0")"
for f in "$HOME/.local/bin/hands" "$HOME/.local/bin/hands-desktop"; do
    if [ -e "$f" ]; then echo "already exists, nothing changed: $f" >&2; exit 1; fi
done
mkdir -p "$HOME/.local/bin"
install -m 755 bin/hands bin/hands-desktop "$HOME/.local/bin/"
echo "Done. Try: hands --help"
