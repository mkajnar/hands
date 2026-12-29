#!/bin/sh
# Copies Hands to ~/.local/share/hands and links the two commands to ~/.local/bin.
# Needs no sudo and never overwrites existing files.
set -eu
cd "$(dirname "$0")"
app="$HOME/.local/share/hands"
for f in "$app" "$HOME/.local/bin/hands" "$HOME/.local/bin/hands-desktop"; do
    if [ -e "$f" ] || [ -L "$f" ]; then echo "already exists, nothing changed: $f" >&2; exit 1; fi
done
mkdir -p "$app/bin" "$app/hands/ubuntu" "$HOME/.local/bin"
install -m 755 bin/hands bin/hands-desktop "$app/bin/"
install -m 644 hands/*.py "$app/hands/"
install -m 644 hands/ubuntu/*.py "$app/hands/ubuntu/"
ln -s ../share/hands/bin/hands ../share/hands/bin/hands-desktop "$HOME/.local/bin/"
echo "Done. Try: hands --help"
