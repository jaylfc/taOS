// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// The shared text, for words that wrap and that a screen reader reads by themselves.
TaosText {
    wrapMode: Text.Wrap
    Accessible.ignored: false
}
