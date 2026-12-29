// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// A segmented control: a few exclusive choices in one pill. `model` is a list of {id, text, glyph?}; the current
// choice is `currentId`. Left and Right move between choices, Space and Return choose.
// `pill` is the new look: fully round on the quiet control fill, the choice on the window ground. `fill` shares the
// control's width equally and wraps long words (narrow windows). `held` leaves `currentId` to its binding: the owner
// hears `activated` and the choice moves when what is stored does, so a refused save never shows.
FocusScope {
    id: root
    property var model: []
    property string currentId: ""
    property string accessibleName: ""
    property bool pill: false
    property bool fill: false
    property bool held: false
    readonly property int inset: pill ? 3 : 2
    signal activated(string id)
    implicitHeight: pill ? (fill ? Look.minHit : 36) : 32
    implicitWidth: row.implicitWidth + inset * 2
    activeFocusOnTab: true
    Accessible.role: Accessible.RadioButton
    Accessible.name: accessibleName
    function step(d) {
        const n = model.length
        if (n === 0) return
        let i = 0
        for (let k = 0; k < n; k++) if (model[k].id === currentId) i = k
        const next = model[(i + d + n) % n].id
        if (!root.held) root.currentId = next
        root.activated(next)
    }
    Keys.onLeftPressed: step(-1)
    Keys.onRightPressed: step(1)
    Rectangle {
        anchors.fill: parent
        radius: root.pill ? Math.min(height / 2, 18) : Look.radiusControl
        color: root.pill ? Look.control : Look.field
        border.width: root.activeFocus ? 2 : root.pill ? 0 : 1
        border.color: root.activeFocus ? Look.focusRing : Look.hairline
    }
    RowLayout {
        id: row
        anchors { fill: parent; margins: root.inset }
        spacing: root.pill ? 4 : 2
        uniformCellSizes: root.fill
        Repeater {
            model: root.model
            delegate: C.AbstractButton {
                id: seg
                required property var modelData
                objectName: modelData.objectName || ""
                readonly property bool on: root.currentId === modelData.id
                Layout.fillWidth: true
                Layout.fillHeight: true
                TouchTarget {}
                // short words stand side by side: on a phone each needs its own reach
                implicitWidth: Math.max(root.pill && Look.phoneRoom(Window.width) ? Look.minHit : 0,
                                                        lbl.implicitWidth + (modelData.glyph ? 34 : root.pill ? 28 : 24))
                hoverEnabled: true
                focusPolicy: Qt.NoFocus
                Accessible.role: Accessible.RadioButton
                Accessible.name: modelData.text
                Accessible.checked: on
                Accessible.onPressAction: clicked()
                onClicked: { if (!root.held) root.currentId = modelData.id; root.activated(modelData.id); root.forceActiveFocus() }
                background: Rectangle {
                    radius: root.pill ? Math.min(height / 2, 15) : Look.radiusControl - 2
                    color: seg.on ? (root.pill ? Look.ground : Look.selection) : seg.down ? Look.pressed : seg.hovered ? Look.hover : "transparent"
                    Behavior on color { ColorAnimation { duration: Look.fast; easing.type: Look.ease } }
                }
                contentItem: RowLayout {
                    spacing: 6
                    Item { Layout.fillWidth: !root.fill }
                    Glyph { visible: !!seg.modelData.glyph; name: seg.modelData.glyph || ""; size: 14; stroke: 1.9
                            color: seg.on ? Look.text : Look.textSecondary }
                    TaosText {
                        id: lbl
                        text: seg.modelData.text
                        Layout.fillWidth: root.fill
                        wrapMode: root.fill ? Text.WordWrap : Text.NoWrap
                        horizontalAlignment: Text.AlignHCenter
                        font.pixelSize: root.pill ? (root.fill ? Look.small : Look.line) : Look.body
                        font.weight: root.pill || seg.on ? Font.DemiBold : Font.Medium
                        color: seg.on ? Look.text : Look.textSecondary
                    }
                    Item { Layout.fillWidth: !root.fill }
                }
                HoverHandler { cursorShape: Qt.PointingHandCursor }
            }
        }
    }
}
