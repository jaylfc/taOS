// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.QuickSettings
import Taos.Bar as Bar
import "qrc:/taos/bar/qml" as BarQml

// What the phone's pull-down panel shows (shade: phoneshade.h). First step: one row of five tiles. Pulled further
// that row stays where it is and the other tiles and the sliders come in below it. The pages of Wi-Fi, Bluetooth and
// sound are the bar's own.
Item {
    id: root
    objectName: "phonePanel"
    property var shade: null
    property string page: ""            // "", "net", "bt", "audio"
    readonly property bool locked: Session.locked
    readonly property real progress: shade ? shade.progress : 0
    readonly property bool shadeOpen: shade ? shade.open : false
    // PhoneBar.qml: a list longer than the panel takes the finger's way itself, and so does a held slider.
    readonly property bool scrolls: list.contentHeight > list.height + 1
    readonly property bool held: bright.dragging || volume.dragging
    readonly property Flickable list: page === "" ? more : pageList
    property int cameFrom: 2
    property string afterwards: ""      // what to start when the panel stands closed: a picture must not show it

    onShadeOpenChanged: if (shadeOpen) look()
    Component.onCompleted: look()
    function look() {   // all of these may have changed while nobody looked
        Session.refresh()
        Network.refresh()
        Brightness.refresh(Screen.name)
        ScreenRotation.refresh()
        NightLight.refresh()
    }

    function openPage(name) {
        if (locked) return
        cameFrom = progress < 1.5 ? 1 : 2
        shade.openTo(2)
        page = name
        pageList.contentY = 0
        Bar.MenuHost.setOpen(true, name === "audio" ? "audio" : "network")   // looks for networks and devices from now on
    }
    function leavePage() {
        if (page === "") return
        if (body.item && typeof body.item.clearSecrets === "function") body.item.clearSecrets()
        page = ""
        Bar.MenuHost.setOpen(false, "")
    }
    function goBack() {
        leavePage()
        shade.openTo(cameFrom)
    }
    Component.onDestruction: leavePage()
    onLockedChanged: {
        if (!locked) return
        afterwards = ""
        leavePage()
        if (shade) shade.close()
    }
    Connections {
        target: root.shade
        function onChanged() {   // pulled up: a page belongs to the full panel only
            if (!root.shade.following && root.shade.progress < 2) root.leavePage()
            if (root.shade.progress > 0) root.afterwards = ""
        }
        function onTallChanged() {
            if (root.shade.tall || root.afterwards === "" || root.locked) return
            const program = root.afterwards
            root.afterwards = ""
            Host.runCommand(program, [])
        }
    }

    Item { id: live; width: 1; height: 1; Accessible.role: Accessible.StaticText; Accessible.name: "" }
    Connections { target: Wifi; function onAnnouncement(t) { Bar.MenuHost.announce(live, t) } }
    Connections { target: Bluetooth; function onAnnouncement(t) { Bar.MenuHost.announce(live, t) } }
    Connections { target: Audio; function onAnnouncement(t) { Bar.MenuHost.announce(live, t) } }
    Connections { target: ScreenRotation; function onAnnouncement(t) { Bar.MenuHost.announce(live, t) } }
    Connections { target: NightLight; function onAnnouncement(t) { Bar.MenuHost.announce(live, t) } }

    // The end of a list pulled up further closes a step, as a pull does where there is no list.
    component List: Flickable {
        id: self
        clip: true
        contentWidth: width
        interactive: root.scrolls && root.progress >= 2
        boundsBehavior: Flickable.DragOverBounds
        onDraggingChanged: if (!dragging && verticalOvershoot > 48) root.shade.openTo(1)
    }

    // ---- a page ----
    Item {
        anchors.fill: parent
        visible: root.page !== ""
        Item {
            id: backRow
            objectName: "phoneBack"
            width: backWord.x + backWord.implicitWidth + 16
            height: 48
            activeFocusOnTab: true
            Accessible.role: Accessible.Button
            Accessible.name: qsTr("Back to the panel")
            Accessible.focusable: true
            Accessible.onPressAction: root.goBack()
            Keys.onReturnPressed: root.goBack()
            Keys.onEnterPressed: root.goBack()
            Keys.onSpacePressed: root.goBack()
            Rectangle {
                anchors.fill: parent
                anchors.topMargin: 4
                anchors.bottomMargin: 4
                radius: height / 2
                color: backFinger.pressed ? Theme.pressed : Theme.track
                border.width: backRow.activeFocus ? 2 : 0
                border.color: Theme.focusRing
            }
            QsGlyph { x: 12; anchors.verticalCenter: parent.verticalCenter; name: "back"; color: Theme.text; size: 18 }
            Text {
                id: backWord
                x: 36
                anchors.verticalCenter: parent.verticalCenter
                text: qsTr("Back")
                color: Theme.text
                font.family: Theme.fontStack
                font.pixelSize: Theme.fontSize
                Accessible.ignored: true
            }
            MouseArea { id: backFinger; anchors.fill: parent; onClicked: root.goBack() }
        }
        List {
            id: pageList
            objectName: "phonePageList"
            anchors.fill: parent
            anchors.topMargin: 56
            contentHeight: body.item ? body.item.implicitHeight : 0
            Loader {
                id: body
                width: pageList.width
                active: root.page !== ""
                source: root.page === "audio" ? "qrc:/taos/bar/qml/AudioMenuBody.qml" : "qrc:/taos/bar/qml/NetMenuBody.qml"
                onLoaded: {
                    item.width = Qt.binding(() => body.width)
                    if (root.page === "bt") item.page = "bt"
                }
            }
        }
    }

    // ---- the tiles ----
    Item {
        anchors.fill: parent
        visible: root.page === ""

        Row {
            id: firstRow
            objectName: "phoneFirstRow"
            width: parent.width
            height: 88
            readonly property real tileWidth: width / 5

            QsPhoneTile {
                objectName: "phone-tile-wifi"
                visible: Wifi.switchVisible || Wifi.wifiExternal
                width: firstRow.tileWidth
                name: qsTr("Wi-Fi")
                glyph: "wifi"
                on: Wifi.wifiExternal ? Wifi.activeSsid.length > 0 : Wifi.wifiEnabled
                statusText: on && !root.locked && Wifi.activeSsid.length > 0 ? Wifi.activeSsid : on ? qsTr("On") : qsTr("Off")
                pageName: root.locked ? "" : qsTr("Wi-Fi networks")
                onTapped: {
                    if (!Wifi.wifiExternal && Wifi.switchEnabled) Wifi.setWifiEnabled(!Wifi.wifiEnabled)
                    else root.openPage("net")   // it cannot be switched here: the page says why
                }
                onOpened: root.openPage("net")
            }
            QsPhoneTile {
                objectName: "phone-tile-bt"
                visible: Bluetooth.switchVisible
                width: firstRow.tileWidth
                name: qsTr("Bluetooth")
                glyph: "bt"
                on: Bluetooth.powered
                pageName: root.locked ? "" : qsTr("Bluetooth devices")
                onTapped: Bluetooth.setPowered(!Bluetooth.powered)
                onOpened: root.openPage("bt")
            }
            QsPhoneTile {
                objectName: "phone-tile-dnd"
                width: firstRow.tileWidth
                name: qsTr("Quiet")
                glyph: "bell"
                on: Notify.dnd
                onTapped: Notify.set("dnd", !Notify.dnd)
            }
            QsPhoneTile {
                objectName: "phone-tile-rotation"
                visible: ScreenRotation.available
                width: firstRow.tileWidth
                name: qsTr("Rotation")
                glyph: "rotate"
                on: ScreenRotation.on
                statusText: on ? qsTr("Turns with the phone") : qsTr("Stays as it is")
                onTapped: ScreenRotation.set(!ScreenRotation.on)
            }
            QsPhoneTile {
                objectName: "phone-tile-sound"
                visible: Audio.hasOutput
                width: firstRow.tileWidth
                name: Audio.muted ? qsTr("Muted") : qsTr("Sound")
                glyph: Audio.muted ? "mute" : "snd"
                on: !Audio.muted
                pageName: root.locked ? "" : qsTr("Sound output and input")
                onTapped: Audio.toggleMute()
                onOpened: root.openPage("audio")
            }
        }
        Text {
            id: trouble
            objectName: "phoneError"
            anchors.top: firstRow.bottom
            width: parent.width
            visible: text.length > 0
            wrapMode: Text.WordWrap
            text: [ScreenRotation.errorText, NightLight.errorText, Brightness.errorText, Notify.errorText].find(t => t.length > 0) ?? ""
            textFormat: Text.PlainText
            color: Theme.danger
            font.family: Theme.fontStack
            font.pixelSize: Theme.fontSize - 1
            Accessible.role: Accessible.AlertMessage
            Accessible.name: text
        }
        List {
            id: more
            objectName: "phoneMore"
            anchors.top: trouble.visible ? trouble.bottom : firstRow.bottom
            anchors.topMargin: 8
            anchors.bottom: parent.bottom
            width: parent.width
            contentHeight: rest.implicitHeight
            opacity: Math.max(0, Math.min(1, root.progress - 1))
            visible: opacity > 0

            Column {
                id: rest
                width: more.width
                spacing: 14

                Grid {
                    id: grid
                    width: parent.width
                    columns: 4
                    rowSpacing: 8
                    readonly property real cell: width / 4

                    QsPhoneTile {
                        objectName: "phone-tile-night"
                        visible: NightLight.available
                        width: grid.cell
                        name: qsTr("Night light")
                        glyph: "night"
                        on: NightLight.on
                        onTapped: NightLight.set(!NightLight.on)
                    }
                    QsPhoneTile {
                        objectName: "phone-tile-dark"
                        width: grid.cell
                        name: qsTr("Dark")
                        glyph: "moon"
                        on: Theme.variant !== "light"
                        onTapped: Themes.setMode(on ? "light" : "dark")
                    }
                    QsPhoneTile {
                        objectName: "phone-tile-screenshot"
                        visible: Session.hasScreenshot && !root.locked   // a screenshot hangs on a locked session
                        width: grid.cell
                        name: qsTr("Screenshot")
                        glyph: "shot"
                        toggles: false
                        onTapped: { root.afterwards = "spectacle"; root.shade.close() }
                    }
                    QsPhoneTile {
                        objectName: "phone-tile-lock"
                        width: grid.cell
                        name: qsTr("Lock")
                        glyph: "lock"
                        toggles: false
                        onTapped: { root.shade.close(); Host.runCommand("loginctl", ["lock-session"]) }
                    }
                }
                BarQml.ThickSlider {
                    id: bright
                    objectName: "phoneBrightness"
                    visible: Brightness.available
                    width: parent.width
                    height: 48
                    label: qsTr("Brightness")
                    minimum: 5
                    value: Brightness.percent
                    onMoved: function (v) { Brightness.setPercent(v) }
                    QsGlyph { name: "sun"; color: bright.iconColor }
                }
                BarQml.ThickSlider {
                    id: volume
                    objectName: "phoneVolume"
                    visible: Audio.hasOutput
                    width: parent.width
                    height: 48
                    label: qsTr("Volume")
                    value: Audio.percent
                    dimmed: Audio.muted
                    valueText: Audio.muted ? qsTr("Muted") : qsTr("%1 %").arg(Math.round(shown))
                    onMoved: function (v) { Audio.setPercent(v) }
                    QsGlyph { name: Audio.muted ? "mute" : "snd"; color: volume.iconColor }
                }
            }
        }
    }
}
