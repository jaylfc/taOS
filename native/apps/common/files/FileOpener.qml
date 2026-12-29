// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick

// Opening files the reader does not take. Not built yet: the Files page does not use it while `ready` is false (FilesTab.qml says what a part gets).
Item {
    readonly property bool ready: false
    property var engine
    property var context
    property bool narrow: false
    property bool active: false
    property var entry
    readonly property bool shown: false
    function handles(e) { return false }
    function open(e) {}
}
