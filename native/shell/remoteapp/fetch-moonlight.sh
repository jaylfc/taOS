#!/bin/sh
# fetch-moonlight.sh <folder>: moonlight-common-c at the commit in moonlight.ref, with its submodules.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
ref=$(cat "$here/moonlight.ref")
git init -q "$1"
git -C "$1" fetch -q --depth 1 https://github.com/moonlight-stream/moonlight-common-c.git "$ref"
git -C "$1" checkout -q FETCH_HEAD
[ "$(git -C "$1" rev-parse HEAD)" = "$ref" ]
git -C "$1" submodule update -q --init --recursive --depth 1
