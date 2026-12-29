// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

FocusScope {
    id: root
    objectName: "listDetail"

    property Component list: null
    property Component detail: null
    property bool detailOpen: false
    property string detailTitle: ""

    signal backRequested()

    readonly property bool compact: Look.isCompact(root.width)
    readonly property real listWidth: 320
    property Item lastListFocus: null

    function rememberListFocus() {
        const w = root.Window.window
        if (!w)
            return
        const f = w.activeFocusItem
        if (f && listPane.containsItem(f))
            root.lastListFocus = f
    }

    function restoreListFocus() {
        if (root.detailOpen)
            return
        if (lastListFocus && lastListFocus.visible && lastListFocus.enabled) {
            lastListFocus.forceActiveFocus()
            return
        }
        if (listLoader.item && listLoader.item.visible && listLoader.item.forceActiveFocus)
            listLoader.item.forceActiveFocus()
    }

    onDetailOpenChanged: {
        if (detailOpen)
            rememberListFocus()
        else
            Qt.callLater(restoreListFocus)
    }

    Component.onCompleted: {
        if (detailOpen)
            rememberListFocus()
    }

    Connections {
        target: root.Window.window
        function onActiveFocusItemChanged() {
            if (!root.Window.window)
                return
            const f = root.Window.window.activeFocusItem
            if (f && listPane.containsItem(f))
                root.lastListFocus = f
        }
    }

    Keys.onPressed: (event) => {
        if (!root.detailOpen)
            return
        if (event.isAutoRepeat)
            return
        if (event.key === Qt.Key_Escape
                || (event.key === Qt.Key_Left && (event.modifiers & Qt.AltModifier))
                || event.key === Qt.Key_Back) {
            event.accepted = true
            root.backRequested()
        }
    }

    Item {
        id: listPane
        objectName: "listPane"
        visible: !root.compact || !root.detailOpen
        x: 0
        y: 0
        width: root.compact ? root.width : root.listWidth
        height: root.height
        clip: true
        enabled: visible

        function containsItem(item) {
            let p = item
            while (p) {
                if (p === listPane)
                    return true
                p = p.parent
            }
            return false
        }

        Loader {
            id: listLoader
            objectName: "listLoader"
            anchors.fill: parent
            sourceComponent: root.list
            active: true
            focus: !root.detailOpen
        }

        // after the list, so that a list with its own ground does not cover it
        Rectangle {
            objectName: "paneLine"
            visible: !root.compact
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            width: 1
            color: Look.hairline
            Accessible.ignored: true
        }

        Behavior on x {
            enabled: !Look.reduceMotion
            NumberAnimation { duration: Look.base; easing.type: Look.ease }
        }
    }

    Item {
        id: detailPane
        objectName: "detailPane"
        visible: !root.compact || root.detailOpen
        x: root.compact ? 0 : root.listWidth
        y: 0
        width: root.compact ? root.width : Math.max(0, root.width - root.listWidth)
        height: root.height
        clip: true
        enabled: visible

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            Rectangle {
                id: detailHeader
                objectName: "detailHeader"
                Layout.fillWidth: true
                Layout.preferredHeight: 56
                visible: root.compact && root.detailOpen
                color: Look.surface

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: Look.space2
                    anchors.rightMargin: Look.space2
                    spacing: Look.space2

                    C.AbstractButton {
                        id: backButton
                        objectName: "backButton"
                        implicitWidth: Math.max(Look.minHit, 48)
                        implicitHeight: Math.max(Look.minHit, 48)
                        Layout.alignment: Qt.AlignVCenter
                        focusPolicy: Qt.StrongFocus
                        Accessible.role: Accessible.Button
                        Accessible.name: qsTr("Back")
                        onClicked: root.backRequested()

                        background: Rectangle {
                            radius: Look.radiusControl
                            color: backButton.down ? Look.pressed : (backButton.hovered ? Look.hover : "transparent")
                            border.width: backButton.activeFocus ? 2 : 0
                            border.color: Look.focusRing
                        }

                        contentItem: Item {
                            implicitWidth: Look.minHit
                            implicitHeight: Look.minHit
                            Glyph {
                                anchors.centerIn: parent
                                name: "chevron-left"
                                size: 20
                                stroke: 2
                                color: Look.text
                            }
                        }

                        Keys.onPressed: (event) => {
                            if (event.isAutoRepeat && (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_Space)) {
                                event.accepted = true
                                return
                            }
                            if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_Space) {
                                event.accepted = true
                                root.backRequested()
                            }
                        }
                    }

                    TaosText {
                        id: detailTitleText
                        objectName: "detailTitleText"
                        Layout.fillWidth: true
                        Layout.alignment: Qt.AlignVCenter
                        text: root.detailTitle
                        textFormat: Text.PlainText
                        font.pixelSize: Look.title
                        font.weight: Font.DemiBold
                        elide: Text.ElideRight
                        color: Look.text
                        Accessible.ignored: false
                        Accessible.role: Accessible.StaticText
                        Accessible.name: root.detailTitle
                    }
                }
            }

            Item {
                id: detailBody
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true

                Loader {
                    id: detailLoader
                    objectName: "detailLoader"
                    anchors.fill: parent
                    sourceComponent: root.detail
                    active: true
                    focus: root.detailOpen
                }
            }
        }

        Behavior on x {
            enabled: !Look.reduceMotion
            NumberAnimation { duration: Look.base; easing.type: Look.ease }
        }
    }
}
