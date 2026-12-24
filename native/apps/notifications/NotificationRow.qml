// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos 1.0
import Taos.Apps 1.0
import "qrc:/taos/qml/Taos/Apps/Logic.js" as Logic

// One notification: picture, title, clock time and message, a dismiss button,
// and (for consent and sign-in rows) the shared action block.
Item {
    id: root
    required property var model
    required property var store
    required property int index
    property alias headerItem: header
    // Set by the list as it walks the rows. Empty means this row is not the first of its group.
    property string heading: ""

    readonly property bool unread: !model.read
    readonly property bool pinned: model.pinned === true || model.source === "auth_requests" || model.source === "agent_scope_requests"
    readonly property var rowData: model.data || null
    readonly property var consent: pinned ? Logic.consentPayload(rowData) : null
    readonly property var signIn: model.source === "auth_broker" ? Logic.signInPayload(rowData) : null
    readonly property bool hasTarget: store.targetFor(model.id).valid === true
    readonly property string agentName: Logic.notificationAgent({ data: rowData })
    readonly property var tile: Logic.notificationTile(model.source || "", model.level || "")
    readonly property bool phone: Look.phoneRoom(Window.width)
    readonly property string group: Logic.notificationGroup(pinned, model.timestamp, clockNow())
    readonly property string timeText: clockLabel()
    readonly property bool focusInside: focusWalk()

    signal focusNeighbour(int delta)

    // Format.tick is read so the clock and the group stay current as the minute moves.
    function clockNow() {
        var tick = Format.tick
        return tick >= 0 ? Date.now() : Date.now()
    }
    function clockLabel() {
        var when = Logic.clockTime(model.timestamp, clockNow())
        if (!when || !when.form)
            return ""
        if (when.form === "clock")
            return Qt.formatTime(new Date(Logic.toMillis(model.timestamp)), "HH:mm")
        if (when.form === "now")
            return qsTr("now")
        if (when.form === "yesterday")
            return qsTr("Yesterday")
        return when.text
    }
    function focusWalk() {
        var item = Window.activeFocusItem
        while (item) {
            if (item === root)
                return true
            item = item.parent
        }
        return false
    }
    function focusHeader() { header.forceActiveFocus(Qt.TabFocusReason) }

    width: parent ? parent.width : 400
    height: col.implicitHeight

    HoverHandler { id: rowHover }

    Column {
        id: col
        width: parent.width
        spacing: 8

        TaosText {
            objectName: "groupHeading"
            visible: root.heading !== ""
            width: parent.width
            leftPadding: 4
            topPadding: 6
            text: root.heading === "waiting" ? qsTr("Waiting for you")
                 : root.heading === "today" ? qsTr("Today")
                 : root.heading === "earlier" ? qsTr("Earlier") : ""
            font.pixelSize: Look.bodyLarge
            font.weight: Font.DemiBold
            color: Look.text
            Accessible.ignored: false
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }

        Rectangle {
            id: card
            width: parent.width
            height: body.implicitHeight + 28
            radius: 22
            color: Look.card

            ColumnLayout {
                id: body
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.leftMargin: 16
                anchors.rightMargin: 16
                anchors.topMargin: 14
                spacing: 10

                // The tap target: picture, title, time, message. One accessible button.
                Item {
                    id: header
                    objectName: "rowHeader"
                    Layout.fillWidth: true
                    implicitHeight: Math.max(44, textCol.implicitHeight, dismissBtn.implicitHeight)
                    activeFocusOnTab: true
                    Accessible.role: Accessible.Button
                    Accessible.name: root.model.title + ". " + root.model.message + ". "
                        + Format.relativeTime(root.model.timestamp, Format.tick) + ", " + root.model.source
                        + (root.unread ? ", unread" : "")
                    Accessible.description: root.hasTarget ? qsTr("Opens the related app") : ""
                    Accessible.onPressAction: root.store.activate(root.model.id)
                    Keys.onReturnPressed: root.store.activate(root.model.id)
                    Keys.onEnterPressed: root.store.activate(root.model.id)
                    Keys.onSpacePressed: root.store.activate(root.model.id)
                    Keys.onDownPressed: root.focusNeighbour(1)
                    Keys.onUpPressed: root.focusNeighbour(-1)
                    Keys.onDeletePressed: root.store.dismiss(root.model.id)
                    Keys.onPressed: (e) => {
                        if (e.key === Qt.Key_M && !(e.modifiers & ~Qt.ShiftModifier)) {
                            root.store.markRead(root.model.id)
                            e.accepted = true
                        }
                    }

                    Rectangle {
                        anchors.fill: parent
                        anchors.margins: -4
                        radius: 10
                        color: "transparent"
                        border.width: 2
                        border.color: Look.focusRing
                        visible: header.activeFocus
                    }
                    Item {
                        id: picture
                        width: 44
                        height: 44
                        anchors.left: parent.left
                        anchors.verticalCenter: parent.verticalCenter
                        Avatar {
                            visible: root.agentName !== ""
                            size: 44
                            filled: true
                            key: root.agentName
                            glyph: "bot"
                        }
                        Rectangle {
                            visible: root.agentName === ""
                            anchors.fill: parent
                            radius: 12
                            color: Look.fillHue(root.tile.hue)
                            Glyph {
                                anchors.centerIn: parent
                                name: root.tile.glyph
                                size: 22
                                color: Look.avatarInk
                            }
                        }
                    }
                    Column {
                        id: textCol
                        anchors.left: picture.right
                        anchors.leftMargin: 14
                        anchors.right: dismissBtn.left
                        anchors.rightMargin: 8
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 2
                        RowLayout {
                            width: textCol.width
                            spacing: 8
                            TaosText {
                                Layout.fillWidth: true
                                Layout.alignment: Qt.AlignVCenter
                                text: root.model.title
                                elide: Text.ElideRight
                                wrapMode: root.phone ? Text.WordWrap : Text.NoWrap
                                maximumLineCount: root.phone ? 2 : 1
                                font.pixelSize: Look.bodyLarge
                                font.weight: Font.DemiBold
                                color: Look.text
                            }
                            TaosText {
                                Layout.alignment: Qt.AlignVCenter
                                text: root.timeText
                                tabular: true
                                font.pixelSize: Look.small
                                font.weight: Font.Medium
                                color: Look.textTertiary
                            }
                            Rectangle {
                                visible: root.unread
                                Layout.alignment: Qt.AlignVCenter
                                Layout.preferredWidth: 8
                                Layout.preferredHeight: 8
                                Layout.minimumWidth: 8
                                Layout.maximumWidth: 8
                                Layout.minimumHeight: 8
                                Layout.maximumHeight: 8
                                width: 8
                                height: 8
                                radius: 4
                                color: Look.accent
                            }
                        }
                        TaosText {
                            visible: root.model.message !== ""
                            width: textCol.width
                            text: root.model.message
                            wrapMode: Text.WordWrap
                            maximumLineCount: 2
                            elide: Text.ElideRight
                            font.pixelSize: Look.body
                            color: Look.textSecondary
                        }
                    }
                    MouseArea {
                        id: headerMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            header.forceActiveFocus(Qt.MouseFocusReason)
                            root.store.activate(root.model.id)
                        }
                    }
                    RoundButton {
                        id: dismissBtn
                        z: 2
                        anchors.right: parent.right
                        // The button's reach extends 22 px past its box. 6 px here, with the
                        // card's 16 px padding, keeps that reach inside the row.
                        anchors.rightMargin: 6
                        anchors.verticalCenter: parent.verticalCenter
                        glyph: "x"
                        accessibleName: qsTr("Dismiss: %1").arg(root.model.title)
                        opacity: root.phone || rowHover.hovered || headerMouse.containsMouse || hovered || root.focusInside ? 1 : 0
                        onClicked: root.store.dismiss(root.model.id)
                    }
                }

                Loader {
                    id: consentLoader
                    active: root.consent !== null
                    visible: active
                    Layout.fillWidth: true
                    sourceComponent: ConsentCard {
                        width: consentLoader.width
                        requestId: root.consent.requestId
                        scopes: root.consent.scopes
                        requestedProjectId: root.consent.projectId
                        source: root.model.source
                        canonicalId: root.consent.canonicalId
                        humanDuration: root.consent.humanDuration
                        harness: root.consent.harness
                        agentLabel: root.consent.agent
                        onResolved: root.store.resolved(root.model.id)
                        onRefetchRequested: root.store.refresh()
                    }
                }
                Loader {
                    id: signInLoader
                    active: root.signIn !== null
                    visible: active
                    Layout.fillWidth: true
                    sourceComponent: SignInCard {
                        width: signInLoader.width
                        requestId: root.signIn.requestId
                        url: root.signIn.url
                        host: root.signIn.host
                        agent: root.signIn.agent
                        onResolved: root.store.resolved(root.model.id)
                    }
                }
            }
        }
    }
}
