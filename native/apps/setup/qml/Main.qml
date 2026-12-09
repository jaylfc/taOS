// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos 1.0
import Taos.Style 1.0

// taOS Setup: the first-run wizard. One window, four pages (role, join, account,
// done), a step rail on the left on desktop, a step row on top on phone width.
// The wizard is a face over the controller: every answer is a POST to
// /api/setup/first-run/... (tinyagentos/routes/first_run.py). It keeps no state
// of its own except the page it is on and the form fields.
TaosWindow {
    id: win
    width: 860
    height: 600
    minimumWidth: 480
    minimumHeight: 480
    title: qsTr("taOS Setup")
    objectName: "setupWindow"
    palette.window: TaosStyle.ground
    palette.windowText: TaosStyle.text
    palette.text: TaosStyle.text
    palette.base: TaosStyle.surface

    // ---- fullscreen (fix round item 3): the session launches taos-setup --fullscreen at first graphical login.
    //      This property drives the window visibility; the test (tst_setup.cpp) asserts the state change.
    property bool fullscreen: false
    onFullscreenChanged: {
        if (fullscreen)
            win.visibility = Window.FullScreen
        else
            win.visibility = Window.AutomaticVisibility
    }

    // ---- controller state ----------------------------------------------------------
    property string page: "role"            // role | join | account | done
    property string role: ""               // controller | join (chosen on the role page)
    property string machineName: ""
    property string peerUrl: ""
    property string username: ""
    property string password: ""
    property string confirm: ""
    property string errorText: ""
    property string statusText: ""
    property bool busy: false
    // Join pairing (item 4, lead msg 10077, manual PIN): the code this machine
    // shows, the owner's decision as the poll reports it, and the identity the
    // machine announced with. Empty pairingCode = the join form; a code = the
    // owner is deciding (the poll timer runs while this page is up).
    property string pairingCode: ""
    property string pairingStatus: ""
    property string workerName: ""
    property string workerUrl: ""

    // A phone-width window (narrower than the step rail can sit beside the page).
    readonly property bool narrow: width < 640

    // ---- the controller -----------------------------------------------------------
    function api(method, path, body, callback) {
        win.busy = true
        win.errorText = ""
        Taos.http(method, path, {}, body || {}, function (ok, value, error) {
            win.busy = false
            if (!ok) { win.errorText = error || qsTr("The controller did not answer."); return }
            if (callback) callback(value)
        })
    }

    function refresh() {
        // On first run there is no controller yet, so this GET fails by design: stay
        // on the role page and say nothing. Only a reachable controller that answers
        // changes the page (a machine that is already set up opens on the done page).
        win.busy = true
        Taos.http("GET", "/api/setup/first-run", {}, {}, function (ok, value, error) {
            win.busy = false
            if (!ok) return   // no controller yet: the role page is the right place to be
            win.machineName = value.machine_name || ""
            if (value.complete) { win.page = "done"; win.statusText = qsTr("This machine is set up.") }
            // Resume an interrupted join: a pairing in progress (a code was issued
            // and the owner has not approved yet) goes back to the join page and
            // keeps polling, instead of stranding the person on the role page.
            if (!value.complete && value.mode === "join" && value.join) {
                win.role = "join"
                win.peerUrl = "http://" + (value.join.joined_host || "")
                win.pairingCode = value.join.pairing_code || ""
                win.workerName = value.join.worker_name || ""
                win.workerUrl = value.join.worker_url || ""
                win.pairingStatus = value.join.paired_ts ? "paired" : "awaiting_approval"
                win.page = "join"
            }
        })
    }

    // Poll the join pairing while the owner decides (item 4). One manual-claim
    // poll per tick; the controller's claim is single-use, so a paired result is
    // terminal and the poll stops. Bounded to the join page only.
    Timer {
        id: joinPoll
        interval: 3000
        repeat: true
        running: win.page === "join" && win.pairingCode.length > 0
                 && win.pairingStatus !== "paired"
        onTriggered: {
            Taos.http("GET", "/api/setup/first-run/join/status", {}, {},
                function (ok, value, error) {
                    if (!ok) { win.errorText = error || qsTr("The controller did not answer."); return }
                    win.pairingStatus = value.status || ""
                    if (value.status === "paired") {
                        win.page = "done"
                        win.statusText = qsTr("This machine is joined and registered.")
                    }
                })
        }
    }

    Component.onCompleted: {
        win.refresh()
        // Fix round item 3: the session launches taos-setup --fullscreen; read it from argv.
        if (Qt.application.arguments.includes("--fullscreen"))
            win.fullscreen = true
    }

    // ---- layout ---------------------------------------------------------------------
    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // Step rail (desktop) or step row (phone).
        StepRail {
            Layout.fillWidth: true
            visible: !win.narrow
            activePage: win.page
            onGoTo: function (p) { if (p !== "done") win.page = p }
        }
        StepRow {
            Layout.fillWidth: true
            visible: win.narrow
            activePage: win.page
            onGoTo: function (p) { if (p !== "done") win.page = p }
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Loader {
                id: pageLoader
                anchors.fill: parent
                sourceComponent: {
                    if (win.page === "join") return joinPage
                    if (win.page === "account") return accountPage
                    if (win.page === "done") return donePage
                    return setupPage
                }
            }
        }
    }

    // ---- pages ----------------------------------------------------------------------
    Component {
        id: setupPage
        SetupPage {
            role: win.role
            machineName: win.machineName
            busy: win.busy
            errorText: win.errorText
            onMachineNameEdited: function (v) { win.machineName = v; win.errorText = "" }
            onContinueSetup: function (chosen) {
                // The machine name is the worker identity a join announces with
                // (item 4), so a join needs it before anything else.
                if (chosen === "join" && win.machineName.trim().length === 0) {
                    win.errorText = qsTr("Name this machine first.")
                    return
                }
                win.role = chosen
                win.api("POST", "/api/setup/first-run/mode", { mode: chosen }, function () {
                    if (chosen === "join") win.page = "join"
                    else win.page = "account"
                })
            }
        }
    }
    Component {
        id: joinPage
        JoinPage {
            peerUrl: win.peerUrl
            pairingCode: win.pairingCode
            pairingStatus: win.pairingStatus
            workerName: win.workerName
            workerUrl: win.workerUrl
            busy: win.busy
            errorText: win.errorText
            onPeerUrlEdited: function (v) { win.peerUrl = v; win.errorText = "" }
            onPickController: function (url) { win.peerUrl = url; win.errorText = "" }
            onBack: function () {
                // No way back to the pairing panel once a code is issued: the
                // person waits for the owner (the poll runs), or restarts.
                win.page = "role"
            }
            onJoin: function () {
                win.api("POST", "/api/setup/first-run/join",
                        { url: win.peerUrl, machine_name: win.machineName },
                        function (value) {
                            win.pairingCode = value.pairing_code || ""
                            win.workerName = value.worker_name || ""
                            win.workerUrl = value.worker_url || ""
                            win.pairingStatus = value.status || "awaiting_approval"
                        })
            }
        }
    }
    Component {
        id: accountPage
        AccountPage {
            username: win.username
            password: win.password
            confirm: win.confirm
            busy: win.busy
            errorText: win.errorText
            onUsernameEdited: function (v) { win.username = v; win.errorText = "" }
            onPasswordEdited: function (v) { win.password = v; win.errorText = "" }
            onConfirmEdited: function (v) { win.confirm = v; win.errorText = "" }
            onBack: function () { win.page = win.role === "join" ? "join" : "role" }
            onFinish: function () {
                if (win.password !== win.confirm) { win.errorText = qsTr("The two passwords do not match."); return }
                win.api("POST", "/api/setup/first-run/complete",
                        { username: win.username, password: win.password }, function () {
                    win.page = "done"
                    win.statusText = qsTr("This machine is set up.")
                })
            }
        }
    }
    Component {
        id: donePage
        DonePage {
            statusText: win.statusText
            onFinished: { Qt.quit() }
        }
    }
}