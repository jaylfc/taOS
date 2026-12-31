// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// The side column: title, search, the engine's sections with their counts, "Yours" over Installed and Updates, and
// the controller at the bottom with its state.
SideList {
    id: side
    property var sections: []
    property string current: ""
    property var countText: function (id) { return "" }
    property string deviceText: ""
    property bool needsSignIn: false
    property bool live: false
    signal chosen(string id)
    signal signIn()

    title: qsTr("Store")
    searchName: qsTr("Search the Store")
    searchPlaceholder: qsTr("Search the Store")
    searchObjectName: "searchField"
    // Down from the search box goes into the list (the box lets the key through)
    Keys.onDownPressed: (e) => { if (searchItem.activeFocus) searchItem.nextItemInFocusChain(true).forceActiveFocus(Qt.TabFocusReason); else e.accepted = false }

    Flickable {
        id: nav
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        contentWidth: width
        contentHeight: column.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        TaosScrollBar.vertical: TaosScrollBar {}

        Column {
            id: column
            objectName: "sections"
            width: nav.width
            spacing: 2
            Repeater {
                model: side.sections
                delegate: Column {
                    id: entry
                    required property var modelData
                    required property int index
                    width: column.width
                    spacing: 2
                    TaosText {
                        visible: (entry.modelData.group === "library" || entry.modelData.group === "taos") && (entry.index === 0 || side.sections[entry.index - 1].group !== entry.modelData.group)
                        height: visible ? Look.storeGroupHead : 0
                        width: parent.width
                        leftPadding: Look.radius10
                        verticalAlignment: Text.AlignBottom
                        bottomPadding: Look.space1
                        text: entry.modelData.group === "taos" ? qsTr("taOS") : qsTr("Yours")
                        font.pixelSize: Look.line; font.weight: Font.DemiBold; color: Look.textSecondary
                        Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text
                    }
                    SidebarItem {
                        width: parent.width
                        objectName: "section-" + entry.modelData.id
                        roomy: true
                        text: entry.modelData.title
                        glyph: entry.modelData.glyph
                        count: side.countText(entry.modelData.id)
                        current: side.current === entry.modelData.id
                        onClicked: side.chosen(entry.modelData.id)
                        Keys.onDownPressed: nextItemInFocusChain(true).forceActiveFocus(Qt.TabFocusReason)
                        Keys.onUpPressed: nextItemInFocusChain(false).forceActiveFocus(Qt.TabFocusReason)
                    }
                }
            }
        }
    }

    // where installs go and whether the controller answered
    Item {
        objectName: "deviceCard"
        Layout.fillWidth: true
        implicitHeight: Look.storeDevice
        Accessible.role: Accessible.StaticText
        Accessible.name: qsTr("Controller, %1").arg(side.deviceText)
        Glyph { id: server; x: Look.radius10; anchors.verticalCenter: parent.verticalCenter
                name: "server"; size: 20; stroke: 1.8; color: Look.textSecondary }
        Column {
            anchors.left: server.right; anchors.leftMargin: Look.space3
            anchors.right: mark.left; anchors.rightMargin: Look.space2
            anchors.verticalCenter: parent.verticalCenter
            TaosText { width: parent.width; text: qsTr("Controller"); elide: Text.ElideRight
                       font.pixelSize: Look.line; font.weight: Font.DemiBold }
            TaosText { objectName: "deviceState"; width: parent.width; text: side.deviceText; elide: Text.ElideRight
                       font.pixelSize: Look.small; color: Look.textTertiary }
        }
        Item {
            id: mark
            anchors.right: parent.right; anchors.rightMargin: Look.radius10
            anchors.verticalCenter: parent.verticalCenter
            width: side.needsSignIn ? go.implicitWidth : Look.space2
            height: side.needsSignIn ? go.height : Look.space2
            PillButton { id: go; visible: side.needsSignIn; text: qsTr("Sign in"); compact: true; variant: "primary"
                         objectName: "deviceSignIn"; accessibleName: qsTr("Sign in to taOS"); onClicked: side.signIn() }
            Rectangle { visible: !side.needsSignIn; anchors.fill: parent; radius: width / 2
                        color: side.live ? Look.success : Look.warning }
        }
    }
}
