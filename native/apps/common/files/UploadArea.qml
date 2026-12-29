// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Dialogs as D
import QtQuick.Layouts
import Taos.FileParts 1.0
import Taos.Apps 1.0

// Putting files into the folder shown: Upload opens the system picker (several files at once), and files dropped on
// the list go into the folder shown, or into a folder when dropped on its row. The queue is the app's Uploads, so
// leaving the tab does not stop it and signing out does. This only shows it: the button sits at the end of the
// page's top bar, the drop marks sit over the list, TransferBar holds the rows and a sheet asks Replace, Keep both
// or Skip. FilesTab.qml says what a part gets.
Item {
    id: root
    objectName: "uploadArea"
    readonly property bool ready: true
    property var engine          // FilesEngine: the folder shown
    property var context
    property bool narrow: false
    property bool active: false
    property var entry
    readonly property var uploads: Uploads
    readonly property string location: engine ? engine.location : ""
    readonly property bool usable: active && location !== "" && engine.state === "ready"

    /// Queue these urls (the picker's or a drop's) for the folder shown, or for \a folder.
    function add(urls) { return root.addTo(root.engine ? root.engine.path : "", urls) }
    function addTo(folder, urls) {
        if (!root.usable)
            return 0
        root.uploads.placeName = root.engine.placeName
        return root.uploads.add(root.location, folder, urls)
    }

    // ---- where the parts go on the page ---------------------------------------------------------
    property Item list: null      // the page's ListView of rows
    property Item footer: null    // the page's line with the project's totals, kept clear of the bar
    property int listMargin: 0
    function findNamed(item, name) {
        if (!item)
            return null
        if (item.objectName === name)
            return item
        for (let i = 0; i < item.children.length; i++) {
            const hit = findNamed(item.children[i], name)
            if (hit)
                return hit
        }
        return null
    }
    function place() {
        const page = root.parent ? root.parent.parent : null
        const crumbs = findNamed(page, "filesCrumbs")
        if (crumbs && crumbs.parent && crumbs.parent.parent)
            upload.parent = crumbs.parent.parent      // the top bar, after the breadcrumb and the actions
        footer = findNamed(page, "filesFooter")
        list = findNamed(page, "filesList")
        if (list) {
            listMargin = list.bottomMargin
            drops.parent = list.parent.parent         // the whole list, its empty and error states too
        }
        makeRoom()
    }
    // the last rows can be scrolled clear of the bar
    function makeRoom() {
        if (list)
            list.bottomMargin = bar.visible ? bar.height + Look.space4 : listMargin
    }
    Component.onCompleted: Qt.callLater(place)
    Component.onDestruction: if (list) list.bottomMargin = listMargin

    // ---- Upload: the system picker ----------------------------------------------------------------
    TaosButton {
        id: upload
        objectName: "filesUpload"
        x: root.width - width - Look.space5; y: Look.space2   // until it has a place in the top bar
        Layout.alignment: Qt.AlignVCenter
        visible: root.active
        enabled: root.usable
        glyph: "upload"
        text: root.narrow ? "" : qsTr("Upload")
        accessibleName: qsTr("Upload files to %1").arg(root.engine && root.engine.path !== "" ? root.engine.path : qsTr("the %1").arg(root.engine ? root.engine.placeName.replace("this ", "") : "folder"))
        implicitWidth: root.narrow ? Look.minHit : implicitContentWidth + 24
        implicitHeight: root.narrow ? Look.minHit : 34
        onClicked: picker.open()
    }
    D.FileDialog {
        id: picker
        title: qsTr("Choose files to upload")
        fileMode: D.FileDialog.OpenFiles
        onAccepted: root.add(selectedFiles)
    }

    // ---- dropping files on the list or on a folder row ------------------------------------------------
    DropArea {
        id: drops
        anchors.fill: parent
        enabled: root.usable
        keys: ["text/uri-list"]
        property bool over: false
        property Item row: null          // the folder row under the pointer, if any
        readonly property string folder: row ? root.join(row.name) : (root.engine ? root.engine.path : "")
        readonly property string where: folder === "" ? qsTr("Files") : folder
        function follow(x, y) {
            row = null
            if (!root.list || !root.list.visible)
                return
            const p = drops.mapToItem(root.list, x, y)
            const at = root.list.indexAt(p.x + root.list.contentX, p.y + root.list.contentY)
            const item = at >= 0 ? root.list.itemAtIndex(at) : null
            row = item && item.isDir ? item : null
        }
        onEntered: (drag) => {
            if (!drag.hasUrls) { drag.accepted = false; return }
            drag.accept(Qt.CopyAction)
            over = true
            follow(drag.x, drag.y)
        }
        onPositionChanged: (drag) => follow(drag.x, drag.y)
        onExited: { over = false; row = null }
        onDropped: (drop) => {
            const folder = drops.folder
            over = false
            row = null
            if (!drop.hasUrls)
                return
            drop.accept(Qt.CopyAction)
            root.addTo(folder, drop.urls)
        }

        // the whole list when the files go into the folder shown
        Rectangle {
            objectName: "dropTarget-list"
            anchors.fill: parent
            anchors.margins: Look.space1
            visible: drops.over && drops.row === null
            radius: Look.radiusCard
            color: Look.tint(Look.accent, 0.06)
            border.width: 2
            border.color: Look.accent
        }
        // the folder row they go into
        Rectangle {
            objectName: drops.row ? "dropTarget-" + drops.row.name : "dropTarget"
            visible: drops.over && drops.row !== null
            readonly property point at: drops.row ? drops.row.mapToItem(drops, 0, 0) : Qt.point(0, 0)
            x: at.x + Look.space3; y: at.y
            width: drops.row ? drops.row.width - 2 * Look.space3 : 0
            height: drops.row ? drops.row.height : 0
            radius: Look.radiusControl
            color: Look.tint(Look.accent, 0.14)
            border.width: 2
            border.color: Look.accent
        }
        // and it is said in words, not only by colour
        Rectangle {
            visible: drops.over
            anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom
                      bottomMargin: Look.space4 + (bar.visible ? bar.height + Look.space2 : 0) }
            width: Math.min(caption.implicitWidth + 2 * Look.space4, parent.width - 2 * Look.space4)
            height: caption.implicitHeight + 2 * Look.space2
            radius: height / 2
            color: Look.accent
            RowLayout {
                id: caption
                anchors.centerIn: parent
                width: Math.min(implicitWidth, parent.width - 2 * Look.space4)
                spacing: Look.space2
                Glyph { name: "upload"; size: 16; stroke: 2; color: Look.accentText }
                TaosText {
                    objectName: "dropCaption"
                    text: qsTr("Drop to upload to %1").arg(drops.where)
                    color: Look.accentText
                    font.pixelSize: Look.body
                    font.weight: Font.Medium
                    elide: Text.ElideMiddle
                    Layout.maximumWidth: root.width - 6 * Look.space4
                    Accessible.role: Accessible.StaticText
                    Accessible.name: text
                }
            }
        }
    }
    function join(name) { return root.engine && root.engine.path !== "" ? root.engine.path + "/" + name : name }

    // ---- the queue ----------------------------------------------------------------------------------------
    TransferBar {
        id: bar
        uploads: root.uploads
        narrow: root.narrow
        visible: root.active && root.uploads.count > 0
        readonly property int edge: root.narrow ? Look.space2 : Look.space5
        // above the totals line, at the right on a desktop and across the page on a phone
        anchors { bottom: parent.bottom; right: parent.right; rightMargin: edge
                  bottomMargin: (root.footer && root.footer.visible ? root.footer.height + 2 * Look.space2 : 0) + Look.space2 }
        width: root.narrow ? parent.width - 2 * edge : Math.min(parent.width - 2 * edge, 440)
        onVisibleChanged: root.makeRoom()
        onHeightChanged: root.makeRoom()
    }

    // what the queue needs said goes into the page's notice
    function passNotice() {
        if (root.active && root.engine && root.uploads.notice !== "") {
            root.engine.say(root.uploads.notice)
            root.uploads.say("")
        }
    }
    Connections {
        target: root.uploads
        function onNoticeChanged() { root.passNotice() }
    }
    onActiveChanged: passNotice()

    // ---- a name that is there already: Replace, Keep both or Skip ----------------------------------------
    readonly property var question: uploads.question
    readonly property bool asking: active && question.id !== undefined
    onAskingChanged: asking ? ask.open() : ask.close()
    function answer(choice) { if (question.id !== undefined) uploads.answer(question.id, choice) }

    C.Popup {
        id: ask
        parent: C.Overlay.overlay
        modal: true
        dim: true
        focus: true
        closePolicy: C.Popup.NoAutoClose   // Escape is Skip, below
        width: root.narrow ? (parent ? parent.width : 390) : Math.min(460, (parent ? parent.width : 460) - 2 * Look.space5)
        x: root.narrow || !parent ? 0 : (parent.width - width) / 2
        y: !parent ? 0 : root.narrow ? parent.height - height : (parent.height - height) / 3
        padding: Look.space5
        bottomPadding: root.narrow ? Look.space6 : Look.space5
        C.Overlay.modal: Rectangle { color: Look.scrim }
        background: Rectangle { objectName: "uploadAsk"; radius: Look.radiusCard; color: Look.raised; border.width: 1; border.color: Look.hairline }
        onOpened: keep.forceActiveFocus()
        contentItem: FocusScope {
            implicitHeight: askColumn.implicitHeight
            Accessible.role: Accessible.Dialog
            Accessible.name: title.text
            Keys.onEscapePressed: root.answer("skip")
            ColumnLayout {
                id: askColumn
                anchors { left: parent.left; right: parent.right }
                spacing: Look.space3
                TaosText {
                    id: title
                    Layout.fillWidth: true
                    text: qsTr("%1 is already in %2").arg(root.question.name || "").arg(root.question.place || "")
                    wrapMode: Text.Wrap
                    font.pixelSize: Look.title
                    font.weight: Font.DemiBold
                    Accessible.role: Accessible.Heading
                    Accessible.name: text
                }
                TaosText {
                    Layout.fillWidth: true
                    text: qsTr("Replace it with yours, keep both (yours is saved as %1), or skip this file.").arg(root.question.freeName || "")
                    wrapMode: Text.Wrap
                    color: Look.textSecondary
                    font.pixelSize: Look.body
                    Accessible.role: Accessible.StaticText
                    Accessible.name: text
                }
                GridLayout {
                    Layout.fillWidth: true
                    Layout.topMargin: Look.space2
                    columns: root.narrow ? 1 : 4
                    rowSpacing: Look.space2
                    columnSpacing: Look.space2
                    TaosButton {
                        id: keep
                        objectName: "uploadKeepBoth"
                        Layout.row: 0; Layout.column: root.narrow ? 0 : 3
                        Layout.fillWidth: root.narrow
                        implicitHeight: root.narrow ? Look.minHit : 34
                        variant: "primary"
                        text: qsTr("Keep both")
                        onClicked: root.answer("keep")
                        KeyNavigation.tab: replace
                    }
                    TaosButton {
                        id: replace
                        objectName: "uploadReplace"
                        Layout.row: root.narrow ? 1 : 0; Layout.column: root.narrow ? 0 : 2
                        Layout.fillWidth: root.narrow
                        implicitHeight: root.narrow ? Look.minHit : 34
                        variant: "danger"
                        text: qsTr("Replace")
                        accessibleName: qsTr("Replace the file in the folder")
                        onClicked: root.answer("replace")
                        KeyNavigation.tab: skip
                    }
                    Item { visible: !root.narrow; Layout.row: 0; Layout.column: 1; Layout.fillWidth: true }
                    TaosButton {
                        id: skip
                        objectName: "uploadSkip"
                        Layout.row: root.narrow ? 2 : 0; Layout.column: 0
                        Layout.fillWidth: root.narrow
                        implicitHeight: root.narrow ? Look.minHit : 34
                        variant: root.narrow ? "ghost" : "default"
                        text: qsTr("Skip")
                        accessibleName: qsTr("Skip this file")
                        onClicked: root.answer("skip")
                        KeyNavigation.tab: keep
                    }
                }
            }
        }
    }
}
