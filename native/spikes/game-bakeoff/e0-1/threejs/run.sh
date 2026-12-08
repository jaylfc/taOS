#!/bin/sh
# E0-1 spike: run the three.js agent-driving harness.
# Throws away nothing persistent; reads/writes only scene.json in this dir.
DIR="$(cd "$(dirname "$0")" && pwd)"
node "$DIR/harness.js" "$DIR/scene.json"
