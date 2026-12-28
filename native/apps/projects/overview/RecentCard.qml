// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Projects 1.0

// What just happened: the last 20 activity rows as plain sentences. A row about a card opens that card.
Item {
    id: root
    objectName: "recentCard"
    property bool ready: true
    property var context: null
    property bool narrow: false
    property var board: null
    property string titlesEncoded: ""

    implicitWidth: 320
    width: parent && parent.width > 0 ? parent.width : implicitWidth
    implicitHeight: panel.implicitHeight
    Accessible.role: Accessible.Pane
    Accessible.name: qsTr("What just happened")

    function page() {
        let p = parent
        while (p) {
            if (p.objectName === "overviewTab")
                return p
            p = p.parent
        }
        return null
    }
    function openBoard() {
        const p = page()
        if (p)
            p.tabRequested("board")
    }
    function openCard(id) {
        const p = page()
        if (!p || !id)
            return
        if (p.board)
            p.board.selectCard(id)
        p.tabRequested("board")
    }
    function pushTitles() {
        const b = root.board
        if (!b)
            return
        const map = {}
        const rows = engine.recent
        for (let i = 0; i < rows.length; i++) {
            const id = rows[i].cardId
            if (!id)
                continue
            const info = b.cardInfo(id)
            if (info && info.title)
                map[id] = info.title
        }
        const encoded = JSON.stringify(map)
        if (encoded === root.titlesEncoded)
            return
        root.titlesEncoded = encoded
        engine.setCardTitles(map)
    }
    Component.onCompleted: {
        const p = page()
        if (p) {
            narrow = Qt.binding(() => p.narrow === true)
            board = p.board
            engine.personId = Qt.binding(() => root.board ? root.board.currentUserId : "")
            engine.active = Qt.binding(() => p.active === true)
        }
        pushTitles()
    }

    OverviewPeople {
        id: engine
        objectName: "recentEngine"
        wantPeople: false
        wantRecent: true
        projectId: root.context ? root.context.projectId : ""
        active: true
    }
    Connections {
        target: engine
        function onRecentChanged() { root.pushTitles() }
    }
    Connections {
        target: root.board
        function onCountsChanged() { root.pushTitles() }
    }

    Item {
        id: announcer
        Accessible.role: Accessible.AlertMessage
        Accessible.name: engine.recentError !== "" ? engine.recentError : engine.namesNote
    }
    Connections {
        target: engine
        function onAnnouncement(words) { if (words !== "") announcer.Accessible.announce(words) }
    }

    Rectangle {
        id: panel
        anchors.left: parent.left
        anchors.right: parent.right
        implicitHeight: body.implicitHeight + Look.space4 * 2
        radius: Look.radiusCard
        color: Look.card
        border.color: Look.hairline
        border.width: 1

        ColumnLayout {
            id: body
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: Look.space4
            spacing: Look.space3

            TaosText {
                objectName: "recentTitle"
                text: qsTr("What just happened")
                color: Look.text
                font.pixelSize: Look.cardTitle
                font.weight: Font.DemiBold
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }

            ColumnLayout {
                objectName: "recentLoading"
                visible: engine.recentState === "loading" || engine.recentState === "none"
                Layout.fillWidth: true
                spacing: Look.space3
                Accessible.role: Accessible.ProgressBar
                Accessible.name: qsTr("Loading what just happened")
                Repeater {
                    model: 4
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: Look.space1
                        Skeleton { implicitWidth: 180; implicitHeight: 12; Layout.fillWidth: true }
                        Skeleton { implicitWidth: 120; implicitHeight: 10 }
                    }
                }
            }

            ColumnLayout {
                visible: engine.recentState === "empty"
                Layout.fillWidth: true
                spacing: Look.space3
                EmptyState {
                    objectName: "recentEmpty"
                    Layout.fillWidth: true
                    glyph: "history"
                    title: qsTr("Nothing has happened yet")
                    detail: qsTr("The latest events on this project will show up here.")
                }
                TaosButton {
                    objectName: "recentOpenBoard"
                    text: qsTr("Open the board")
                    Layout.alignment: Qt.AlignHCenter
                    Layout.preferredHeight: root.narrow ? Look.minHit : implicitHeight
                    Layout.minimumWidth: root.narrow ? Look.minHit : implicitWidth
                    Accessible.role: Accessible.Button
                    Accessible.name: text
                    onClicked: root.openBoard()
                }
            }

            ColumnLayout {
                visible: engine.recentState === "error"
                Layout.fillWidth: true
                spacing: Look.space3
                EmptyState {
                    objectName: "recentError"
                    Layout.fillWidth: true
                    glyph: "wifi-off"
                    tone: "warning"
                    title: qsTr("What just happened could not be loaded")
                    detail: engine.recentError
                }
                TaosButton {
                    objectName: "recentRetry"
                    text: qsTr("Try again")
                    Layout.alignment: Qt.AlignHCenter
                    Layout.preferredHeight: root.narrow ? Look.minHit : implicitHeight
                    Layout.minimumWidth: root.narrow ? Look.minHit : implicitWidth
                    Accessible.role: Accessible.Button
                    Accessible.name: text
                    onClicked: engine.retry()
                }
            }

            EmptyState {
                objectName: "recentRefused"
                visible: engine.recentState === "refused"
                Layout.fillWidth: true
                glyph: "lock"
                title: qsTr("This project is not available")
                detail: engine.recentError
            }

            TaosText {
                objectName: "recentNamesNote"
                visible: engine.namesNote !== "" && engine.recentState === "ready"
                text: engine.namesNote
                color: Look.textSecondary
                font.pixelSize: Look.small
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                Accessible.role: Accessible.StaticText
                Accessible.name: text
            }

            ListView {
                id: recentList
                objectName: "recentList"
                visible: engine.recentState === "ready"
                Layout.fillWidth: true
                Layout.preferredHeight: visible ? Math.max(contentHeight, count * (root.narrow ? Look.minHit : 44)) : 0
                height: Layout.preferredHeight
                interactive: false
                clip: true
                keyNavigationEnabled: true
                model: engine.recent
                Accessible.role: Accessible.List
                Accessible.name: qsTr("What just happened")

                delegate: C.ItemDelegate {
                    id: row
                    required property var modelData
                    required property int index
                    objectName: "recentRow"
                    property string sentence: modelData.sentence
                    property string cardId: modelData.cardId || ""
                    property bool opens: modelData.opens === true
                    width: ListView.view ? ListView.view.width : implicitWidth
                    height: Math.max(root.narrow ? Look.minHit : 44, line.implicitHeight + Look.space2)
                    implicitHeight: height
                    padding: 0
                    leftPadding: Look.space2
                    rightPadding: Look.space2
                    focusPolicy: Qt.StrongFocus
                    activeFocusOnTab: true
                    hoverEnabled: row.opens
                    Accessible.role: Accessible.ListItem
                    Accessible.name: row.sentence
                    Accessible.description: row.opens ? qsTr("Opens the card") : ""

                    onClicked: if (row.opens) root.openCard(row.cardId)
                    Keys.onReturnPressed: (event) => { if (row.opens) root.openCard(row.cardId); else event.accepted = false }
                    Keys.onEnterPressed: (event) => { if (row.opens) root.openCard(row.cardId); else event.accepted = false }
                    Keys.onEscapePressed: (event) => { event.accepted = false }

                    background: Rectangle {
                        color: !row.opens ? "transparent" : row.down ? Look.pressed : row.hovered ? Look.hover : "transparent"
                        radius: Look.radiusControl
                    }
                    Rectangle {
                        objectName: "focusRing"
                        anchors.fill: parent
                        radius: Look.radiusControl
                        color: "transparent"
                        border.width: row.activeFocus ? 2 : 0
                        border.color: Look.focusRing
                        visible: row.activeFocus
                    }
                    contentItem: RowLayout {
                        id: line
                        spacing: Look.space2
                        TaosText {
                            text: row.sentence
                            color: Look.text
                            font.pixelSize: Look.body
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                        }
                        Glyph {
                            visible: row.opens
                            name: "chevron-right"
                            size: 14
                            color: Look.textTertiary
                            Layout.alignment: Qt.AlignVCenter
                        }
                    }
                }
            }
        }
    }
}
