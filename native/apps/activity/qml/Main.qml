// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos 1.0
import Taos.Style 1.0
import Taos.Apps 1.0
import Taos.Activity 1.0

// Activity (registry id `dashboard`): a thin face over ActivityEngine and ModelActivityFeed. All data comes from
// the controller through the foundation; the only state kept here is which page is shown (and the views' own
// scroll, opened cards and filters).
TaosWindow {
    id: win
    width: 1240; height: 800
    minimumWidth: 340; minimumHeight: 480
    title: qsTr("Activity")
    readonly property bool phone: Look.isCompact(width)
    readonly property bool signedIn: Taos.session.state === Session.SignedIn
    // Polling and the stream run only while the window can be seen.
    readonly property bool seen: visible && visibility !== Window.Minimized && visibility !== Window.Hidden
    readonly property bool admin: signedIn && Taos.session.user && Taos.session.user.is_admin === true
    property string page: "now"           // now | models | jobs | devices | programs

    connectionText: Taos.client.connectionState === Client.Reconnecting ? qsTr("Can't reach the controller. Retrying.") : ""

    ActivityEngine { id: engine; objectName: "engine"; active: win.seen && win.signedIn }
    ModelActivityFeed { id: theFeed; objectName: "feed"; active: engine.active }

    function showProcesses() { page = "programs" }
    function showModelActivity() { page = "models" }
    function back() { page = "now" }

    // Refresh when the window becomes the active one (the web app's focus hook).
    onActiveChanged: if (active && engine.active) engine.refresh()

    Shortcut { sequences: ["Ctrl+R", "F5"]; enabled: win.signedIn; onActivated: engine.refresh() }
    Shortcut { sequences: ["Escape", "Back"]; enabled: win.phone && win.page !== "now" && engine.restartPhase === 0; onActivated: win.back() }

    RowLayout {
        anchors.fill: parent
        anchors.topMargin: win.connectionText.length > 0 ? 32 : 0
        spacing: 0
        visible: win.signedIn

        ActivitySide {
            visible: !win.phone
            Layout.preferredWidth: Look.sideNarrow
            Layout.maximumWidth: Look.sideNarrow
            Layout.fillHeight: true
            eng: engine; feed: theFeed
            current: win.page
            onChosen: (p) => win.page = p
        }
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0
            StatusBanner {
                Layout.fillWidth: true
                // a reading is on screen but the newest one did not come
                text: engine.phase === ActivityEngine.Ready && engine.errorText !== "" && win.connectionText === ""
                      ? qsTr("%1 Showing the last reading.").arg(engine.errorText) : ""
                glyph: engine.errorKind === "offline" ? "wifi-off" : "alert"
                actionText: text !== "" ? qsTr("Try again") : ""
                onAction: engine.refresh()
            }
            Loader {
                Layout.fillWidth: true
                Layout.fillHeight: true
                sourceComponent: engine.phase !== ActivityEngine.Ready ? stateView
                               : win.page === "models" ? modelsView : win.page === "jobs" ? jobsView
                               : win.page === "devices" ? devicesView : win.page === "programs" ? programsView
                               : win.phone ? phoneView : nowView
            }
        }
    }

    Component { id: stateView; StatePage { eng: engine } }
    Component { id: nowView; NowPage { eng: engine; feed: theFeed; admin: win.admin } }
    Component { id: phoneView; PhoneHome { eng: engine; feed: theFeed; admin: win.admin; onOpened: (p) => win.page = p } }
    Component { id: modelsView; ModelsPage { eng: engine; feed: theFeed; phone: win.phone; onBack: win.back() } }
    Component { id: jobsView; JobsPage { eng: engine; phone: win.phone; onBack: win.back() } }
    Component { id: devicesView; DevicesPage { eng: engine; phone: win.phone; onBack: win.back() } }
    Component { id: programsView; ProgramsPage { eng: engine; phone: win.phone; onBack: win.back() } }

    RestartDialog { eng: engine }

    SignIn {
        anchors.fill: parent
        visible: !win.signedIn
    }
}
