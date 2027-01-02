// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Launcher

// The phone's slide-up all-apps drawer: a glass sheet with a grab bar at top, 4-column A-Z tiles grouped under
// full-width letter headings, native Flickable scrolling, pull-down-to-close from the top, and the 48 px letter rail.
Item {
    id: d
    objectName: "phoneDrawer"
    property real openAmount: 0
    property bool dragging: false
    property real dragStartY: 0
    property real dragStartAmount: 1
    property bool closing: false
    property bool dragCanceled: false
    readonly property real edge: Style.space(12)
    readonly property bool isOpen: openAmount >= 0.999
    signal closeRequested()
    signal appLaunched()
    signal dragProgress(real amount)
    signal dragFinished(real amount, real velocityY)
    signal dragCancelled()

    function resetScroll() {
        flick.contentY = 0
    }
    function showRow(row) {
        if (row < 0) return
        if (row === 0) {
            flick.contentY = 0
            return
        }
        const secs = sectionRepeater
        for (let i = 0; i < secs.count; ++i) {
            const sec = secs.itemAt(i)
            if (sec && sec.firstRow >= row) {
                const maxY = Math.max(0, flick.contentHeight - flick.height)
                flick.contentY = Math.min(maxY, sec.y)
                return
            }
        }
    }

    Glass {
        anchors.fill: parent
        frame: false
        radius: d.isOpen ? 0 : Style.radius(20)
        kind: "translucent"
        tintAlpha: Style.dark ? 0.92 : 0.94
    }

    // Grab bar: 48 px tall to touch, closes on tap, Enter, Space, or Escape.
    Item {
        id: grab
        objectName: "drawerGrab"
        anchors.top: parent.top
        anchors.horizontalCenter: parent.horizontalCenter
        width: Math.min(parent.width, Style.space(160))
        height: Style.space(48)
        focus: d.isOpen && !d.dragging
        Accessible.role: Accessible.Button
        Accessible.name: qsTr("Back to the home page")
        Accessible.focusable: true
        Accessible.onPressAction: d.closeRequested()
        Keys.onReturnPressed: d.closeRequested()
        Keys.onEnterPressed: d.closeRequested()
        Keys.onSpacePressed: d.closeRequested()
        Keys.onEscapePressed: d.closeRequested()

        Rectangle {
            anchors.centerIn: parent
            width: Style.space(40)
            height: Style.space(4)
            radius: height / 2
            color: Style.textSecondary
            opacity: 0.6
            Accessible.ignored: true
        }
        MouseArea {
            anchors.fill: parent
            onClicked: d.closeRequested()
            Accessible.ignored: true
        }
    }

    Flickable {
        id: flick
        objectName: "drawerFlickable"
        x: d.edge
        y: grab.height
        width: parent.width - d.edge - rail.width
        height: Math.max(0, parent.height - y)
        clip: true
        contentWidth: width
        contentHeight: sectionsCol.implicitHeight + Style.space(16)
        boundsBehavior: Flickable.StopAtBounds
        interactive: !d.closing
        Accessible.role: Accessible.List
        Accessible.name: qsTr("All apps")

        Column {
            id: sectionsCol
            width: flick.width
            spacing: Style.space(4)

            Repeater {
                id: sectionRepeater
                model: Launcher.menu.allSections
                delegate: Column {
                    id: secItem
                    required property var modelData
                    readonly property int firstRow: modelData.firstRow
                    width: sectionsCol.width
                    spacing: Style.space(2)

                    SectionLabel {
                        // Exposed for existing letter-rail tests (firstInSection + section).
                        readonly property bool firstInSection: true
                        readonly property string section: secItem.modelData.letter
                        width: secItem.width
                        height: Style.space(32)
                        leftPadding: Style.space(8)
                        verticalAlignment: Text.AlignBottom
                        bottomPadding: Style.space(4)
                        text: secItem.modelData.letter
                    }
                    Flow {
                        width: secItem.width
                        Repeater {
                            model: secItem.modelData.apps
                            delegate: PhoneTile {
                                required property var modelData
                                width: Math.floor(secItem.width / 4)
                                height: Style.space(116)
                                appId: modelData.appId
                                name: modelData.name
                                icon: modelData.icon
                                hasIcon: modelData.hasIcon
                                locationLabel: modelData.locationLabel
                                locationKind: modelData.locationKind
                                selected: Launcher.menu.zone === "all" && Launcher.menu.index === modelData.index
                                onActivated: {
                                    Launcher.menu.activate("all", modelData.index)
                                    d.appLaunched()
                                }
                                onContextRequested: Launcher.menu.openContextFor("all", modelData.index)
                                onHovered: Launcher.menu.hover("all", modelData.index)
                            }
                        }
                    }
                }
            }
        }
    }

    // Passive PointHandler above the list: never blocks native Flickable scrolling or tile taps/long-presses;
    // pulls down to close when at the top of the list.
    Timer {
        id: closeEndTimer
        interval: 0
        repeat: false
        onTriggered: {
            if (!d.closing) return
            const finalAmt = d.openAmount
            d.closing = false
            d.dragging = false
            if (closePoint.canceled)
                d.dragCancelled()
            else
                d.dragFinished(finalAmt, closePoint.velY)
        }
    }

    Item {
        id: drawerTouchOverlay
        anchors.fill: flick
        z: 10
        visible: d.isOpen || d.closing
        PointHandler {
            id: closePoint
            target: null
            acceptedDevices: PointerDevice.TouchScreen | PointerDevice.Stylus
            grabPermissions: PointerHandler.ApprovesTakeOverByAnything
            property real lastY: 0
            property real lastTime: 0
            property real velY: 0
            property bool tracking: false
            property bool ignored: false
            property bool canceled: false

            onGrabChanged: (transition, point) => {
                if (transition === PointerDevice.CancelGrabExclusive
                    || transition === PointerDevice.CancelGrabPassive
                    || ((transition === PointerDevice.UngrabExclusive
                         || transition === PointerDevice.UngrabPassive)
                        && point.state !== EventPoint.Released)) {
                    canceled = true
                    closeEndTimer.stop()
                    tracking = false
                    if (d.closing) {
                        d.closing = false
                        d.dragging = false
                        d.dragCancelled()
                    }
                }
            }
            onCanceled: {
                canceled = true
                closeEndTimer.stop()
                tracking = false
                if (d.closing) {
                    d.closing = false
                    d.dragging = false
                    d.dragCancelled()
                }
            }
            onActiveChanged: {
                if (active) {
                    closeEndTimer.stop()
                    canceled = false
                    ignored = false
                    tracking = true
                    d.dragStartY = point.scenePressPosition.y
                    d.dragStartAmount = d.openAmount
                    lastY = d.dragStartY
                    lastTime = Date.now()
                    velY = 0
                } else if (tracking) {
                    tracking = false
                    closeEndTimer.restart()
                }
            }
            onPointChanged: {
                if (!active || !tracking || ignored) return
                const curY = point.scenePosition.y
                const now = Date.now()
                const dt = Math.max(1, now - lastTime)
                velY = ((curY - lastY) / dt) * 1000
                lastY = curY
                lastTime = now
                const dy = curY - d.dragStartY
                if (!d.closing) {
                    if (Math.abs(dy) < 12) return
                    if (dy > 0 && flick.contentY <= 1) {
                        d.closing = true
                        d.dragging = true
                    } else {
                        ignored = true
                        return
                    }
                }
                const amt = Math.max(0, Math.min(1, d.dragStartAmount - dy / Math.max(1, d.height)))
                d.dragProgress(amt)
            }
        }
    }

    PhoneLetters {
        id: rail
        visible: Launcher.menu.sort === "az"
        anchors.right: parent.right
        y: flick.y
        width: Style.space(48)
        height: Math.max(0, flick.height - d.edge)
        onJump: (row) => d.showRow(row)
    }
}
