// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.FileParts 1.0
import Taos.Apps 1.0

// The Files tab: the project's files, live. FilesEngine holds the folder, the rows and the watch; this page shows
// them and lends itself to the parts (actions, upload, opener, grid, reader). A part is loaded when it says
// `ready` and is given engine, context, narrow, active and entry; one that opens files also has
// handles(entry), open(entry), `shown` and close(), and covers the whole page while shown.
FocusScope {
    id: root
    required property var context   // ProjectContext: the project this page is about
    required property var board     // BoardEngine
    required property bool narrow   // phone layout
    required property bool mid      // middle-width window
    required property bool active   // false while another tab shows: stop polling then
    required property var startupArgs
    objectName: "filesTab"
    focus: true

    readonly property bool covered: (reader.item && reader.item.shown === true) || (opener.item && opener.item.shown === true)
    readonly property int edge: narrow ? Look.space3 : Look.space5
    readonly property int columnWidth: Math.min(width, 1200)
    readonly property string parts: "qrc:/taos/qml/Taos/FileParts/"   // the shared parts (apps/common/files)

    FilesEngine {
        id: files
        objectName: "filesEngine"
        location: root.context.state === "ready" ? "project:" + root.context.slug : ""
        placeName: qsTr("this project")
        active: root.active
        onOpenWanted: (entry) => root.openEntry(entry)
        onNoticeChanged: if (notice !== "") banner.Accessible.announce(notice)
        onStateChanged: if (state === "ready" && root.active && !root.covered) list.forceActiveFocus()
    }
    onStartupArgsChanged: files.takeArguments(startupArgs)
    Component.onCompleted: {
        if (context.elementSlug !== "") files.openFolder(context.elementSlug)
        files.takeArguments(startupArgs)
    }
    onCoveredChanged: if (!covered) { files.forgetArguments(); list.forceActiveFocus() }

    function openEntry(entry) {
        if (entry.isDir) { files.openFolder(entry.path); return }
        const parts = [reader.item, opener.item]
        for (let i = 0; i < parts.length; i++)
            if (parts[i] && parts[i].ready && parts[i].handles(entry)) { parts[i].open(entry); return }
        files.say(qsTr("Opening this kind of file comes later."))
    }

    ColumnLayout {
        visible: !root.covered
        anchors { top: parent.top; bottom: parent.bottom; horizontalCenter: parent.horizontalCenter }
        width: root.columnWidth
        spacing: 0

        RowLayout {
            Layout.fillWidth: true
            readonly property int bar: root.narrow ? Look.minHit : 34
            Layout.fillHeight: false   // a layout inside a layout stretches unless its height is pinned
            Layout.preferredHeight: bar
            Layout.maximumHeight: bar
            Layout.leftMargin: root.edge - Look.space2; Layout.rightMargin: root.edge   // the crumb text lines up with the rows
            Layout.topMargin: Look.space2; Layout.bottomMargin: Look.space2
            spacing: Look.space3
            Breadcrumb {
                Layout.fillWidth: true
                engine: files
                narrow: root.narrow
            }
            Loader {
                id: actions
                source: root.parts + "FileActions.qml"
                visible: item !== null && item.ready
                onLoaded: root.lend(item)
            }
        }
        StatusBanner {
            id: banner
            objectName: "filesNotice"
            Layout.fillWidth: true
            text: files.notice !== "" ? files.notice
                  : files.state === "ready" && !files.live ? qsTr("Can't watch this folder right now. Retrying.") : ""
            tone: "accent"
            glyph: "info"
            actionText: files.notice !== "" ? qsTr("Dismiss") : ""
            onAction: files.say("")
        }
        FileList {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            engine: files
            narrow: root.narrow
            edge: root.edge
            focus: true
            onOpened: (entry) => root.openEntry(entry)
        }
        TaosText {
            objectName: "filesFooter"
            visible: files.state === "ready" && files.count > 0 && files.statsText !== ""
            Layout.fillWidth: true
            Layout.margins: Look.space2
            horizontalAlignment: Text.AlignHCenter
            elide: Text.ElideRight
            text: files.statsText
            color: Look.textSecondary
            font.pixelSize: Look.small
            Accessible.ignored: false
            Accessible.role: Accessible.StaticText
            Accessible.name: text
        }
    }

    // ---- the parts ------------------------------------------------------------------------------
    function lend(part) {
        if (!part) return
        part.engine = files
        part.context = Qt.binding(() => root.context)
        part.narrow = Qt.binding(() => root.narrow)
        part.active = Qt.binding(() => root.active)
        part.entry = Qt.binding(() => files.selected)
    }
    Loader { id: upload; anchors.fill: parent; source: root.parts + "UploadArea.qml"; visible: item !== null && item.ready; onLoaded: root.lend(item) }
    Loader { id: grid; anchors.fill: parent; source: root.parts + "FileGrid.qml"; visible: item !== null && item.ready; onLoaded: root.lend(item) }
    Loader { id: opener; anchors.fill: parent; source: root.parts + "FileOpener.qml"; visible: item !== null && item.shown === true; onLoaded: root.lend(item) }
    Loader { id: reader; anchors.fill: parent; source: root.parts + "DocView.qml"; visible: item !== null && item.shown === true; focus: visible
             onLoaded: {
                 root.lend(item)
                 // an open document stays while the project is read again: it goes when the slug does
                 item.location = Qt.binding(() => root.context.slug !== "" ? "project:" + root.context.slug : "")
             } }
}
