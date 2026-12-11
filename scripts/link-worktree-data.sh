#!/bin/sh
set -eu

checkout=$(git rev-parse --show-toplevel)
common_dir=$(git rev-parse --path-format=absolute --git-common-dir)
primary_checkout=$(dirname "$common_dir")
[ "$checkout" != "$primary_checkout" ] || exit 0

for name in templates output; do
    target="$primary_checkout/$name"
    link="$checkout/$name"
    if [ -e "$link" ] || [ -L "$link" ]; then
        if [ ! -L "$link" ] || [ "$(readlink "$link")" != "$target" ]; then
            printf 'Keeping existing path: %s\n' "$link" >&2
        fi
        continue
    fi
    mkdir -p "$target"
    ln -s "$target" "$link"
done
