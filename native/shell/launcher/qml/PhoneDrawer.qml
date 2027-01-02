// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Launcher

// The phone's slide-up all-apps drawer: opaque glass sheet with a grab bar at top, virtualised 4-column A-Z ListView
// grouped under full-width letter headings, pull-down-to-close from the top or grab bar, and the 48 px letter rail.
FocusScope {
    id: d
    objectName: "phoneDrawer"
    property real openAmount: 0
    property bool dragging: false
    property real dragStartY: 0
    property real dragStartAmount: 1
    property bool closing: false
    property bool suppressTiles: false
    readonly property real edge: Style.space(12)
    readonly property bool isOpen: openAmount >= 0.999
    signal closeRequested()
    signal appLaunched()
    signal dragProgress(real amount)
    signal dragFinished(real amount, real velocityY)
    signal dragCancelled()

    function resetScroll() {
        drawerList.positionViewAtBeginning()
    }
    function showRow(row) {
        if (row < 0) return
        if (row === 0) {
            drawerList.positionViewAtBeginning()
            return
        }
        drawerList.positionViewAtIndex(row, ListView.Beginning)
    }
    function moveCursor(dx, dy) {
        const row = Launcher.menu.moveAz(dx, dy)
        if (row >= 0)
            drawerList.positionViewAtIndex(row, ListView.Contain)
    }

    readonly property bool sheetOpen: Launcher.menu.contextOpen || Launcher.menu.infoOpen

    Keys.onUpPressed: (e) => {
        if (!d.isOpen) return
        if (d.sheetOpen) Launcher.menu.move(0, -1)
        else d.moveCursor(0, -1)
        e.accepted = true
    }
    Keys.onDownPressed: (e) => {
        if (!d.isOpen) return
        if (d.sheetOpen) Launcher.menu.move(0, 1)
        else d.moveCursor(0, 1)
        e.accepted = true
    }
    Keys.onLeftPressed: (e) => {
        if (!d.isOpen) return
        if (!d.sheetOpen) d.moveCursor(-1, 0)
        e.accepted = true
    }
    Keys.onRightPressed: (e) => {
        if (!d.isOpen) return
        if (!d.sheetOpen) d.moveCursor(1, 0)
        e.accepted = true
    }
    Keys.onReturnPressed: (e) => {
        if (!d.isOpen) return
        if (d.sheetOpen) Launcher.menu.enter()
        else if (Launcher.menu.selectedAzId !== "" && Launcher.menu.enterAz()) d.appLaunched()
        e.accepted = true
    }
    Keys.onEnterPressed: (e) => {
        if (!d.isOpen) return
        if (d.sheetOpen) Launcher.menu.enter()
        else if (Launcher.menu.selectedAzId !== "" && Launcher.menu.enterAz()) d.appLaunched()
        e.accepted = true
    }
    Keys.onEscapePressed: (e) => {
        if (!d.isOpen) return
        if (!Launcher.menu.back()) d.closeRequested()
        e.accepted = true
    }

    Glass {
        anchors.fill: parent
        frame: false
        radius: d.isOpen ? 0 : Style.radius(20)
        kind: "solid"
        tintAlpha: 1.0
    }

    // Grab bar: 48 px tall to touch, closes on tap, Enter, Space, or Escape; pull down follows finger at any scroll.
    Item {
        id: grab
        objectName: "drawerGrab"
        anchors.top: parent.top
        anchors.horizontalCenter: parent.horizontalCenter
        width: Math.min(parent.width, Style.space(160))
        height: Style.space(48)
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
            onClicked: if (!d.suppressTiles) d.closeRequested()
            Accessible.ignored: true
        }
    }

    ListView {
        id: drawerList
        objectName: "drawerFlickable"
        x: d.edge
        y: grab.height
        width: parent.width - d.edge - (rail.visible ? rail.width : 0)
        height: Math.max(0, parent.height - y)
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        interactive: !d.closing
        model: Launcher.menu.allAzRows
        Accessible.role: Accessible.List
        Accessible.name: qsTr("All apps")

        delegate: Item {
            id: rowWrap
            required property var modelData
            readonly property bool isHeading: modelData.kind === "heading"
            readonly property bool firstInSection: isHeading
            readonly property string section: isHeading ? modelData.letter : ""
            width: drawerList.width
            height: isHeading ? Style.space(32) : Style.space(116)

            SectionLabel {
                visible: rowWrap.isHeading
                anchors.fill: parent
                leftPadding: Style.space(8)
                verticalAlignment: Text.AlignBottom
                bottomPadding: Style.space(4)
                text: rowWrap.section
            }
            Row {
                visible: !rowWrap.isHeading
                anchors.fill: parent
                Repeater {
                    model: rowWrap.isHeading ? [] : rowWrap.modelData.tiles
                    delegate: PhoneTile {
                        required property var modelData
                        width: Math.floor(drawerList.width / 4)
                        height: Style.space(116)
                        appId: modelData.appId
                        name: modelData.name
                        icon: modelData.icon
                        hasIcon: modelData.hasIcon
                        locationLabel: modelData.locationLabel
                        locationKind: modelData.locationKind
                        selected: Launcher.menu.selectedAzId !== "" && Launcher.menu.selectedAzId === modelData.appId
                        onActivated: {
                            if (!d.isOpen || d.suppressTiles || d.closing) return
                            Launcher.menu.activateById(modelData.appId)
                            d.appLaunched()
                        }
                        onContextRequested: {
                            if (!d.isOpen || d.suppressTiles || d.closing) return
                            Launcher.menu.openContextById(modelData.appId)
                        }
                        onHovered: Launcher.menu.hoverAzById(modelData.appId)
                    }
                }
            }
        }
        footer: Item { width: 1; height: Style.space(16) }
    }

    Timer {
        id: closeEndTimer
        interval: 0
        repeat: false
        onTriggered: {
            const wasClosing = d.closing
            const finalAmt = d.openAmount
            const vel = closePoint.releaseVelocity()
            d.closing = false
            d.dragging = false
            d.suppressTiles = false
            if (!wasClosing) return
            if (closePoint.canceled)
                d.dragCancelled()
            else
                d.dragFinished(finalAmt, vel)
        }
    }

    // Passive PointHandler over grab bar + list (excluding letter rail): follows finger from grab bar at any scroll
    // or from the list when at top; suppresses tile tap/hold while dragging.
    Item {
        id: drawerTouchOverlay
        anchors.top: d.top
        anchors.bottom: d.bottom
        anchors.left: d.left
        anchors.right: rail.visible ? rail.left : d.right
        z: 10
        visible: d.isOpen || d.closing
        PointHandler {
            id: closePoint
            target: null
            acceptedDevices: PointerDevice.TouchScreen | PointerDevice.Stylus
            grabPermissions: PointerHandler.ApprovesTakeOverByAnything
            property var samples: []
            property real pressLocalY: 0
            property real lastMoveTime: 0
            property bool tracking: false
            property bool ignored: false
            property bool canceled: false

            function recordSample(y) {
                const now = Date.now()
                lastMoveTime = now
                samples.push({ t: now, y: y })
                while (samples.length > 1 && now - samples[0].t > 140)
                    samples.shift()
            }
            function releaseVelocity() {
                if (samples.length < 2 || Date.now() - lastMoveTime >= 120)
                    return 0
                const first = samples[0]
                const last = samples[samples.length - 1]
                const dt = Math.max(1, last.t - first.t)
                return ((last.y - first.y) / dt) * 1000
            }

            onGrabChanged: (transition, point) => {
                if (transition === PointerDevice.CancelGrabExclusive
                    || transition === PointerDevice.CancelGrabPassive
                    || ((transition === PointerDevice.UngrabExclusive
                         || transition === PointerDevice.UngrabPassive)
                        && point.state !== EventPoint.Released)) {
                    canceled = true
                    closeEndTimer.stop()
                    tracking = false
                    d.suppressTiles = false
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
                d.suppressTiles = false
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
                    d.suppressTiles = false
                    samples = []
                    if (Launcher.menu.contextOpen || Launcher.menu.infoOpen) {
                        ignored = true
                        return
                    }
                    const pressLocal = d.mapFromItem(null, point.scenePressPosition)
                    pressLocalY = pressLocal.y
                    d.dragStartY = point.scenePressPosition.y
                    d.dragStartAmount = d.openAmount
                    recordSample(d.dragStartY)
                } else if (tracking) {
                    tracking = false
                    closeEndTimer.restart()
                }
            }
            onPointChanged: {
                if (!active || !tracking || ignored) return
                if (Launcher.menu.contextOpen || Launcher.menu.infoOpen) {
                    ignored = true
                    return
                }
                const curY = point.scenePosition.y
                recordSample(curY)
                const dy = curY - d.dragStartY
                if (!d.closing) {
                    if (Math.abs(dy) < 12) return
                    const startedOnGrab = pressLocalY < grab.height
                    if (dy > 0 && (startedOnGrab || drawerList.contentY <= 1)) {
                        d.closing = true
                        d.dragging = true
                        d.suppressTiles = true
                    } else {
                        d.suppressTiles = true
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
        visible: true
        anchors.right: parent.right
        y: drawerList.y
        width: Style.space(48)
        height: Math.max(0, drawerList.height - d.edge)
        onJump: (row) => d.showRow(row)
    }
}
