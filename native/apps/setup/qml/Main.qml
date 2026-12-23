// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos 1.0
import Taos.Style 1.0

// taOS Setup: the first-run wizard. One window, five pages (welcome, role,
// join, account, done), a step rail on the left on desktop, a step row on top
// on phone width. The wizard is a face over the controller: every answer is a
// POST to /api/setup/first-run/... (tinyagentos/routes/first_run.py). It keeps
// no state of its own except the page it is on and the form fields.
//
// Polish pass (lead msg 10125): branded welcome first, one button style (the
// Btn component, primary and secondary kinds), the approved-pairing success
// state with a Continue, step completion marks, plain wording, friendly errors.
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
    property string page: "welcome"      // welcome | role | join | account | done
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

    // The owner's password stays only until it is handed to the controller. It also goes on leaving the account step,
    // on Escape and when the window is hidden or closed; after a failure it is typed again.
    function forgetPassword() { win.password = ""; win.confirm = "" }
    onPageChanged: forgetPassword()
    onVisibleChanged: if (!visible) forgetPassword()
    onClosing: forgetPassword()
    Shortcut { sequences: ["Escape"]; enabled: win.page === "account"; onActivated: win.forgetPassword() }

    // A phone-width window (narrower than the step rail can sit beside the page).
    readonly property bool narrow: width < 640

    // ---- the controller -----------------------------------------------------------
    // Friendly wording (msg 10125 item 6): the controller's own error text is
    // already a sentence; the ones a first-run person actually meets are
    // rewritten in plain words here. Anything else passes through unchanged.
    function friendlyError(error) {
        var e = error || ""
        if (e.indexOf("not reachable") >= 0)
            return qsTr("We could not reach that controller. Check the address, and that the other machine is on and on this network.")
        if (e.indexOf("setup already complete") >= 0)
            return qsTr("This machine is already set up.")
        if (e.indexOf("machine_name is required") >= 0)
            return qsTr("Give this machine a name first.")
        if (e.indexOf("username is required") >= 0)
            return qsTr("Choose a username.")
        if (e.indexOf("password must be at least 8") >= 0)
            return qsTr("Use a password with at least 8 characters.")
        if (e.indexOf("host is required") >= 0)
            return qsTr("Enter the controller's address.")
        if (e.indexOf("port must be") >= 0)
            return qsTr("That address uses a port taOS does not allow. The controller listens on a port between 30000 and 32767.")
        if (e.indexOf("no join in progress") >= 0)
            return qsTr("There is no pairing in progress. Start the join again.")
        if (e.indexOf("pairing with the controller failed") >= 0)
            return qsTr("The pairing with the controller failed. Check the code and try again.")
        if (e.indexOf("registration with the controller failed") >= 0)
            return qsTr("This machine could not finish registering. Try again.")
        if (e.indexOf("console-only") >= 0)
            return qsTr("Setup must be run on this machine's own screen.")
        return e.length > 0 ? e : qsTr("The controller did not answer.")
    }

    function api(method, path, body, callback) {
        win.busy = true
        win.errorText = ""
        Taos.http(method, path, {}, body || {}, function (ok, value, error) {
            win.busy = false
            if (!ok) { win.errorText = win.friendlyError(error); return }
            if (callback) callback(value)
        })
    }

    function refresh() {
        // On first run there is no controller yet, so this GET fails by design: stay
        // on the welcome page and say nothing. Only a reachable controller that answers
        // changes the page (a machine that is already set up opens on the done page).
        win.busy = true
        Taos.http("GET", "/api/setup/first-run", {}, {}, function (ok, value, error) {
            win.busy = false
            if (!ok) return   // no controller yet: the welcome page is the right place to be
            win.machineName = value.machine_name || ""
            if (value.complete) { win.page = "done"; win.statusText = qsTr("This machine is set up.") }
            // Resume an interrupted join: a pairing in progress (a code was issued
            // and the owner has not approved yet) goes back to the join page and
            // keeps polling, instead of stranding the person on the welcome page.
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
    // terminal and the poll stops. Bounded to the join page only. On approval the
    // page stays up and shows the success state; the person presses Continue
    // (msg 10125 item 4), which moves to done.
    Timer {
        id: joinPoll
        interval: 3000
        repeat: true
        running: win.page === "join" && win.pairingCode.length > 0
                 && win.pairingStatus !== "paired"
        onTriggered: {
            Taos.http("GET", "/api/setup/first-run/join/status", {}, {},
                function (ok, value, error) {
                    if (!ok) { win.errorText = win.friendlyError(error); return }
                    win.pairingStatus = value.status || ""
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
            role: win.role
            onGoTo: function (p) { if (p !== "done") win.page = p }
        }
        StepRow {
            Layout.fillWidth: true
            visible: win.narrow
            activePage: win.page
            role: win.role
            onGoTo: function (p) { if (p !== "done") win.page = p }
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Loader {
                id: pageLoader
                anchors.fill: parent
                sourceComponent: {
                    if (win.page === "welcome") return welcomePage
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
        id: welcomePage
        WelcomePage {
            onStarted: win.page = "role"
        }
    }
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
                    win.errorText = qsTr("Give this machine a name first, so the controller can find it.")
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
            // Approved (msg 10125 item 4): the success state's primary button.
            onPairingContinue: {
                win.page = "done"
                win.statusText = qsTr("This machine is joined and registered.")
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
                if (win.password !== win.confirm) {
                    win.forgetPassword()
                    win.errorText = qsTr("The two passwords do not match.")
                    return
                }
                win.api("POST", "/api/setup/first-run/complete",
                        { username: win.username, password: win.password }, function () {
                    win.page = "done"
                    win.statusText = qsTr("This machine is set up.")
                })
                win.forgetPassword()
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