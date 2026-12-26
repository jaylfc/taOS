// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// Every canvas element as one row: kind, label and author, in z order. Tab
// reaches the list, arrows move between rows, Enter opens a row. Every row is
// in the accessibility tree with its label, kind and author as its name, so
// the whole canvas reads as text.
Item {
    id: root
    objectName: "canvasOutline"
    required property var model        // CanvasModel
    property int currentIndex: -1      // -1 when nothing is chosen
    signal activated(string id, string label)

    readonly property bool empty: model.count === 0

    ListView {
        id: view
        objectName: "canvasList"
        model: root.model
        focus: true
        highlightFollowsCurrentItem: true
        highlight: Rectangle {
            color: Look.selection
            radius: Look.radiusControl - 4
            implicitWidth: view.width
            implicitHeight: 56
        }
        spacing: 1
        clip: true
        Keys.onPressed: (event) => {
            if (event.isAutoRepeat || view.currentIndex < 0)
                return
            if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                event.accepted = true
                const m = view.model.get(view.currentIndex)
                root.activated(m.id, m.label)
            }
        }
            delegate: C.ItemDelegate {
            objectName: "canvasRow"
            focusPolicy: Qt.StrongFocus
            hoverEnabled: true
            implicitWidth: view.width
            implicitHeight: Math.max(Look.minHit, col.implicitHeight + Look.space3 * 2)
            property string kind: model.kind
            property string label: model.label
            property string author: model.author
            property bool chosen: view.currentIndex === index
            Accessible.role: Accessible.Button
            Accessible.name: label + ", " + kindTitle(kind) + ", by " + author
            Accessible.description: qsTr("Element on the canvas")
            Keys.onReturnPressed: if (enabled) { event.accepted = true; view.currentIndex = index }
            Keys.onEnterPressed: if (enabled) { event.accepted = true; view.currentIndex = index }
            onClicked: view.currentIndex = index
            background: Rectangle {
                radius: Look.radiusControl - 4
                color: root.chosen ? Look.selection : (root.down ? Look.pressed : (root.hovered ? Look.hover : "transparent"))
                border.width: root.visualFocus ? 2 : 0
                border.color: Look.focusRing
                Behavior on color { ColorAnimation { duration: Look.fast; easing.type: Look.ease } }
            }
            contentItem: RowLayout {
                anchors { fill: parent; leftMargin: Look.space3; rightMargin: Look.space3; topMargin: Look.space1; bottomMargin: Look.space1 }
                spacing: Look.space3
                Rectangle {
                    objectName: "canvasRowGlyph"
                    width: 36; height: 36; radius: Look.radiusControl - 4
                    Layout.alignment: Qt.AlignVCenter
                    color: kindTone(kind) === "neutral" ? Look.field : Look.tint(Look.tone(kindTone(kind)), 0.14)
                    border.width: 1
                    border.color: kindTone(kind) === "neutral" ? Look.hairline : Look.tint(Look.tone(kindTone(kind)), 0.30)
                    Glyph { anchors.centerIn: parent; name: kindGlyph(kind); size: 18; stroke: 1.8
                            color: kindTone(kind) === "neutral" ? Look.textSecondary : Look.tone(kindTone(kind)) }
                }
                ColumnLayout {
                    id: col
                    Layout.fillWidth: true
                    spacing: 2
                    TaosText {
                        objectName: "canvasRowLabel"
                        text: label
                        Layout.fillWidth: true
                        elide: Text.ElideRight
                        font.pixelSize: Look.bodyMedium
                        font.weight: Font.DemiBold
                        color: Look.text
                    }
                    TaosText {
                        visible: author !== "" && author !== "Unknown"
                        text: qsTr("by %1").arg(author)
                        Layout.fillWidth: true
                        elide: Text.ElideRight
                        font.pixelSize: Look.body
                        color: Look.textSecondary
                    }
                    TaosText {
                        visible: kind !== ""
                        text: kindTitle(kind)
                        Layout.fillWidth: true
                        elide: Text.ElideRight
                        font.pixelSize: Look.small
                        color: Look.textTertiary
                    }
                }
            }
        }
    }

    // The short, theme-typed name of a kind, plain words for every kind.
    function kindTitle(kind) {
        if (kind === "note") return qsTr("Note")
        if (kind === "text") return qsTr("Text")
        if (kind === "link") return qsTr("Link")
        if (kind === "image") return qsTr("Image")
        if (kind === "mermaid") return qsTr("Mermaid")
        if (kind === "flowchart") return qsTr("Flowchart")
        if (kind === "mindmap_edge") return qsTr("Mind map edge")
        if (kind === "user_shape") return qsTr("Shape")
        if (kind !== "") return kind[0].toUpper() + kind.slice(1)
        return qsTr("Unknown")
    }
    // A theme tone per kind: colour comes from Look, never from the stored colour.
    function kindTone(kind) {
        if (kind === "note") return "accent"
        if (kind === "link") return "accent"
        if (kind === "image") return "neutral"
        if (kind === "text") return "neutral"
        if (kind === "mermaid") return "success"
        if (kind === "flowchart") return "success"
        if (kind === "mindmap_edge") return "warning"
        if (kind === "user_shape") return "neutral"
        return "neutral"
    }
}
