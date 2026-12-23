// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Projects 1.0

// The Timeline tab: cards over time, the past only. It shows the range the person chose (week, month,
// quarter, today), asks the controller for the range with updated_since and pages back with before, and
// draws each card as a bar from the claim to the close (open work runs to now), with marks for created,
// claimed and closed. A card that was never claimed shows its marks only, never an invented bar.
// On a phone the same rows are a plain list, one column, with no sideways scroll.
Item {
    id: root
    required property var context   // ProjectContext: the project this page is about
    required property var board     // BoardEngine: to open a card on the board
    required property bool narrow   // phone layout
    required property bool mid      // middle-width window
    required property bool active   // false while another tab shows: the engine does no work then
    required property var startupArgs
    objectName: "timelineTab"

    TimelineEngine {
        id: engine
        objectName: "timelineEngine"
        projectId: context.projectId
        narrow: root.narrow
        active: root.active
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: root.mid ? Look.space5 : Look.space4
        spacing: Look.space4

        // ---- the range, and where the cards came from ------------------------------------------------
        RowLayout {
            Layout.fillWidth: true
            spacing: Look.space3

            TaosText {
                text: qsTr("Timeline")
                font.pixelSize: Look.pageTitle
                font.weight: Font.DemiBold
                Accessible.role: Accessible.StaticText
                Accessible.name: qsTr("Timeline")
            }
            Item { Layout.fillWidth: true }
            TaosButton {
                objectName: "rangeToday"
                text: qsTr("Today")
                onClicked: engine.setRange("today")
            }
            TaosButton {
                objectName: "rangeWeek"
                text: qsTr("This week")
                highlighted: engine.range === "week"
                onClicked: engine.setRange("week")
            }
            TaosButton {
                objectName: "rangeMonth"
                text: qsTr("This month")
                highlighted: engine.range === "month"
                onClicked: engine.setRange("month")
            }
            TaosButton {
                objectName: "rangeQuarter"
                text: qsTr("This quarter")
                highlighted: engine.range === "quarter"
                onClicked: engine.setRange("quarter")
            }
        }

        TaosText {
            objectName: "rangeNote"
            text: engine.cappedText
            color: Look.warning
            font.pixelSize: Look.small
            visible: engine.capped
            wrapMode: Text.WordWrap
            Layout.fillWidth: true
            Accessible.role: Accessible.StaticText
            Accessible.name: text
        }
    }

    // ---- the rows -------------------------------------------------------------------------------
    Loader {
        anchors.fill: parent
        anchors.topMargin: Look.space2
        active: engine.state === "ready"
        sourceComponent: root.rowsList
    }

    Component {
        id: rowsList
        Item {
            id: listRoot
            objectName: "timelineList"
            anchors.fill: parent

            // one column on a phone, a grouped list on a desktop: the same rows either way
            ListView {
                id: list
                objectName: "timelineRows"
                anchors.fill: parent
                model: engine.rows
                spacing: Look.space2
                clip: true
                C.ScrollBar.vertical: C.ScrollBar { policy: C.ScrollBar.AsNeeded }

                delegate: TimelineRow {
                    required property var modelData
                    row: modelData
                    narrow: root.narrow
                    selected: engine.selectedId === modelData.id
                    objectName: "timelineRow-" + modelData.id
                    onActivated: (id) => {
                        engine.select(id)
                        if (root.narrow)
                            detailPage.visible = true
                        else
                            root.board.selectCard(id)
                    }
                }

                Keys.onPressed: (e) => {
                    const rows = engine.rows
                    if (rows.length === 0)
                        return
                    let i = engine.selectedId === "" ? 0 : rows.findIndex(r => r.id === engine.selectedId)
                    if (e.key === Qt.Key_Down || e.key === Qt.Key_Right) {
                        if (i < 0) i = 0
                        i = Math.min(rows.length - 1, i + 1)
                        engine.select(rows[i].id)
                        list.positionViewAtIndex(i, ListView.Contain)
                        e.accept()
                    } else if (e.key === Qt.Key_Up || e.key === Qt.Key_Left) {
                        if (i < 0) i = 0
                        i = Math.max(0, i - 1)
                        engine.select(rows[i].id)
                        list.positionViewAtIndex(i, ListView.Contain)
                        e.accept()
                    } else if ((e.key === Qt.Key_Return || e.key === Qt.Key_Enter) && i >= 0) {
                        const r = rows[i]
                        engine.select(r.id)
                        if (root.narrow)
                            detailPage.visible = true
                        else
                            root.board.selectCard(r.id)
                        e.accept()
                    }
                }
            }

            // the cap, said in words, under the list
            TaosText {
                id: cappedNote
                visible: engine.capped
                text: engine.cappedText
                color: Look.warning
                font.pixelSize: Look.small
                wrapMode: Text.WordWrap
                Layout.fillWidth: true
                anchors.top: list.bottom
                anchors.topMargin: Look.space2
                Accessible.role: Accessible.StaticText
                Accessible.name: text
            }

            // the empty range: one clear action, and it says the range is empty, not that there is nothing
            EmptyState {
                id: emptyState
                anchors.centerIn: parent
                visible: engine.state === "ready" && engine.rows.length === 0
                glyph: "clock"
                title: qsTr("No cards in this range")
                detail: qsTr("This range has no cards. Try a wider range, or move the range with the arrow keys.")
                tone: "neutral"
            }

            // loading: the shape of the rows, so the page does not jump
            ColumnLayout {
                anchors.centerIn: parent
                visible: engine.state === "loading"
                spacing: Look.space3
                Skeleton {
                    objectName: "timelineSkeleton"
                    width: Math.min(parent ? parent.width : Look.space6 * 10, Look.space6 * 10)
                    height: Look.space6 * 2
                    radius: Look.radiusCard
                }
                Skeleton {
                    width: Math.min(parent ? parent.width : Look.space4 * 15, Look.space4 * 15)
                    height: Look.space6
                    radius: Look.radiusCard
                }
            }
        }
    }

    // ---- a page that said no, or cannot be reached -------------------------------------------------
    Item {
        anchors.fill: parent
        visible: engine.state === "refused" || engine.state === "error"
        ColumnLayout {
            anchors.centerIn: parent
            spacing: Look.space3
            EmptyState {
                glyph: engine.state === "refused" ? "lock" : "wifi-off"
                title: engine.state === "refused" ? qsTr("This project is not yours to read")
                                                  : qsTr("The timeline is not available")
                detail: engine.errorText
                tone: engine.state === "refused" ? "warning" : "danger"
            }
            TaosButton {
                objectName: "timelineRetry"
                text: qsTr("Try again")
                onClicked: engine.refresh()
            }
        }
    }

    // ---- the phone: the card, as a page with a Back -------------------------------------------------
    Rectangle {
        id: detailPage
        anchors.fill: parent
        visible: root.narrow && engine.selectedId !== ""
        color: Look.ground
        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 16
            spacing: Look.space3
            RowLayout {
                Layout.fillWidth: true
                TaosButton {
                    objectName: "timelineBack"
                    text: qsTr("Back")
                    onClicked: {
                        engine.clearSelection()
                        detailPage.visible = false
                    }
                }
                Item { Layout.fillWidth: true }
            }
            TaosText {
                text: (engine.selected && engine.selected.title) ? String(engine.selected.title) : ""
                font.pixelSize: Look.heading
                font.weight: Font.DemiBold
                wrapMode: Text.WordWrap
                Layout.fillWidth: true
                Accessible.role: Accessible.StaticText
                Accessible.name: text
            }
            TaosText {
                text: engine.selected
                      ? (String(engine.selected.who || "") + ", " + String(engine.selected.what || ""))
                      : ""
                color: Look.textSecondary
                font.pixelSize: Look.body
                wrapMode: Text.WordWrap
                Layout.fillWidth: true
            }
            TaosButton {
                objectName: "timelineOpenCard"
                text: qsTr("Open on the board")
                Layout.fillWidth: true
                onClicked: {
                    root.board.selectCard(engine.selected.id)
                    engine.clearSelection()
                    detailPage.visible = false
                }
            }
        }
    }

    Keys.onPressed: (e) => {
        if (!root.active)
            return
        const rows = engine.rows
        if (rows.length === 0)
            return
        if (e.key === Qt.Key_Left) {
            engine.moveRange(-1)
            e.accept()
        } else if (e.key === Qt.Key_Right) {
            engine.moveRange(1)
            e.accept()
        } else if (e.key === Qt.Key_Escape) {
            engine.clearSelection()
            if (root.narrow)
                detailPage.visible = false
            e.accept()
        }
    }
}
