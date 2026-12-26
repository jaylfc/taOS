// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Projects 1.0
import Taos.Apps 1.0

// The Canvas tab: the project's elements as a live, readable outline. The
// drawn surface comes next, so TabInfo.ready is false and nobody sees this
// page yet. The page does no work while `active` is false.
Item {
    id: root
    required property var context   // ProjectContext: the project this page is about
    required property var board     // BoardEngine: the board this tab belongs to
    required property bool narrow   // phone layout
    required property bool mid      // middle-width window
    required property bool active   // false while another tab shows: stop polling then
    required property var startupArgs
    objectName: "canvasTab"

    CanvasEngine {
        id: canvasEngine
        objectName: "canvasEngine"
        projectId: context.projectId
        elementId: context.elementId
        active: root.active
        onStateChanged: root.announce(stateWords())
    }

    CanvasModel {
        id: outlineModel
        objectName: "outlineModel"
    }

    Connections {
        target: canvasEngine
        onElementsChanged: outlineModel.setElements(canvasEngine.elements)
    }

    // Plain words for the current state, announced on every change.
    function stateWords() {
        if (canvasEngine.state === "loading")
            return qsTr("Loading the canvas.")
        if (canvasEngine.state === "refused")
            return qsTr("You can't see this project's canvas.")
        if (canvasEngine.state === "error")
            return canvasEngine.errorText
        if (canvasEngine.state === "ready" && outlineModel.count === 0)
            return qsTr("Nothing on the canvas yet.")
        return ""
    }

    ColumnLayout {
        id: canvasPage
        objectName: "canvasPage"
        anchors.fill: parent
        spacing: 0

        Rectangle {
            objectName: "canvasHeader"
            Layout.fillWidth: true
            Layout.preferredHeight: 56
            color: Look.surface
            border.width: 1
            border.color: Look.hairline
            RowLayout {
                anchors.fill: parent
                anchors.margins: Look.pad
                spacing: Look.space3
                Glyph { name: "palette"; size: 20; color: Look.textSecondary }
                TaosText {
                    objectName: "canvasTitle"
                    text: qsTr("Canvas")
                    font.pixelSize: Look.title
                    font.weight: Font.DemiBold
                    color: Look.text
                    Accessible.ignored: false
                    Accessible.role: Accessible.StaticText
                    Accessible.name: qsTr("Canvas")
                }
                Item { Layout.fillWidth: true }
                TaosButton {
                    objectName: "canvasRefresh"
                    text: qsTr("Refresh")
                    variant: "ghost"
                    compact: true
                    enabled: canvasEngine.state === "error" || canvasEngine.state === "refused" || outlineModel.count === 0
                    onClicked: canvasEngine.refresh()
                }
            }
        }

        CanvasOutline {
            id: canvasOutline
            objectName: "canvasOutline"
            Layout.fillWidth: true
            Layout.fillHeight: true
            model: outlineModel
            onActivated: (id, label) => root.announce(qsTr("Opened %1").arg(label))
            visible: canvasEngine.state === "ready" && outlineModel.count > 0
        }

        Rectangle {
            objectName: "canvasLoading"
            visible: canvasEngine.state === "loading"
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: Look.ground
            RowLayout {
                anchors.centerIn: parent
                spacing: Look.space3
                Repeater { model: 3; Skeleton { Layout.preferredWidth: 220; Layout.preferredHeight: 56 } }
                Skeleton { Layout.preferredWidth: 120; Layout.preferredHeight: 20 }
            }
        }

        ColumnLayout {
            objectName: "canvasEmpty"
            visible: canvasEngine.state === "ready" && outlineModel.count === 0
            anchors.centerIn: parent
            spacing: Look.space3
            EmptyState { glyph: "palette"; title: qsTr("Nothing on the canvas yet"); detail: qsTr("Elements appear here as people work on the canvas.") }
            TaosButton {
                objectName: "canvasEmptyRefresh"
                text: qsTr("Refresh")
                onClicked: canvasEngine.refresh()
            }
        }

        ColumnLayout {
            objectName: "canvasRefused"
            visible: canvasEngine.state === "refused"
            anchors.centerIn: parent
            spacing: Look.space3
            TaosText {
                objectName: "canvasRefusedText"
                text: qsTr("You can't see this project's canvas.")
                font.pixelSize: Look.title
                font.weight: Font.DemiBold
                color: Look.text
                horizontalAlignment: Text.AlignHCenter
                Accessible.ignored: false
                Accessible.role: Accessible.StaticText
                Accessible.name: qsTr("You can't see this project's canvas.")
            }
            TaosText {
                text: qsTr("Only the project's owner and administrators may read it. Ask one of them to grant you the see right.")
                font.pixelSize: Look.body
                color: Look.textSecondary
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                Layout.maximumWidth: Look.readWidth
            }
        }

        ColumnLayout {
            objectName: "canvasError"
            visible: canvasEngine.state === "error"
            anchors.centerIn: parent
            spacing: Look.space3
            EmptyState { glyph: "alert"; title: qsTr("The canvas can't be read"); detail: canvasEngine.errorText }
            TaosButton {
                objectName: "canvasErrorRetry"
                text: qsTr("Try again")
                onClicked: canvasEngine.refresh()
            }
        }
    }

    // A change the screen reader announces: loading, refused, opened element.
    TaosText {
        id: canvasAnnouncer
        width: 1; height: 1; opacity: 0
        Accessible.ignored: false
        Accessible.role: Accessible.AlertMessage
        Accessible.name: root.announceText
    }
    property string announceText: ""
    function announce(text) { root.announceText = text; }
}
