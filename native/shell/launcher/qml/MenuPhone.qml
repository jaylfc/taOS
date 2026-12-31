// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Launcher

// The phone: the pinned apps in four columns, "All apps", and a dock with the first four pinned apps. On the home screen
// the page lies over the wallpaper (Launcher.qml draws a ground only behind lists), so what carries text here stands on
// glass of its own. The home button always ends on this page, at its top.
Item {
    id: m
    objectName: "phonePage"
    property bool allOpen: false
    readonly property real edge: Style.space(12)
    readonly property real gap: Style.space(8)
    readonly property bool pageOn: !allOpen && !Launcher.actionsMode

    function goHome() {
        allOpen = false;
        grid.positionViewAtBeginning();
    }
    onAllOpenChanged: {
        Launcher.menu.setLayout(allOpen ? "phone-all" : "phone");
        if (allOpen) all.showRow(0);
    }
    Component.onCompleted: Launcher.menu.setLayout("phone")
    Connections { target: Launcher; function onShowWindow() { m.goHome() } }

    // ------------------------------------------------ the page
    Glass {
        visible: m.pageOn
        anchors.fill: grid
        anchors.margins: -Style.space(4)
        kind: "translucent"
    }
    GridView {
        id: grid
        objectName: "phoneGrid"
        visible: m.pageOn
        readonly property int rows: Math.max(1, Math.ceil(count / 4))
        x: m.edge + Style.space(4)
        y: Style.space(4)
        width: m.width - 2 * x
        height: count === 0 ? Style.space(56) : Math.max(0, Math.min(rows * cellHeight, handle.y - m.gap - Style.space(4) - y))
        cellWidth: width / 4
        cellHeight: Style.space(116)
        clip: true
        interactive: contentHeight > height
        boundsBehavior: Flickable.StopAtBounds
        model: Launcher.menu.gridPins
        onCellWidthChanged: Launcher.menu.setColumns("pinned", 4)
        Accessible.role: Accessible.List
        Accessible.name: qsTr("Pinned apps")
        delegate: PhoneTile {
            required property var model
            readonly property int place: model.index + Launcher.menu.dockPlaces
            width: grid.cellWidth
            height: grid.cellHeight
            appId: model.appId; name: model.name; icon: model.icon; hasIcon: model.hasIcon
            locationLabel: model.locationLabel; locationKind: model.locationKind
            selected: Launcher.menu.zone === "pinned" && Launcher.menu.index === place
            onActivated: Launcher.menu.activate("pinned", place)
            onContextRequested: Launcher.menu.openContextFor("pinned", place)
            onHovered: Launcher.menu.hover("pinned", place)
        }
    }
    Text {
        anchors.centerIn: grid
        visible: m.pageOn && grid.count === 0
        width: grid.width - Style.space(24)
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        text: qsTr("Press and hold an app to add it to the home screen")
        color: Style.text
        font.family: Style.fontStack
        font.pixelSize: Style.fontSize
    }
    PhoneButton {
        id: handle
        visible: m.pageOn
        anchors.horizontalCenter: parent.horizontalCenter
        y: dock.y - m.gap - height
        text: qsTr("All apps")
        onPressed: m.allOpen = true
    }
    PhoneDock {
        id: dock
        visible: m.pageOn
        width: Math.min(parent.width - 2 * m.edge, Style.space(516))
        height: Style.space(84)
        anchors.horizontalCenter: parent.horizontalCenter
        y: parent.height - height - m.edge
    }

    // ------------------------------------------------ every app
    PhoneButton {
        id: back
        visible: m.allOpen && !Launcher.actionsMode
        x: m.edge
        text: qsTr("Back")
        onPressed: m.allOpen = false
    }
    AllApps {
        id: all
        visible: back.visible
        touch: true
        y: back.height + m.gap
        width: parent.width - (letters.visible ? letters.width : 0)
        height: parent.height - y
    }
    PhoneLetters {
        id: letters
        visible: back.visible && Launcher.menu.sort === "az"
        anchors.right: parent.right
        y: all.y + all.headH
        width: Style.space(48)
        height: all.height - all.headH - m.edge
        onJump: (row) => all.showRow(row)
    }

    ActionsList { visible: Launcher.actionsMode; anchors.fill: parent }
}
