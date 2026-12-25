// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

Item {
    objectName: "elementGrid"
    property bool ready: false
    property var context: null
    implicitHeight: 0
    visible: false
}
