// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// The message body, part by part. Extracted so MessageRow stays small.
// naturalWidth is the widest part, and no part's figure may read its own width:
// that reading is what makes a row lay out again and again.
Column {
    id: root
    required property var parts
    required property var engine
    property bool hovered: false
    property bool onAccent: false
    property color ink: Look.text
    property color muteInk: Look.textSecondary
    property real limit: 0
    property real clipTop: -1e9
    property real clipBottom: 1e9
    // Bumped when a part's measure changes. The width below reads the loaders
    // imperatively, so this is what makes that binding run again. Deferred so
    // the bump is not a binding loop back into the part that just measured.
    property int layoutTick: 0
    function noteLayout() { layoutTick += 1 }
    spacing: 6

    readonly property real naturalWidth: {
        const tick = layoutTick
        if (tick < 0 || rep.count === 0 || !(limit > 0))
            return 0
        let w = 0
        for (let i = 0; i < rep.count; ++i) {
            const loader = rep.itemAt(i)
            if (!loader || !loader.partReady)
                return 0
            w = Math.max(w, Math.min(limit, loader.partNatural))
        }
        return w
    }

    Repeater {
        id: rep
        model: root.parts
        delegate: Loader {
            id: loader
            required property int index
            required property var modelData
            property var part: modelData
            readonly property bool partReady: item ? item.partReady : false
            readonly property real partNatural: item && item.partReady ? item.partNatural : 0
            width: root.width
            sourceComponent: modelData.kind === "html" ? htmlC
                : modelData.kind === "code" ? codeC
                : modelData.kind === "thinking" ? thinkC
                : modelData.kind === "tool" ? toolC
                : modelData.kind === "status" ? statusC
                : modelData.kind === "decision" ? decisionC
                : modelData.kind === "image" ? imageC
                : modelData.kind === "file" ? fileC : unknownC
            onPartReadyChanged: root.noteLayout()
            onPartNaturalChanged: root.noteLayout()
            Component.onCompleted: root.noteLayout()
        }
    }

    Component {
        id: htmlC
        Item {
            id: htmlRoot
            property var part: parent ? parent.part : null
            readonly property string body: part
                ? "<style>a { color: " + root.ink + "; } td { padding: 2px 8px; color: " + root.ink + "; }</style>" + part.html
                : ""
            readonly property bool table: body.indexOf("<table") >= 0
            // Hidden, unwrapped, same face as the line the reader sees. Its width
            // is the words, not the width we happen to have been given.
            readonly property real measured: htmlMeasure.implicitWidth
            readonly property bool partReady: measured > 0
            readonly property real partNatural: measured

            width: parent ? parent.width : 0
            implicitWidth: width
            implicitHeight: table ? tableFlick.height : prose.implicitHeight
            height: implicitHeight

            TaosText {
                id: htmlMeasure
                visible: false
                text: htmlRoot.body
                textFormat: Text.RichText
                wrapMode: Text.NoWrap
                font.pixelSize: Look.bodyLarge
                lineHeight: 1.25
            }

            TaosText {
                id: prose
                visible: !htmlRoot.table
                width: htmlRoot.width
                text: htmlRoot.body
                textFormat: Text.RichText
                wrapMode: Text.Wrap
                font.pixelSize: Look.bodyLarge
                lineHeight: 1.25
                color: root.ink
                Accessible.ignored: true
                onLinkActivated: (l) => root.engine.openLink(l)
                HoverHandler { cursorShape: parent.hoveredLink !== "" ? Qt.PointingHandCursor : Qt.ArrowCursor }
            }

            // A table keeps its own width. Words in the cells stay whole, and a
            // table wider than the bubble scrolls sideways inside it.
            Flickable {
                id: tableFlick
                visible: htmlRoot.table
                width: htmlRoot.width
                // Only a table reads this text. A prose part must not lay a second
                // line out at the bubble's width, or the row's height chases itself.
                height: htmlRoot.table ? tableText.implicitHeight : 0
                contentWidth: htmlRoot.table && htmlRoot.measured > 0 ? htmlRoot.measured : 0
                contentHeight: htmlRoot.table ? tableText.implicitHeight : 0
                clip: true
                interactive: contentWidth > width
                flickableDirection: Flickable.HorizontalFlick
                boundsBehavior: Flickable.StopAtBounds
                TaosText {
                    id: tableText
                    width: htmlRoot.table ? tableFlick.contentWidth : 0
                    text: htmlRoot.body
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
        }
    }
    Component {
        id: codeC
        Rectangle {
            id: cb
            property var part: parent ? parent.part : null
            readonly property bool partReady: {
                if (!part)
                    return false
                const text = part.text ? part.text : ""
                return text === "" || codeText.implicitWidth > 0
            }
            readonly property real partNatural: codeText.implicitWidth + 20
            width: parent ? parent.width : 0
            implicitHeight: codeText.implicitHeight + 20
            height: implicitHeight
            radius: 7
            color: root.onAccent ? Look.tint(Look.accentText, 0.12) : Look.field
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
                background: Rectangle { radius: 5; color: ccb.hovered ? Look.raised : (root.onAccent ? Look.tint(Look.accentText, 0.18) : Look.field)
                    border.width: ccb.visualFocus ? 2 : 1; border.color: ccb.visualFocus ? Look.focusRing : Look.hairline }
                contentItem: MIcon {
                    anchors.centerIn: parent; name: "copy"; size: 13; color: root.muteInk
                    readonly property real itemTop: (cb.parent ? cb.parent.y : 0) + ccb.y
                    visible: itemTop >= root.clipTop && itemTop + ccb.height <= root.clipBottom
                }
            }
        }
    }
    Component {
        id: thinkC
        Column {
            id: tk
            property var part: parent ? parent.part : null
            property bool open: part ? part.open === true : false
            // An open thought wraps lines of its own, so it takes the limit.
            // Closed, it is only the button, and that button does not read our width.
            readonly property bool partReady: open || tb.implicitWidth > 0
            readonly property real partNatural: open ? root.limit : tb.implicitWidth
            width: parent ? parent.width : 0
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
                    Glyph {
                        anchors.verticalCenter: parent.verticalCenter
                        name: tk.open ? "chevron-down" : "chevron-right"
                        size: 12
                        color: root.muteInk
                        readonly property real itemTop: (tk.parent ? tk.parent.y : 0) + tb.y
                        visible: itemTop >= root.clipTop && itemTop + tb.height <= root.clipBottom
                    }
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
            // A tool lays out lines of its own (the call, then the result).
            readonly property bool partReady: true
            readonly property real partNatural: root.limit
            width: parent ? parent.width : 0
            implicitHeight: tcol.implicitHeight + 14
            height: implicitHeight
            radius: 7
            color: root.onAccent ? Look.tint(Look.accentText, 0.12) : Look.field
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
                               color: root.onAccent ? root.ink : (tc.part && tc.part.status === "error" ? Look.danger : tc.part && tc.part.status === "done" ? Look.success : root.muteInk) }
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
            property real optionsWidth: 0
            readonly property bool partReady: {
                const hasText = part && part.text !== ""
                const hasOpts = part && part.options && part.options.length > 0
                return (!hasText || statusMeasure.implicitWidth > 0) && (!hasOpts || optionsWidth > 0)
            }
            readonly property real partNatural: Math.max(statusMeasure.implicitWidth, optionsWidth)
            function remeasureOptions() {
                let chips = 0
                const n = optRep.count
                for (let i = 0; i < n; ++i) {
                    const it = optRep.itemAt(i)
                    if (it)
                        chips += it.implicitWidth
                }
                if (n > 1)
                    chips += (n - 1) * 6
                optionsWidth = chips
            }
            width: parent ? parent.width : 0
            spacing: 4
            TaosText {
                id: statusMeasure
                visible: false
                text: sc.part ? sc.part.text : ""
                font.italic: !(sc.part && sc.part.question)
                wrapMode: Text.NoWrap
            }
            TaosText { width: parent.width; text: sc.part ? sc.part.text : ""; wrapMode: Text.Wrap; color: root.muteInk
                       font.italic: !(sc.part && sc.part.question); Accessible.ignored: true }
            Flow {
                width: parent.width; spacing: 6
                Repeater {
                    id: optRep
                    model: sc.part ? sc.part.options : []
                    delegate: Rectangle {
                        required property string modelData
                        implicitWidth: ot.implicitWidth + 16; implicitHeight: 22; radius: 11
                        color: "transparent"; border.width: 1; border.color: Look.hairline
                        TaosText { id: ot; anchors.centerIn: parent; text: modelData; font.pixelSize: Look.small; color: root.muteInk }
                        Component.onCompleted: sc.remeasureOptions()
                        Component.onDestruction: sc.remeasureOptions()
                    }
                }
            }
        }
    }
    Component {
        id: decisionC
        TaosText {
            id: dec
            readonly property bool partReady: decMeasure.implicitWidth > 0
            readonly property real partNatural: decMeasure.implicitWidth
            text: qsTr("A decision was requested. Answer it in Decisions."); color: root.muteInk; font.pixelSize: Look.small
            wrapMode: Text.Wrap; width: parent ? parent.width : 0
            TaosText {
                id: decMeasure
                visible: false
                text: dec.text
                font.pixelSize: Look.small
                wrapMode: Text.NoWrap
            }
        }
    }
    Component {
        id: imageC
        Rectangle {
            id: imgBox
            objectName: "imageAttachment"
            property var part: parent ? parent.part : null
            readonly property bool partReady: true
            readonly property real partNatural: Math.min(root.limit, 260)
            readonly property string resolvedSrc: {
                const ver = root.engine.attachmentCacheVersion
                if (ver < 0 || !part) return ""
                if (part.localPath && part.localPath !== "") return "file://" + part.localPath
                return root.engine.attachmentFileUrl(part.url || "")
            }
            width: Math.min(parent ? parent.width : 260, 260)
            implicitHeight: attImg.status === Image.Ready && attImg.implicitWidth > 0
                ? Math.min(220, Math.max(88, Math.round(width * (attImg.implicitHeight / attImg.implicitWidth))))
                : 140
            height: implicitHeight
            radius: 12
            clip: true
            color: root.onAccent ? Look.tint(Look.accentText, 0.14) : Look.field
            border.width: 1
            border.color: Look.hairline

            Image {
                id: attImg
                anchors.fill: parent
                source: imgBox.resolvedSrc
                fillMode: Image.PreserveAspectCrop
                asynchronous: true
                cache: true
            }
            TaosText {
                anchors.centerIn: parent
                width: parent.width - 20
                horizontalAlignment: Text.AlignHCenter
                elide: Text.ElideMiddle
                visible: attImg.status !== Image.Ready
                text: {
                    if (!imgBox.part) return qsTr("Image")
                    if (!imgBox.part.localPath && !root.engine.isSafeUrl(imgBox.part.url || ""))
                        return qsTr("This file cannot be opened.")
                    return imgBox.part.filename
                }
                font.pixelSize: Look.small
                color: root.muteInk
            }
            C.AbstractButton {
                id: imgBtn
                objectName: "openLightboxBtn"
                anchors.fill: parent
                focusPolicy: Qt.StrongFocus
                hoverEnabled: true
                Accessible.role: Accessible.Button
                Accessible.name: qsTr("View image %1").arg(imgBox.part ? imgBox.part.filename : "")
                onClicked: if (imgBox.part) root.engine.requestLightbox(imgBox.part.url || "", imgBox.part.filename || "", imgBox.part.localPath || "")
                background: Rectangle {
                    radius: 12
                    color: imgBtn.hovered ? Look.hover : "transparent"
                    border.width: imgBtn.visualFocus ? 2 : 0
                    border.color: Look.focusRing
                }
            }
        }
    }
    Component {
        id: fileC
        C.AbstractButton {
            id: fileCard
            objectName: "fileAttachment"
            property var part: parent ? parent.part : null
            readonly property bool partReady: true
            readonly property real partNatural: Math.min(root.limit, 280)
            readonly property real itemTop: fileCard.parent ? fileCard.parent.y : 0
            readonly property bool glyphInView: itemTop >= root.clipTop && itemTop + height <= root.clipBottom
            width: Math.min(parent ? parent.width : 280, 280)
            implicitHeight: Math.max(48, frow.implicitHeight + 16)
            height: implicitHeight
            focusPolicy: Qt.StrongFocus
            hoverEnabled: true
            Accessible.role: Accessible.Button
            Accessible.name: qsTr("Open %1").arg(part ? part.filename : "")
            onClicked: if (part) root.engine.openAttachment(part.url || "", part.filename || "")
            background: Rectangle {
                radius: 12
                color: fileCard.hovered
                    ? (root.onAccent ? Look.tint(Look.accentText, 0.22) : Look.hover)
                    : (root.onAccent ? Look.tint(Look.accentText, 0.14) : Look.field)
                border.width: fileCard.visualFocus ? 2 : 1
                border.color: fileCard.visualFocus ? Look.focusRing : Look.hairline
            }
            contentItem: RowLayout {
                id: frow
                anchors.fill: parent
                anchors.leftMargin: 12
                anchors.rightMargin: 12
                spacing: 10
                Glyph {
                    name: "file"
                    size: 18
                    color: root.ink
                    visible: fileCard.glyphInView
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 1
                    TaosText {
                        Layout.fillWidth: true
                        elide: Text.ElideMiddle
                        text: fileCard.part ? fileCard.part.filename : ""
                        font.pixelSize: Look.line
                        font.weight: Font.Medium
                        color: root.ink
                    }
                    TaosText {
                        visible: text !== ""
                        text: fileCard.part ? (fileCard.part.sizeText || "") : ""
                        font.pixelSize: Look.caption
                        color: root.muteInk
                    }
                }
                Glyph {
                    name: "download"
                    size: 16
                    color: root.muteInk
                    visible: fileCard.glyphInView
                }
            }
        }
    }
    Component {
        id: unknownC
        TaosText {
            id: unk
            property var part: parent ? parent.part : null
            readonly property bool partReady: unkMeasure.implicitWidth > 0
            readonly property real partNatural: unkMeasure.implicitWidth
            text: qsTr("unsupported block: %1").arg(part ? part.name : ""); color: root.muteInk; font.pixelSize: Look.small
            TaosText {
                id: unkMeasure
                visible: false
                text: unk.text
                font.pixelSize: Look.small
                wrapMode: Text.NoWrap
            }
        }
    }
}
