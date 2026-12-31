// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// The one action of an app as its state says it: Get, Installing with progress, Open, Update, Try again. Every place
// uses this component; the install state is read from the engine so a row, the hero and the app page agree.
// `compact` is the small quiet pill of a row. `prominent` paints Get and Open in the accent; `large` is the app page's.
RowLayout {
    id: root
    property var engine
    property var entry: ({})
    property bool compact: true
    property bool prominent: !compact
    property bool large: false
    property bool showRemove: false
    property string pick: ""
    property bool hideReview: false   // the detail page shows the review card itself
    signal review()
    readonly property var st: engine && entry.id ? (engine.revision >= 0 ? engine.installState(entry.id) : ({})) : ({})
    readonly property var up: engine && entry.id && engine.revision >= 0 ? engine.updateState(entry.id) : ({})
    readonly property string state: st.state ? st.state : "idle"
    readonly property bool inst: entry.installed === true
    readonly property string kind: entry.kind ? entry.kind : ""
    readonly property bool idleOrDone: state === "idle" || state === "installed"
    readonly property string nm: entry.name ? entry.name : ""
    // only a container app has an update the Store can run; the engine knows it after the publisher was asked
    readonly property bool updatable: inst && kind === "containerapp" && idleOrDone && (up.state === "available" || up.state === "updating")
    readonly property bool busy: state === "installing" || state === "removing" || state === "moving" || up.state === "updating"
    readonly property real pillHeight: large ? Look.minHit : compact ? Look.storePill : Look.phoneRoom(Window.width) ? Look.minHit : 36
    spacing: Look.space2

    component Act: PillButton {
        big: true
        compact: root.compact
        implicitHeight: root.pillHeight
        implicitWidth: Math.max(Look.storePillMin, implicitContentWidth + (root.large ? 2 * Look.space5 : 2 * Look.space4 - 4))
        variant: root.prominent ? "primary" : "tint"
    }

    // progress while installing, updating, moving or removing
    Item {
        visible: root.busy
        implicitHeight: root.pillHeight
        implicitWidth: Math.max(Look.storeProgress, label.implicitWidth + 2 * Look.space4)
        Accessible.role: Accessible.ProgressBar
        Accessible.name: (root.st.text ? root.st.text : root.up.text ? root.up.text : qsTr("Working"))
                         + (root.st.percent >= 0 ? ", " + Math.round(root.st.percent) + "%" : "")
        Rectangle { anchors.fill: parent; radius: height / 2; color: Look.control }
        TaosText {
            id: label
            anchors.centerIn: parent
            anchors.verticalCenterOffset: -2
            text: root.st.percent >= 0 ? Math.round(root.st.percent) + "%" : qsTr("Working")
            tabular: true
            font.pixelSize: Look.small
            font.weight: Font.DemiBold
        }
        ProgressTrack {
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: Look.space3; rightMargin: Look.space3; bottomMargin: Look.storeBarInset }
            implicitHeight: Look.storeBar
            height: Look.storeBar
            indeterminate: !(root.st.percent >= 0)
            value: root.st.percent >= 0 ? root.st.percent / 100 : 0
            Accessible.ignored: true
        }
    }
    Act {
        visible: root.state === "consent" && !root.hideReview
        text: qsTr("Review"); variant: "primary"
        accessibleName: qsTr("Review what %1 needs before installing").arg(root.nm)
        onClicked: root.review()
    }
    Act {
        visible: root.state === "failed" && root.st.op !== "move" && root.st.op !== "update"
        text: qsTr("Try again")
        accessibleName: qsTr("Retry installing %1").arg(root.nm)
        onClicked: { root.engine.dismiss(root.entry.id); root.engine.install(root.entry.id, root.pick) }
    }
    // Flathub and Debian: the page tells about the app, installing comes later. On that page there is nothing to press.
    Act {
        visible: root.kind === "sysapp" && !root.hideReview
        text: qsTr("Details")
        accessibleName: qsTr("Details of %1").arg(root.nm)
        onClicked: root.review()
    }
    // not installed
    Act {
        visible: root.idleOrDone && !root.inst && root.kind !== "webapp" && root.kind !== "sysapp" && root.kind !== ""
        text: qsTr("Get")
        accessibleName: qsTr("Install %1").arg(root.nm)
        onClicked: root.engine.install(root.entry.id, root.pick)
    }
    // web apps: Get adds one, Add another adds a second with its own sign-in
    Act {
        visible: root.kind === "webapp"
        text: root.inst ? qsTr("Add another") : qsTr("Get")
        variant: root.inst || !root.prominent ? "tint" : "primary"
        accessibleName: root.inst ? qsTr("Add another copy of %1 with its own sign-in").arg(root.nm) : qsTr("Add %1 as a web app").arg(root.nm)
        enabled: root.engine ? !root.engine.webapps.adding() : false
        onClicked: root.engine.installWebapp(root.entry.id)
    }
    // a newer version: an update nobody has vouched for is read about on the app's page before it is pressed
    Act {
        visible: root.updatable && !root.busy && !(root.hideReview && root.up.unverified === true)   // the page itself offers that one
        text: qsTr("Update")
        variant: "primary"
        accessibleName: qsTr("Update %1").arg(root.nm)
        onClicked: root.up.unverified ? root.review() : root.engine.updateContainerApp(root.entry.id)
    }
    // installed
    Act {
        visible: root.idleOrDone && !root.updatable && !root.busy && root.inst && root.kind !== "webapp" && root.kind !== "model" && root.kind !== "plugin" && root.kind !== "desktopplugin" && root.kind !== "mcp" && root.kind !== ""
        text: qsTr("Open")
        accessibleName: qsTr("Open %1").arg(root.nm)
        onClicked: root.engine.open(root.entry.id)
    }
    Act {
        visible: root.idleOrDone && root.inst && (root.kind === "model" || root.kind === "plugin" || root.kind === "desktopplugin" || root.kind === "mcp")
        text: qsTr("Installed"); glyph: "check"; variant: "outline"; enabled: false
        accessibleName: qsTr("%1 is installed").arg(root.nm)
    }
    Act {
        visible: root.showRemove && root.idleOrDone && root.inst && root.kind !== "webapp" && root.kind !== ""
        text: qsTr("Remove"); variant: "outline"
        accessibleName: qsTr("Remove %1").arg(root.nm)
        onClicked: root.engine.remove(root.entry.id)
    }
}
