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
    property string pin: ""
    property string username: ""
    property string password: ""
    property string confirm: ""
    property string errorText: ""
    property string statusText: ""
    property bool busy: false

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
        })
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
            pin: win.pin
            busy: win.busy
            errorText: win.errorText
            onPeerUrlEdited: function (v) { win.peerUrl = v; win.errorText = "" }
            onPinEdited: function (v) { win.pin = v; win.errorText = "" }
            onPickController: function (url) { win.peerUrl = url; win.errorText = "" }
            onBack: win.page = "role"
            onJoin: function () {
                win.api("POST", "/api/setup/first-run/join",
                        { url: win.peerUrl, pin: win.pin }, function () { win.page = "account" })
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