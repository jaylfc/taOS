#!/bin/sh
# E0-1 spike: run the Qt Quick 3D agent-driving harness.
DIR="$(cd "$(dirname "$0")" && pwd)"
qmlscene "$DIR/harness.qml"
