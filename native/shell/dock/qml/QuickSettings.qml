// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock
import Taos.Bar as Bar
import "qrc:/taos/bar/qml" as BarQml

// Quick settings glass panel opened above the dock's status island (radius 28,
// blurred via GlassRegion on objectName "glassPanel"). The first page is QsMain
// (tiles, thick sliders, buttons, the bottom line); second-level pages embed the
// bar's real NetMenuBody, AudioMenuBody and DisplayMenuBody inside a clipped Flickable.
FocusScope {
    id: root
    property real anchorX: 0
    property real anchorY: 0
    property string edge: "bottom"
    property real clearance: 34
    property string subpage: ""   // "", "net", "audio", "display"
    readonly property string fontFamily: Theme.fontStack
    readonly property bool dark: Theme.variant !== "light"
    readonly property bool blurred: Theme.compositorBlur && Theme.dockSurface === "translucent"

    focus: true
    Accessible.role: Accessible.Pane
    Accessible.name: qsTr("Quick settings")

    function moveFocus(forward) {
        var cur = root.Window.window ? root.Window.window.activeFocusItem : null
        var n = cur ? cur.nextItemInFocusChain(forward) : null
        if (n) n.forceActiveFocus()
    }
    function syncMenuHost() {
        if (root.subpage === "net") Bar.MenuHost.setOpen(true, "network")
        else if (root.subpage === "audio") Bar.MenuHost.setOpen(true, "audio")
        else if (root.subpage === "display") Bar.MenuHost.setOpen(true, "display")
        else Bar.MenuHost.setOpen(false, "")
    }
    function handleDismiss(closeWhole) {
        if (Bar.Display.trialActive) {
            Bar.Display.revert()
            return
        }
        if (closeWhole) {
            Dock.closeMenu()
        } else {
            if (subLoader.item && typeof subLoader.item.clearSecrets === "function") subLoader.item.clearSecrets()
            root.subpage = ""
            flick.contentY = 0
        }
    }
    // Nothing personal at the lock screen: the pages name networks and devices.
    function leaveIfLocked() {
        if (!Session.locked || root.subpage === "") return
        handleDismiss(false)
        root.subpage = ""
    }
    Connections { target: Session; function onChanged() { root.leaveIfLocked() } }
    onSubpageChanged: { leaveIfLocked(); syncMenuHost() }
    Keys.onEscapePressed: handleDismiss(root.subpage === "")
    Keys.onDownPressed: moveFocus(true)
    Keys.onUpPressed: moveFocus(false)

    Component.onCompleted: {
        forceActiveFocus()
        Network.refresh()
        Session.refresh()
        Brightness.refresh(Screen.name)
        if (Bar.Display.trialActive) root.subpage = "display"
        syncMenuHost()
    }
    Component.onDestruction: {
        if (subLoader.item && typeof subLoader.item.clearSecrets === "function") subLoader.item.clearSecrets()
        Bar.MenuHost.setOpen(false, "")
    }

    Connections {
        target: Bar.MenuHost
        function onOpenRequested(kind, output, anchorRight) {
            if (kind === "network") root.subpage = "net"
            else if (kind === "audio") root.subpage = "audio"
            else if (kind === "display") root.subpage = "display"
        }
    }
    Connections {
        target: Bar.Display
        function onTrialChanged() {
            if (Bar.Display.trialActive) {
                root.subpage = "display"
                Qt.callLater(function () {
                    if (subLoader.item && typeof subLoader.item.focusConfirm === "function")
                        subLoader.item.focusConfirm()
                })
            }
        }
    }

    // Spoken announcements for screen readers across all Quick Settings backends.
    Item { id: live; width: 1; height: 1; Accessible.role: Accessible.StaticText; Accessible.name: "" }
    Connections { target: Wifi; function onAnnouncement(t) { Bar.MenuHost.announce(live, t) } }
    Connections { target: Bluetooth; function onAnnouncement(t) { Bar.MenuHost.announce(live, t) } }
    Connections { target: Audio; function onAnnouncement(t) { Bar.MenuHost.announce(live, t) } }
    Connections { target: Bar.Display; function onAnnouncement(t) { Bar.MenuHost.announce(live, t) } }
    Connections { target: Bar.Plugins; function onAnnouncement(t) { Bar.MenuHost.announce(live, t) } }

    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.AllButtons
        onPressed: root.handleDismiss(true)
        Accessible.ignored: true
    }

    Item {
        id: panel
        objectName: "glassPanel"
        property real radius: Math.round(28 * Theme.radiusScale)
        width: 392
        height: Math.min(root.height - 32, contentCol.implicitHeight + 32)
        x: Math.max(12, Math.min(root.width - width - 12, root.anchorX - width / 2))
        y: root.edge === "top"
            ? Math.min(root.height - height - 12, root.anchorY + root.clearance)
            : Math.max(12, root.anchorY - root.clearance - height)

        MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; Accessible.ignored: true }

        Rectangle {
            anchors.fill: parent
            radius: panel.radius
            color: root.blurred ? "transparent"
                 : Qt.rgba(Theme.ground.r, Theme.ground.g, Theme.ground.b, root.dark ? 0.90 : 0.94)
            gradient: root.blurred ? qsGrad : null
            Gradient {
                id: qsGrad
                GradientStop { position: 0.0; color: Theme.glassBlurTop }
                GradientStop { position: 1.0; color: Theme.glassBlurBottom }
            }
            border.width: root.blurred ? 0 : Theme.borderWidth
            border.color: Theme.glassStroke
        }

        Canvas {
            visible: root.blurred && Theme.borderWidth > 0
            anchors.fill: parent
            antialiasing: true
            readonly property color topC: Theme.glassRimTop
            readonly property color botC: Theme.glassRimBottom
            onWidthChanged: requestPaint()
            onHeightChanged: requestPaint()
            onTopCChanged: requestPaint()
            onBotCChanged: requestPaint()
            onPaint: {
                var ctx = getContext("2d")
                ctx.clearRect(0, 0, width, height)
                if (width <= 1 || height <= 1) return
                var x = 0.5, y = 0.5, w = width - 1, h = height - 1
                var r = Math.max(0, Math.min(panel.radius, Math.min(w, h) / 2))
                ctx.beginPath()
                ctx.moveTo(x + r, y); ctx.lineTo(x + w - r, y); ctx.arcTo(x + w, y, x + w, y + r, r)
                ctx.lineTo(x + w, y + h - r); ctx.arcTo(x + w, y + h, x + w - r, y + h, r)
                ctx.lineTo(x + r, y + h); ctx.arcTo(x, y + h, x, y + h - r, r)
                ctx.lineTo(x, y + r); ctx.arcTo(x, y, x + r, y, r)
                ctx.closePath()
                var grad = ctx.createLinearGradient(0, 0, 0, height)
                grad.addColorStop(0.0, topC)
                grad.addColorStop(1.0, botC)
                ctx.lineWidth = 1
                ctx.strokeStyle = grad
                ctx.stroke()
            }
        }

        Flickable {
            id: flick
            anchors.fill: parent
            anchors.margins: 16
            contentWidth: width
            contentHeight: contentCol.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            interactive: contentHeight > height

            Column {
                id: contentCol
                width: flick.width
                spacing: 10

                QsMain {
                    visible: root.subpage === ""
                    width: parent.width
                    onOpenPage: function (page) { root.subpage = page }
                }

                // ---- Second-level subpage (embeds real bar menu bodies) ----
                Column {
                    visible: root.subpage !== ""
                    width: parent.width
                    spacing: 8

                    Row {
                        width: parent.width
                        spacing: 8

                        Rectangle {
                            id: backBtn
                            width: 30; height: 30; radius: 15
                            color: backMa.containsMouse ? Theme.hover : Theme.raised
                            border.width: backBtn.activeFocus ? 2 : 1
                            border.color: backBtn.activeFocus ? Theme.focusRing : Theme.hairline
                            activeFocusOnTab: true
                            Accessible.role: Accessible.Button
                            Accessible.name: qsTr("Back to quick settings")
                            Accessible.focusable: true
                            Accessible.onPressAction: backBtn.goBack()
                            function goBack() { root.handleDismiss(false) }
                            Keys.onReturnPressed: goBack()
                            Keys.onEnterPressed: goBack()
                            Keys.onSpacePressed: goBack()

                            QsGlyph { anchors.centerIn: parent; name: "back"; size: 14 }
                            MouseArea { id: backMa; anchors.fill: parent; hoverEnabled: true; onClicked: backBtn.goBack() }
                        }

                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: root.subpage === "net" ? qsTr("Network and Bluetooth")
                                : root.subpage === "audio" ? qsTr("Sound")
                                : qsTr("Display")
                            color: Theme.text
                            font.family: root.fontFamily; font.pixelSize: 14; font.weight: Font.DemiBold
                            Accessible.role: Accessible.Heading
                            Accessible.name: text
                        }
                    }

                    Loader {
                        id: subLoader
                        objectName: "subLoader"
                        width: parent.width
                        active: root.subpage !== ""
                        source: root.subpage === "net" ? "qrc:/taos/bar/qml/NetMenuBody.qml"
                              : root.subpage === "audio" ? "qrc:/taos/bar/qml/AudioMenuBody.qml"
                              : root.subpage === "display" ? "qrc:/taos/bar/qml/DisplayMenuBody.qml"
                              : ""
                        onLoaded: {
                            if (root.subpage === "display" && Bar.Display.trialActive && item && typeof item.focusConfirm === "function")
                                Qt.callLater(function () { if (item) item.focusConfirm() })
                        }
                    }
                }
            }
        }
    }
}
