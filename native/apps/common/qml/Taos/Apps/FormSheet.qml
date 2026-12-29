// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// A box over the window that holds a form: centred when wide, from the bottom when
// narrow. Escape and a press outside close it, unless `busy`.
C.Popup {
    id: root
    default property alias content: column.data
    property string title: ""
    property real boxWidth: 480
    property bool busy: false
    property string boxName: "sheetBox"    // the box's objectName
    readonly property bool compactLayout: parent ? Look.isCompact(parent.width) : false

    parent: C.Overlay.overlay
    modal: true
    dim: true
    focus: true
    padding: 0
    closePolicy: C.Popup.NoAutoClose
    width: parent ? parent.width : 0
    height: parent ? parent.height : 0
    C.Overlay.modal: Rectangle { color: Look.scrim }
    background: null
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Look.base; easing.type: Look.ease } }

    onOpened: contentItem.forceActiveFocus()

    function dismiss() {
        if (!busy)
            close()
    }

    contentItem: FocusScope {
        Accessible.role: Accessible.Dialog
        Accessible.name: root.title
        Keys.onEscapePressed: root.dismiss()
        // a press outside the box closes it; one on the box, beside its controls, does nothing
        MouseArea {
            anchors.fill: parent
            onClicked: (mouse) => {
                if (!box.contains(mapToItem(box, mouse.x, mouse.y)))
                    root.dismiss()
            }
        }
        Rectangle {
            id: box
            objectName: root.boxName
            width: root.compactLayout ? parent.width : Math.min(root.boxWidth, parent.width - 2 * Look.space5)
            height: Math.min(column.implicitHeight + 2 * pad, parent.height - 2 * Look.space4)
            readonly property int pad: root.compactLayout ? Look.space4 : Look.space5
            x: Math.round((parent.width - width) / 2)
            y: root.compactLayout ? parent.height - height : Math.round((parent.height - height) / 2)
            radius: Look.radiusAsk
            color: Look.surface
            border.width: 1
            border.color: Look.hairline
            Flickable {
                anchors.fill: parent
                anchors.margins: parent.pad
                contentHeight: column.implicitHeight
                boundsBehavior: Flickable.StopAtBounds
                clip: true
                ColumnLayout {
                    id: column
                    width: parent.width
                    spacing: Look.space4
                }
            }
        }
    }
}
