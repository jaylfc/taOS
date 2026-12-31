// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// No browser engine: said plainly, with the fix.
Rectangle {
    id: root
    property var web: null
    objectName: "noBrowserBanner"
    implicitHeight: bannerText.implicitHeight + 20
    radius: Look.radiusControl
    color: Look.tint(Look.warning, 0.12)
    border.width: 1; border.color: Look.tint(Look.warning, 0.32)
    Accessible.role: Accessible.AlertMessage
    Accessible.name: bannerText.text
    TaosText {
        id: bannerText
        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 12 }
        text: root.web && root.web.browserText !== "" ? root.web.browserText : qsTr("No browser engine installed. Web apps need Chromium.")
        wrapMode: Text.Wrap
        font.pixelSize: Look.small
    }
}
