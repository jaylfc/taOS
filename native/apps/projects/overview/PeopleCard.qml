// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Projects 1.0

// Who does the work: claims and closes per person, from the last 500 board events. A table, no chart.
Item {
    id: root
    objectName: "peopleCard"
    property bool ready: true
    property var context: null
    property bool narrow: false

    implicitWidth: 320
    width: parent && parent.width > 0 ? parent.width : implicitWidth
    implicitHeight: panel.implicitHeight
    Accessible.role: Accessible.Pane
    Accessible.name: qsTr("Who does the work")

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
    Component.onCompleted: {
        const p = page()
        if (!p)
            return
        narrow = Qt.binding(() => p.narrow === true)
        engine.active = Qt.binding(() => p.active === true)
        engine.personId = Qt.binding(() => p.board ? p.board.currentUserId : "")
    }

    OverviewPeople {
        id: engine
        objectName: "peopleEngine"
        wantPeople: true
        wantRecent: false
        projectId: root.context ? root.context.projectId : ""
        active: true
    }

    Item {
        id: announcer
        Accessible.role: Accessible.AlertMessage
        Accessible.name: engine.peopleError !== "" ? engine.peopleError : engine.namesNote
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
                objectName: "peopleTitle"
                text: qsTr("Who does the work")
                color: Look.text
                font.pixelSize: Look.cardTitle
                font.weight: Font.DemiBold
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
            TaosText {
                objectName: "peopleNote"
                text: qsTr("From the last 500 board events.")
                color: Look.textSecondary
                font.pixelSize: Look.small
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                visible: engine.peopleState === "ready" || engine.peopleState === "empty"
                Accessible.role: Accessible.StaticText
                Accessible.name: text
            }

            ColumnLayout {
                objectName: "peopleLoading"
                visible: engine.peopleState === "loading" || engine.peopleState === "none"
                Layout.fillWidth: true
                spacing: Look.space3
                Accessible.role: Accessible.ProgressBar
                Accessible.name: qsTr("Loading who does the work")
                Repeater {
                    model: 4
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Look.space3
                        Skeleton { implicitWidth: 120; implicitHeight: 12; Layout.fillWidth: true }
                        Skeleton { implicitWidth: 36; implicitHeight: 12 }
                        Skeleton { implicitWidth: 36; implicitHeight: 12 }
                    }
                }
            }

            ColumnLayout {
                visible: engine.peopleState === "empty"
                Layout.fillWidth: true
                spacing: Look.space3
                EmptyState {
                    objectName: "peopleEmpty"
                    Layout.fillWidth: true
                    glyph: "users"
                    title: qsTr("No one has moved a card")
                    detail: qsTr("Claims and closes from the last 500 board events will show up here.")
                }
                TaosButton {
                    objectName: "peopleOpenBoard"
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
                visible: engine.peopleState === "error"
                Layout.fillWidth: true
                spacing: Look.space3
                EmptyState {
                    objectName: "peopleError"
                    Layout.fillWidth: true
                    glyph: "wifi-off"
                    tone: "warning"
                    title: qsTr("Who does the work could not be loaded")
                    detail: engine.peopleError
                }
                TaosButton {
                    objectName: "peopleRetry"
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
                objectName: "peopleRefused"
                visible: engine.peopleState === "refused"
                Layout.fillWidth: true
                glyph: "lock"
                title: qsTr("This project is not available")
                detail: engine.peopleError
            }

            TaosText {
                objectName: "peopleNamesNote"
                visible: engine.namesNote !== "" && engine.peopleState === "ready"
                text: engine.namesNote
                color: Look.textSecondary
                font.pixelSize: Look.small
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                Accessible.role: Accessible.StaticText
                Accessible.name: text
            }

            ColumnLayout {
                visible: engine.peopleState === "ready"
                Layout.fillWidth: true
                spacing: Look.space2

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Look.space3
                    TaosText {
                        text: qsTr("Person")
                        color: Look.textSecondary
                        font.pixelSize: Look.small
                        font.weight: Font.DemiBold
                        Layout.fillWidth: true
                        Accessible.role: Accessible.ColumnHeader
                        Accessible.name: text
                    }
                    TaosText {
                        text: qsTr("Claims")
                        color: Look.textSecondary
                        font.pixelSize: Look.small
                        font.weight: Font.DemiBold
                        Layout.preferredWidth: 64
                        horizontalAlignment: Text.AlignRight
                        Accessible.role: Accessible.ColumnHeader
                        Accessible.name: text
                    }
                    TaosText {
                        text: qsTr("Closes")
                        color: Look.textSecondary
                        font.pixelSize: Look.small
                        font.weight: Font.DemiBold
                        Layout.preferredWidth: 64
                        horizontalAlignment: Text.AlignRight
                        Accessible.role: Accessible.ColumnHeader
                        Accessible.name: text
                    }
                }
                Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Look.hairline }

                ListView {
                    id: peopleList
                    objectName: "peopleList"
                    Layout.fillWidth: true
                    Layout.preferredHeight: Math.max(contentHeight, count * (root.narrow ? Look.minHit : 44))
                    height: Layout.preferredHeight
                    interactive: false
                    clip: true
                    keyNavigationEnabled: false
                    model: engine.people
                    // The rows do nothing: the table is one Tab stop (the current row) and the arrows move inside it.
                    // The focus moves first and takes currentIndex with it: an item holding the focus cannot stop
                    // being a Tab stop.
                    function move(by) {
                        const item = itemAtIndex(Math.max(0, Math.min(count - 1, currentIndex + by)))
                        if (item)
                            item.forceActiveFocus(Qt.TabFocusReason)
                    }
                    Accessible.role: Accessible.Table
                    Accessible.name: qsTr("Who does the work")

                    delegate: C.ItemDelegate {
                        id: row
                        required property var modelData
                        required property int index
                        objectName: "peopleRow"
                        property string memberName: modelData.name
                        property int claims: modelData.claims
                        property int closes: modelData.closes
                        property string claimsText: modelData.claimsText
                        property string closesText: modelData.closesText
                        width: ListView.view ? ListView.view.width : implicitWidth
                        height: Math.max(root.narrow ? Look.minHit : 44, line.implicitHeight + Look.space2)
                        implicitHeight: height
                        padding: 0
                        focusPolicy: ListView.isCurrentItem ? Qt.StrongFocus : Qt.ClickFocus
                        activeFocusOnTab: ListView.isCurrentItem
                        onActiveFocusChanged: if (activeFocus) peopleList.currentIndex = index
                        Keys.onUpPressed: peopleList.move(-1)
                        Keys.onDownPressed: peopleList.move(1)
                        Accessible.role: Accessible.Row
                        Accessible.name: qsTr("%1, %2 claims, %3 closes").arg(memberName).arg(claimsText).arg(closesText)

                        background: Rectangle {
                            color: row.activeFocus ? Look.hover : "transparent"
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
                            spacing: Look.space3
                            TaosText {
                                text: row.memberName
                                color: Look.text
                                font.pixelSize: Look.body
                                font.weight: Font.DemiBold
                                Layout.fillWidth: true
                                elide: Text.ElideRight
                            }
                            TaosText {
                                text: row.claimsText
                                color: Look.text
                                font.pixelSize: Look.body
                                Layout.preferredWidth: 64
                                horizontalAlignment: Text.AlignRight
                            }
                            TaosText {
                                text: row.closesText
                                color: Look.text
                                font.pixelSize: Look.body
                                Layout.preferredWidth: 64
                                horizontalAlignment: Text.AlignRight
                            }
                        }
                    }
                }
            }
        }
    }
}
