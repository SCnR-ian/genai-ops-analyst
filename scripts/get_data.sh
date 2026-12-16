#!/usr/bin/env bash
# Download the Northwind SQLite database (MIT licence, github.com/jpwhite3/northwind-SQLite3), pinned commit.
set -euo pipefail
mkdir -p data
if [ ! -f data/northwind.db ]; then
  tmp=$(mktemp -d)
  git clone -q https://github.com/jpwhite3/northwind-SQLite3.git "$tmp/nw"
  git -C "$tmp/nw" checkout -q 4f56e7f5906dfd23b25244c5bfe8fb5da6402efd
  cp "$tmp/nw/dist/northwind.db" data/northwind.db
fi
echo "data/northwind.db ready"
