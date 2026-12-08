#!/bin/sh
# E0-1 spike: run the Godot agent-driving harness headless.
DIR="$(cd "$(dirname "$0")" && pwd)"
godot --headless -s "$DIR/harness.gd"
