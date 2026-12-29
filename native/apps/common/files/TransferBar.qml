// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// The files going in, one row each: the name, where it goes and what is happening (waiting, checking, sending,
// done, failed, cancelled or skipped), with Cancel and Try again on the row they belong to. The client gives no
// progress, so there is no percentage. Shown only while the queue has rows.
C.Pane {
    id: root
    required property var uploads   // UploadsEngine
    property bool narrow: false
    objectName: "transferBar"
    padding: Look.space3
    focusPolicy: Qt.NoFocus
    Accessible.role: Accessible.Grouping
    Accessible.name: qsTr("Uploads")
    readonly property int rowHeight: narrow ? 60 : 48

    background: Rectangle {
        radius: Look.radiusCard
        color: Look.raised
        border.width: 1
        border.color: Look.hairline
    }

    // the queue's state changes are said
    readonly property string summary: uploads.summary
    onSummaryChanged: if (summary !== "") head.Accessible.announce(summary)

    contentItem: ColumnLayout {
        spacing: Look.space2
        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space2
            Glyph { name: "upload"; size: 16; stroke: 1.8; color: Look.textSecondary }
            TaosText {
                id: head
                objectName: "transferSummary"
                Layout.fillWidth: true
                text: root.summary
                elide: Text.ElideRight
                font.pixelSize: Look.body
                font.weight: Font.DemiBold
                Accessible.role: Accessible.StaticText
                Accessible.name: text
            }
            TaosButton {
                objectName: "transferClear"
                visible: root.uploads.finished > 0
                variant: "ghost"
                text: qsTr("Clear")
                accessibleName: qsTr("Clear finished uploads")
                implicitHeight: root.narrow ? Look.minHit : 30
                onClicked: root.uploads.clearFinished()
            }
        }
        ListView {
            id: list
            objectName: "transferList"
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(contentHeight, root.rowHeight * (root.narrow ? 3 : 4))
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            activeFocusOnTab: true
            keyNavigationEnabled: true
            currentIndex: -1
            model: root.uploads.rows
            Accessible.role: Accessible.List
            Accessible.name: qsTr("Files being uploaded")
            C.ScrollBar.vertical: TaosScrollBar {}
            onCountChanged: positionViewAtEnd()
            onActiveFocusChanged: if (activeFocus && currentIndex < 0 && count > 0) currentIndex = 0
            // Return tries the current row again, Delete cancels it
            Keys.onReturnPressed: if (currentItem && currentItem.canRetry) root.uploads.retry(currentItem.rowId)
            Keys.onEnterPressed: if (currentItem && currentItem.canRetry) root.uploads.retry(currentItem.rowId)
            Keys.onDeletePressed: if (currentItem && currentItem.canCancel) root.uploads.cancel(currentItem.rowId)
            delegate: Item {
                id: row
                required property int index
                required property var model
                readonly property int rowId: model.id
                readonly property string name: model.name
                readonly property string phase: model.state
                readonly property string detail: model.detail
                readonly property bool canCancel: model.canCancel
                readonly property bool canRetry: model.canRetry
                // the ring only while the list itself has the keys, not after a click on a row's button
                readonly property bool current: ListView.isCurrentItem && list.Window.activeFocusItem === list
                objectName: "transfer-" + name
                width: list.width
                height: root.rowHeight
                Accessible.role: Accessible.ListItem
                Accessible.name: qsTr("%1, %2").arg(name).arg(detail)
                Rectangle {
                    anchors.fill: parent
                    anchors.margins: 2
                    radius: Look.radiusControl
                    color: "transparent"
                    border.width: row.current ? 2 : 0
                    border.color: Look.focusRing
                }
                RowLayout {
                    anchors { fill: parent; leftMargin: Look.space2; rightMargin: Look.space2 }
                    spacing: Look.space3
                    Glyph {
                        // the state has its own picture and words, never only a colour
                        name: row.phase === "done" ? "check-circle" : row.phase === "failed" ? "alert"
                              : row.phase === "asking" ? "info" : row.phase === "cancelled" || row.phase === "skipped" ? "minus"
                              : row.phase === "waiting" ? "clock" : "upload"
                        size: 18; stroke: 1.8
                        color: row.phase === "done" ? Look.success : row.phase === "failed" ? Look.danger
                               : row.phase === "sending" || row.phase === "checking" || row.phase === "asking" ? Look.accent : Look.textTertiary
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 0
                        TaosText { text: row.name; Layout.fillWidth: true; elide: Text.ElideMiddle; font.pixelSize: Look.body }
                        TaosText {
                            text: row.detail
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                            font.pixelSize: Look.small
                            color: row.phase === "failed" ? Look.danger : Look.textSecondary
                        }
                    }
                    TaosButton {
                        objectName: "transferRetry-" + row.name
                        visible: row.canRetry
                        text: qsTr("Try again")
                        accessibleName: qsTr("Try %1 again").arg(row.name)
                        implicitHeight: root.narrow ? Look.minHit : 30
                        onClicked: root.uploads.retry(row.rowId)
                    }
                    TaosButton {
                        objectName: "transferCancel-" + row.name
                        visible: row.canCancel
                        variant: "ghost"
                        glyph: "x"
                        accessibleName: qsTr("Cancel %1").arg(row.name)
                        implicitWidth: root.narrow ? Look.minHit : 30
                        implicitHeight: root.narrow ? Look.minHit : 30
                        onClicked: root.uploads.cancel(row.rowId)
                    }
                }
                TapHandler { onTapped: list.currentIndex = row.index }
            }
        }
    }
}
