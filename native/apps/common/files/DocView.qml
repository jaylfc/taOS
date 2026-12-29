// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.FileParts 1.0
import Taos.Apps 1.0

// The document reader: covers the Files page while a document is open. The outline sits beside the text where
// there is room, and in a sheet on a phone. DocEngine fetches, cleans and renders; this shows and scrolls.
FocusScope {
    id: view
    objectName: "docView"
    readonly property bool ready: true
    property var engine
    property var context
    /// The place read from; the engine's, unless the page says otherwise.
    property string location: engine ? engine.location : ""
    property bool narrow: false
    property bool active: false
    property var entry
    property bool shown: false
    readonly property bool beside: width >= 900 && docs.headings.length > 1
    property bool sheetOpen: false
    property int currentHeading: -1
    property string hovered: ""

    function handles(e) { return docs.reads(e.name) }
    function open(e) {
        shown = true
        sheetOpen = false
        currentHeading = -1
        flick.contentY = 0
        docs.load(e.path, e.name, e.size)
        edit.forceActiveFocus()
    }
    function close() {
        shown = false
        sheetOpen = false
        docs.close()
    }

    DocEngine {
        id: docs
        objectName: "docEngine"
        location: view.location
        // another place, or none: the open document was the other one's
        onLocationChanged: if (view.shown) view.close()
        monoFamily: Look.monoFamily
        colours: ({ text: Look.text, secondary: Look.textSecondary, link: Look.accent,
                    codeGround: Look.tint(Look.text, 0.07), line: Look.tint(Look.text, 0.22) })
        view: edit.textDocument
        onRendered: Qt.callLater(view.follow)
        onMessageChanged: if (message !== "") said.Accessible.announce(message)
    }

    // ---- where the headings are ------------------------------------------------------------------
    function headingY(i) { return edit.y + edit.positionToRectangle(docs.headings[i].position).y }
    function follow() {
        if (!shown || docs.headings.length === 0) { currentHeading = -1; return }
        let at = 0
        for (let i = 0; i < docs.headings.length; i++) {
            if (headingY(i) <= flick.contentY + 48) at = i
            else break
        }
        currentHeading = at
    }
    function jump(i) {
        sheetOpen = false
        flick.cancelFlick()
        flick.contentY = Math.max(0, Math.min(headingY(i) - 12, flick.contentHeight - flick.height))
        currentHeading = i   // near the end a heading cannot reach the top: it is still the one asked for
        edit.forceActiveFocus()
    }
    function scroll(by) {
        flick.contentY = Math.max(0, Math.min(flick.contentY + by, Math.max(0, flick.contentHeight - flick.height)))
    }
    function back() {
        if (sheetOpen) { sheetOpen = false; edit.forceActiveFocus() }
        else close()
    }
    Keys.onEscapePressed: back()
    Keys.onBackPressed: back()

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: view.narrow ? Look.space2 : Look.space4
            Layout.rightMargin: view.narrow ? Look.space2 : Look.space4
            Layout.topMargin: Look.space1; Layout.bottomMargin: Look.space1
            spacing: Look.space2
            TaosButton {
                objectName: "docBack"
                glyph: "chevron-left"; variant: "ghost"
                text: view.narrow ? "" : qsTr("Files")
                implicitHeight: view.narrow ? Look.minHit : 32
                implicitWidth: view.narrow ? Look.minHit : 80
                accessibleName: qsTr("Back to the files")
                onClicked: view.close()
            }
            TaosText {
                Layout.fillWidth: true
                text: docs.name
                elide: Text.ElideMiddle
                horizontalAlignment: Text.AlignHCenter
                font.pixelSize: Look.cardTitle
                font.weight: Font.DemiBold
                Accessible.ignored: false
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
            TaosButton {
                objectName: "docOutlineButton"
                opacity: !view.beside && docs.headings.length > 1 ? 1 : 0
                enabled: opacity > 0
                glyph: "list"; variant: "ghost"
                implicitHeight: view.narrow ? Look.minHit : 32
                implicitWidth: view.narrow ? Look.minHit : 80
                accessibleName: view.sheetOpen ? qsTr("Close the outline") : qsTr("Outline")
                onClicked: view.sheetOpen = !view.sheetOpen
            }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Look.hairline }
        StatusBanner {
            id: said
            objectName: "docMessage"
            Layout.fillWidth: true
            text: docs.message
            tone: "accent"; glyph: "info"
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            RowLayout {
                anchors.fill: parent
                spacing: 0
                Flickable {
                    id: flick
                    objectName: "docFlick"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    visible: docs.state === "ready"
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    contentWidth: width
                    contentHeight: edit.height + 2 * edit.y + Look.space6
                    onContentYChanged: view.follow()
                    C.ScrollBar.vertical: TaosScrollBar { interactive: Look.phoneRoom(Window.width) ? false : undefined }
                    TextEdit {
                        id: edit
                        objectName: "docText"
                        readonly property int column: Math.min(flick.width - 2 * (view.narrow ? Look.space4 : Look.space6), 720)
                        x: Math.round((flick.width - column) / 2)
                        y: view.narrow ? Look.space4 : Look.space5
                        width: column
                        textFormat: TextEdit.RichText
                        wrapMode: TextEdit.Wrap
                        readOnly: true
                        selectByMouse: true
                        selectByKeyboard: true
                        persistentSelection: true
                        activeFocusOnTab: true
                        color: Look.text
                        selectionColor: Look.accent
                        selectedTextColor: Look.accentText
                        font.family: Look.family
                        font.pixelSize: view.narrow ? Look.bodyLarge : Look.body
                        renderType: TextEdit.NativeRendering
                        Accessible.role: Accessible.Document
                        Accessible.name: docs.name
                        onLinkActivated: (link) => docs.openLink(link)
                        onLinkHovered: (link) => view.hovered = link
                        HoverHandler { cursorShape: edit.hoveredLink !== "" ? Qt.PointingHandCursor : Qt.IBeamCursor }
                        // arrows scroll the page; with Shift they select
                        Keys.priority: Keys.BeforeItem
                        Keys.onPressed: (event) => {
                            if (event.modifiers !== Qt.NoModifier && event.modifiers !== Qt.KeypadModifier) return
                            if (event.key === Qt.Key_Down) view.scroll(48)
                            else if (event.key === Qt.Key_Up) view.scroll(-48)
                            else if (event.key === Qt.Key_PageDown || event.key === Qt.Key_Space) view.scroll(flick.height - 48)
                            else if (event.key === Qt.Key_PageUp) view.scroll(48 - flick.height)
                            else if (event.key === Qt.Key_Home) view.scroll(-flick.contentHeight)
                            else if (event.key === Qt.Key_End) view.scroll(flick.contentHeight)
                            else return
                            event.accepted = true
                        }
                    }
                }
                Rectangle { visible: view.beside && flick.visible; Layout.fillHeight: true; implicitWidth: 1; color: Look.hairline }
                ColumnLayout {
                    visible: view.beside && flick.visible
                    Layout.preferredWidth: 248
                    Layout.maximumWidth: 248
                    Layout.fillHeight: true
                    Layout.margins: Look.space3
                    spacing: Look.space2
                    TaosText { text: qsTr("On this page"); leftPadding: Look.space2; font.pixelSize: Look.small
                               font.weight: Font.DemiBold; color: Look.textSecondary }
                    Loader {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        active: view.beside
                        sourceComponent: DocOutline { headings: docs.headings; current: view.currentHeading
                                                      onPicked: (i) => view.jump(i) }
                    }
                }
            }

            // ---- every other state -------------------------------------------------------------
            ColumnLayout {
                objectName: "docLoading"
                visible: docs.state === "loading"
                anchors { horizontalCenter: parent.horizontalCenter; top: parent.top; topMargin: Look.space5 }
                width: Math.min(parent.width - Look.space6, 720)
                spacing: Look.space3
                Accessible.role: Accessible.StaticText
                Accessible.name: qsTr("Loading the document")
                Skeleton { implicitWidth: parent.width * 0.5; implicitHeight: 24 }
                Repeater {
                    model: 7
                    Skeleton { required property int index; implicitWidth: parent.width * (index % 3 === 2 ? 0.7 : 0.95); implicitHeight: 12 }
                }
            }
            ColumnLayout {
                anchors.centerIn: parent
                visible: docs.state === "toobig" || docs.state === "error" || docs.state === "unsupported" || docs.state === "empty"
                width: Math.min(parent.width - Look.space6, 360)
                spacing: Look.space3
                EmptyState {
                    Layout.fillWidth: true
                    glyph: docs.state === "error" ? "wifi-off" : "file"
                    tone: docs.state === "error" ? "warning" : "neutral"
                    title: docs.state === "toobig" ? qsTr("Too large to read here")
                         : docs.state === "unsupported" ? qsTr("This file is not text")
                         : docs.state === "empty" ? qsTr("This document is empty")
                         : qsTr("The document could not be opened")
                    detail: docs.state === "toobig" ? qsTr("Documents over 2 MB are saved to your Downloads folder instead.")
                          : docs.state === "unsupported" ? qsTr("Save it and open it with another app.")
                          : docs.state === "error" ? docs.errorText : ""
                }
                TaosButton {
                    objectName: "docDownload"
                    Layout.alignment: Qt.AlignHCenter
                    visible: docs.state === "toobig" || docs.state === "unsupported"
                    enabled: !docs.saving
                    implicitHeight: view.narrow ? Look.minHit : 34
                    glyph: "download"; text: qsTr("Download"); variant: "primary"
                    onVisibleChanged: if (visible) forceActiveFocus()
                    onClicked: docs.download()
                }
                TaosButton {
                    Layout.alignment: Qt.AlignHCenter
                    visible: docs.state === "error"
                    text: qsTr("Try again")
                    onClicked: docs.retry()
                }
            }

            // where a link under the pointer leads, before the click
            Rectangle {
                visible: view.hovered !== ""
                anchors { left: parent.left; bottom: parent.bottom; margins: Look.space2 }
                width: Math.min(address.implicitWidth + 2 * Look.space2, parent.width - 2 * Look.space2)
                height: address.implicitHeight + 2 * Look.space1
                radius: Look.radiusControl
                color: Look.ground
                border.width: 1; border.color: Look.hairline
                TaosText { id: address; anchors.centerIn: parent; width: parent.width - 2 * Look.space2
                           text: view.hovered; elide: Text.ElideMiddle; font.pixelSize: Look.small; color: Look.textSecondary }
            }

            // ---- the outline as a sheet ----------------------------------------------------------
            Rectangle {
                anchors.fill: parent
                visible: view.sheetOpen && !view.beside
                color: Look.scrim
                TapHandler { onTapped: view.sheetOpen = false }
                Rectangle {
                    // placed by size, not by anchors that come and go: a width bound to undefined falls back to nothing
                    width: view.narrow ? parent.width : 320
                    // from the count, not the list's own content height: a list with no height yet reports none
                    height: view.narrow ? Math.min(parent.height * 0.75, docs.headings.length * Look.minHit + 2 * Look.space3) : parent.height
                    x: parent.width - width
                    y: parent.height - height
                    radius: Look.radiusCard
                    color: Look.ground
                    border.width: 1; border.color: Look.hairline
                    TapHandler {}   // a tap on the sheet is not a tap beside it
                    Loader {
                        anchors { fill: parent; margins: Look.space3 }
                        active: parent.parent.visible
                        sourceComponent: DocOutline { headings: docs.headings; current: view.currentHeading
                                                      rowHeight: view.narrow ? Look.minHit : 32
                                                      onPicked: (i) => view.jump(i) }
                        onLoaded: item.forceActiveFocus()
                    }
                }
            }
        }
    }
}
