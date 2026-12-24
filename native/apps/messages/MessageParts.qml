// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// The message body, part by part. Extracted so MessageRow stays small.
Column {
    id: root
    required property var parts
    required property var engine
    property bool hovered: false
    property color ink: Look.text
    property color muteInk: Look.textSecondary
    spacing: 6

    Repeater {
        model: root.parts
        delegate: Loader {
            required property var modelData
            width: root.width
            sourceComponent: modelData.kind === "html" ? htmlC
                : modelData.kind === "code" ? codeC
                : modelData.kind === "thinking" ? thinkC
                : modelData.kind === "tool" ? toolC
                : modelData.kind === "status" ? statusC
                : modelData.kind === "decision" ? decisionC : unknownC
            property var part: modelData
        }
    }

    Component {
        id: htmlC
        TaosText {
            property var part: parent ? parent.part : null
            text: part ? "<style>a { color: " + root.ink + "; } td { padding: 2px 8px; color: " + root.ink + "; }</style>" + part.html : ""
            textFormat: Text.RichText
            wrapMode: Text.Wrap
            font.pixelSize: Look.bodyLarge
            lineHeight: 1.25
            color: root.ink
            Accessible.ignored: true
            onLinkActivated: (l) => root.engine.openLink(l)
            HoverHandler { cursorShape: parent.hoveredLink !== "" ? Qt.PointingHandCursor : Qt.ArrowCursor }
        }
    }
    Component {
        id: codeC
        Rectangle {
            id: cb
            property var part: parent ? parent.part : null
            width: parent ? parent.width : 100
            implicitHeight: codeText.implicitHeight + 20
            height: implicitHeight
            radius: 7
            color: root.ink === Look.accentText ? Look.tint(Look.accentText, 0.12) : Look.field
            border.width: 1; border.color: Look.hairline
            Flickable {
                anchors.fill: parent; anchors.margins: 10
                contentWidth: codeText.implicitWidth; clip: true
                interactive: contentWidth > width
                TaosText {
                    id: codeText
                    text: cb.part ? cb.part.text : ""
                    font.family: "monospace"; font.pixelSize: Look.small
                    color: root.ink
                    Accessible.ignored: true
                }
            }
            C.AbstractButton {
                id: ccb
                opacity: (root.hovered || activeFocus) ? 1 : 0
                enabled: true
                anchors.top: parent.top; anchors.right: parent.right; anchors.margins: 4
                width: 24; height: 24
                focusPolicy: Qt.StrongFocus; hoverEnabled: true
                Accessible.role: Accessible.Button; Accessible.name: qsTr("Copy code")
                onClicked: root.engine.copyText(cb.part.text)
                background: Rectangle { radius: 5; color: ccb.hovered ? Look.raised : (root.ink === Look.accentText ? Look.tint(Look.accentText, 0.18) : Look.field)
                    border.width: ccb.visualFocus ? 2 : 1; border.color: ccb.visualFocus ? Look.focusRing : Look.hairline }
                contentItem: MIcon { anchors.centerIn: parent; name: "copy"; size: 13; color: root.muteInk }
            }
        }
    }
    Component {
        id: thinkC
        Column {
            id: tk
            property var part: parent ? parent.part : null
            property bool open: part ? part.open === true : false
            width: parent ? parent.width : 100
            spacing: 4
            C.AbstractButton {
                id: tb
                TouchTarget {}
                implicitHeight: 22; implicitWidth: tt.implicitWidth + 28
                focusPolicy: Qt.StrongFocus; hoverEnabled: true
                Accessible.role: Accessible.Button
                Accessible.name: tk.open ? qsTr("Collapse thinking") : qsTr("Expand thinking")
                Accessible.checked: tk.open
                onClicked: tk.open = !tk.open
                background: Rectangle { radius: 5; color: tb.hovered ? Look.hover : "transparent"
                    border.width: tb.visualFocus ? 2 : 0; border.color: Look.focusRing }
                contentItem: Row {
                    spacing: 6
                    Glyph { anchors.verticalCenter: parent.verticalCenter; name: tk.open ? "chevron-down" : "chevron-right"; size: 12; color: root.muteInk }
                    TaosText { id: tt; anchors.verticalCenter: parent.verticalCenter; text: qsTr("Thinking"); font.pixelSize: Look.small
                               font.weight: Font.DemiBold; color: root.muteInk }
                }
            }
            TaosText {
                visible: tk.open
                width: parent.width
                text: tk.part ? "<style>a { color: " + root.ink + "; }</style>" + tk.part.html : ""
                textFormat: Text.RichText; wrapMode: Text.Wrap; color: root.muteInk
                Accessible.ignored: true
            }
        }
    }
    Component {
        id: toolC
        Rectangle {
            id: tc
            property var part: parent ? parent.part : null
            width: parent ? parent.width : 100
            implicitHeight: tcol.implicitHeight + 14
            height: implicitHeight
            radius: 7
            color: root.ink === Look.accentText ? Look.tint(Look.accentText, 0.12) : Look.field
            border.width: 1; border.color: Look.hairline
            Accessible.role: Accessible.StaticText
            Accessible.name: part ? qsTr("Tool %1, %2").arg(part.name).arg(part.status) : ""
            Column {
                id: tcol
                x: 10; y: 7; width: parent.width - 20
                spacing: 2
                Row {
                    spacing: 8
                    TaosText { text: tc.part ? tc.part.name : ""; font.family: "monospace"; font.pixelSize: Look.small; font.weight: Font.DemiBold; color: root.ink }
                    TaosText { text: tc.part ? tc.part.status : ""; font.pixelSize: Look.small
                               color: tc.part && tc.part.status === "error" ? Look.danger : tc.part && tc.part.status === "done" ? Look.success : root.muteInk }
                }
                TaosText { visible: tc.part && tc.part.input !== ""; width: parent.width; text: tc.part ? tc.part.input : ""
                           elide: Text.ElideRight; font.family: "monospace"; font.pixelSize: Look.caption; color: root.muteInk }
                TaosText { visible: tc.part && tc.part.result !== ""; width: parent.width; text: tc.part ? tc.part.result : ""
                           elide: Text.ElideRight; maximumLineCount: 3; wrapMode: Text.Wrap; font.family: "monospace"; font.pixelSize: Look.caption; color: root.muteInk }
            }
        }
    }
    Component {
        id: statusC
        Column {
            id: sc
            property var part: parent ? parent.part : null
            width: parent ? parent.width : 100
            spacing: 4
            TaosText { width: parent.width; text: sc.part ? sc.part.text : ""; wrapMode: Text.Wrap; color: root.muteInk
                       font.italic: !(sc.part && sc.part.question); Accessible.ignored: true }
            Flow {
                width: parent.width; spacing: 6
                Repeater {
                    model: sc.part ? sc.part.options : []
                    delegate: Rectangle {
                        required property string modelData
                        implicitWidth: ot.implicitWidth + 16; implicitHeight: 22; radius: 11
                        color: "transparent"; border.width: 1; border.color: Look.hairline
                        TaosText { id: ot; anchors.centerIn: parent; text: modelData; font.pixelSize: Look.small; color: root.muteInk }
                    }
                }
            }
        }
    }
    Component {
        id: decisionC
        TaosText { text: qsTr("A decision was requested. Answer it in Decisions."); color: root.muteInk; font.pixelSize: Look.small
                   wrapMode: Text.Wrap; width: parent ? parent.width : 100 }
    }
    Component {
        id: unknownC
        TaosText { property var part: parent ? parent.part : null
                   text: qsTr("unsupported block: %1").arg(part ? part.name : ""); color: root.muteInk; font.pixelSize: Look.small }
    }
}
