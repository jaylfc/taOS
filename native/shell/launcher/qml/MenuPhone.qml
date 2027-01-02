// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Launcher

// The phone: the pinned apps in four columns, "All apps", and a dock with the first four pinned apps. On the home screen
// the page lies over the wallpaper (Launcher.qml draws a ground only behind lists), so what carries text here stands on
// glass of its own. The all-apps drawer slides up over the home page and follows the finger.
Item {
    id: m
    objectName: "phonePage"
    readonly property int bottomEdgeGuard: 24   // KWin overview owns the lowest 24 px
    property real openAmount: 0                 // 0 = home page, 1 = all-apps drawer open
    readonly property bool allOpen: openAmount >= 0.999
    property bool drawerSettledOpen: false      // true once fully open (sort/layout synced after slide)
    property string savedSort: ""
    property bool opening: false
    property bool scrollingGrid: false
    property bool suppressTiles: false
    property real openStartY: 0
    property real openStartAmount: 0
    readonly property real edge: Style.space(12)
    readonly property real gap: Style.space(8)
    readonly property bool pageOn: openAmount < 0.999 && !Launcher.actionsMode

    function animateDrawerTo(target) {
        slideAnim.stop()
        if (Style.reduceMotion) {
            openAmount = target
            return
        }
        slideAnim.to = target
        slideAnim.duration = 220
        slideAnim.start()
    }
    function openDrawer() {
        drawer.resetScroll()
        animateDrawerTo(1)
    }
    function closeDrawer() {
        animateDrawerTo(0)
    }
    function goHome() {
        slideAnim.stop()
        openAmount = 0
        suppressTiles = false
        grid.positionViewAtBeginning()
    }

    // Drawer displays pre-built allAzRows from frame 1 (zero rebuild stutter during swipe).
    // Sync sort/layout only once settled open, and restore the user's previous sort on close.
    onOpenAmountChanged: {
        if (openAmount >= 0.999 && !drawerSettledOpen) {
            drawerSettledOpen = true
            savedSort = Launcher.menu.sort
            Launcher.menu.setSort("az")
            Launcher.menu.setLayout("phone-all")
            Launcher.menu.setColumns("all", 4)
            drawer.forceActiveFocus()
        } else if (openAmount <= 0.001 && drawerSettledOpen) {
            drawerSettledOpen = false
            if (savedSort !== "") {
                Launcher.menu.setSort(savedSort)
                savedSort = ""
            }
            Launcher.menu.setLayout("phone")
        }
    }

    NumberAnimation {
        id: slideAnim
        target: m
        property: "openAmount"
        easing.type: Easing.OutCubic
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
        interactive: contentHeight > height && !m.opening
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
            onActivated: if (!m.opening && !m.suppressTiles && m.openAmount <= 0.001) Launcher.menu.activate("pinned", place)
            onContextRequested: if (!m.opening && !m.suppressTiles && m.openAmount <= 0.001) Launcher.menu.openContextFor("pinned", place)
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
        onPressed: if (!m.suppressTiles) m.openDrawer()
    }
    PhoneDock {
        id: dock
        visible: m.pageOn
        tileBlocked: m.opening || m.suppressTiles || m.openAmount > 0.001
        width: Math.min(parent.width - 2 * m.edge, Style.space(516))
        height: Style.space(84)
        anchors.horizontalCenter: parent.horizontalCenter
        y: parent.height - height - m.edge
    }

    // Gradual dim over home page as the drawer rises (max 40%).
    Rectangle {
        anchors.fill: parent
        visible: m.openAmount > 0.001 && !Launcher.actionsMode
        color: Style.scrim
        opacity: Math.min(0.4, 0.4 * m.openAmount)
        Accessible.ignored: true
    }

    Timer {
        id: openEndTimer
        interval: 0
        repeat: false
        onTriggered: {
            const wasScrolling = m.scrollingGrid
            const wasOpening = m.opening
            const curAmt = m.openAmount
            const vel = openPoint.releaseVelocity()
            m.scrollingGrid = false
            m.opening = false
            m.suppressTiles = false
            if (wasScrolling || !wasOpening) return
            if (openPoint.canceled)
                m.animateDrawerTo(0)
            else if (curAmt >= 0.28 || vel < -450)
                m.animateDrawerTo(1)
            else
                m.animateDrawerTo(0)
        }
    }

    // Passive PointHandler overlay above the page: sees touches starting on tiles, dock, or bare wallpaper,
    // never blocks tap/long-press or native Flickable scrolling, respects lowest 24 px, catches mid-animation slides.
    Item {
        id: openOverlay
        anchors.fill: parent
        z: 10
        visible: m.pageOn
        PointHandler {
            id: openPoint
            target: null
            acceptedDevices: PointerDevice.TouchScreen | PointerDevice.Stylus
            grabPermissions: PointerHandler.ApprovesTakeOverByAnything
            property var samples: []
            property real pressLocalY: 0
            property real pressLocalX: 0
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
                    openEndTimer.stop()
                    tracking = false
                    m.scrollingGrid = false
                    m.suppressTiles = false
                    if (m.opening) {
                        m.opening = false
                        m.animateDrawerTo(0)
                    }
                }
            }
            onCanceled: {
                canceled = true
                openEndTimer.stop()
                tracking = false
                m.scrollingGrid = false
                m.suppressTiles = false
                if (m.opening) {
                    m.opening = false
                    m.animateDrawerTo(0)
                }
            }
            onActiveChanged: {
                if (active) {
                    openEndTimer.stop()
                    canceled = false
                    ignored = false
                    tracking = true
                    m.suppressTiles = false
                    samples = []
                    if (Launcher.menu.contextOpen || Launcher.menu.infoOpen) {
                        ignored = true
                        return
                    }
                    const pressLocal = m.mapFromItem(null, point.scenePressPosition)
                    pressLocalX = pressLocal.x
                    pressLocalY = pressLocal.y
                    if (pressLocal.y >= m.height - m.bottomEdgeGuard) {
                        ignored = true
                        return
                    }
                    if (slideAnim.running || (m.openAmount > 0.001 && m.openAmount < 0.999)) {
                        slideAnim.stop()
                        m.opening = true
                    }
                    m.openStartY = pressLocal.y
                    m.openStartAmount = m.openAmount
                    recordSample(pressLocal.y)
                } else if (tracking) {
                    tracking = false
                    openEndTimer.restart()
                }
            }
            onPointChanged: {
                if (!active || !tracking || ignored) return
                if (Launcher.menu.contextOpen || Launcher.menu.infoOpen) {
                    ignored = true
                    return
                }
                const curLocal = m.mapFromItem(null, point.scenePosition)
                recordSample(curLocal.y)
                const dy = pressLocalY - curLocal.y
                if (!m.opening && !m.scrollingGrid) {
                    if (Math.abs(dy) < 12) return
                    m.suppressTiles = true
                    if (dy < 0) {
                        ignored = true
                        return
                    }
                    const inGrid = pressLocalX >= grid.x && pressLocalX <= grid.x + grid.width
                                && pressLocalY >= grid.y && pressLocalY <= grid.y + grid.height
                    if (inGrid && grid.contentHeight > grid.height && grid.contentY + grid.height < grid.contentHeight - 1) {
                        m.scrollingGrid = true
                        return
                    }
                    slideAnim.stop()
                    m.openStartAmount = m.openAmount
                    m.opening = true
                }
                if (m.scrollingGrid) return
                if (m.opening) {
                    m.openAmount = Math.max(0, Math.min(1, m.openStartAmount + dy / Math.max(1, m.height)))
                }
            }
        }
    }

    // ------------------------------------------------ slide-up drawer
    PhoneDrawer {
        id: drawer
        visible: m.openAmount > 0.001 && !Launcher.actionsMode
        x: 0
        y: m.height * (1 - m.openAmount)
        width: m.width
        height: m.height
        openAmount: m.openAmount
        onCloseRequested: m.closeDrawer()
        onAppLaunched: m.goHome()
        onDragProgress: (amt) => { slideAnim.stop(); m.openAmount = amt }
        onDragFinished: (amt, velY) => {
            if (amt <= 0.72 || velY > 450)
                m.animateDrawerTo(0)
            else
                m.animateDrawerTo(1)
        }
        onDragCancelled: m.animateDrawerTo(1)
    }

    ActionsList { visible: Launcher.actionsMode; anchors.fill: parent }
}
