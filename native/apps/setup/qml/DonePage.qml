// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Style 1.0

// Page 4: done. The machine is set up; the controller is enabled and the desktop
// takes over (the design's step 4).
Item {
    id: page
    signal finished()
    property string statusText

    ColumnLayout {
        anchors { fill: parent; margins: 28 }
        spacing: 18

        Rectangle {
            width: 56; height: 56; radius: 28
            color: TaosStyle.ok
            Txt {
                anchors.centerIn: parent
                text: "\u2713"
                color: TaosStyle.ground
                font.pixelSize: 28
            }
        }
        Txt {
            text: qsTr("This machine is set up")
            font.pixelSize: TaosStyle.titleSize
            font.weight: Font.DemiBold
        }
        Txt {
            Layout.fillWidth: true
            text: page.statusText.length > 0 ? page.statusText : qsTr("The controller is running. You can close this window and start using taOS.")
            color: TaosStyle.textSecondary
            font.pixelSize: TaosStyle.smallSize
            wrapMode: Text.Wrap
        }

        Item { Layout.fillHeight: true }

        RowLayout {
            Layout.fillWidth: true
            Item { Layout.fillWidth: true }
            C.Button {
                text: qsTr("Start using taOS")
                highlighted: true
                onClicked: page.finished()
                Accessible.name: qsTr("Start using taOS")
            }
        }
    }
}