// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Style 1.0

// Page 0: the branded welcome (msg 10125 item 2). The taOS brand mark, one
// line of what taOS is, and a single primary action. Nothing to configure here.
Item {
    id: page
    signal started()
    // The window is narrow (phone width): compaction lives here, not in the pages.
    readonly property bool narrowMode: parent ? parent.width < 640 : false

    ColumnLayout {
        anchors { fill: parent; margins: page.narrowMode ? 20 : 28 }
        spacing: page.narrowMode ? 14 : 18

        Item { Layout.fillHeight: true }

        // The brand badge, drawn (no bitmap asset). The test finds it by name.
        TaosMark {
            id: welcomeWordmark
            objectName: "welcomeWordmark"
            Layout.alignment: Qt.AlignHCenter
            size: page.narrowMode ? 84 : 110
        }

        Txt {
            Layout.alignment: Qt.AlignHCenter
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            text: qsTr("Your AI, your hardware, your data. taOS runs your agents on machines you own.")
            color: TaosStyle.textSecondary
            font.pixelSize: page.narrowMode ? TaosStyle.smallSize : TaosStyle.bodySize
            wrapMode: Text.Wrap
            maximumLineCount: 2
        }

        Item { Layout.fillHeight: true }

        Btn {
            Layout.alignment: Qt.AlignHCenter
            text: qsTr("Get started")
            onClicked: page.started()
            Accessible.name: qsTr("Get started")
        }

        Item { Layout.fillHeight: page.narrowMode ? 0.5 : 1 }
    }
}
