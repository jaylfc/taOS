// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos 1.0
import Taos.Apps 1.0
import Taos.Settings 1.0

// The Switch controller flow (tsk-edrlfa): shows the controller this device is
// signed in to and signs in to another one. After a successful switch every
// native app talks to the new controller: the per-user session file carries the
// new address, so each app picks it up (its next request is refused by the old
// controller and it restores the stored session).
// The page holds no password: it leaves the field as it is sent. Name and password are empty after a switch and
// when the session ends, and a typed password goes when the page is put away.
PageFrame {
    id: page
    sectionId: "controller"

    readonly property string current: Taos.session.baseUrl
    property string address: ""
    property string username: ""
    property string error: ""

    readonly property bool busy: Taos.session.state === Session.SigningIn
    readonly property bool canSwitch: !busy && address.trim().length > 0

    function doSwitch() {
        if (!canSwitch) return
        error = ""
        const secret = pass.text
        pass.text = ""
        switching = true   // a refused switch ends in SignedOut too, and keeps the name for another try
        Taos.session.switchController(address.trim(), username.trim(), secret)
    }
    property bool switching: false
    onVisibleChanged: if (!visible) pass.text = ""

    Connections {
        target: Taos.session
        function onStateChanged() {
            if (Taos.session.state === Session.SigningIn) return
            const ended = Taos.session.state === Session.SignedOut
            if (ended && page.switching) return
            if (!ended) page.error = ""
            page.switching = false
            user.text = ""
            pass.text = ""
        }
        function onSignInFailed(err) {
            page.switching = false
            page.error = err.userMessage
        }
    }

    SettingGroup {
        heading: qsTr("Signed in to")
        footnote: qsTr("All native apps on this device share this sign-in.")
        SettingRow {
            settingId: "controller.current"
            BodyText {
                text: page.current.length ? page.current : qsTr("Not signed in")
                color: Look.textSecondary
                wrapMode: Text.WrapAnywhere
                Layout.maximumWidth: 320
            }
        }
    }

    SettingGroup {
        settingId: "controller.switch"
        heading: qsTr("Switch controller")
        // A form, not a row: a row's control slot is a single line.
        Item {
            id: form
            width: parent ? parent.width : 400
            implicitHeight: formCol.implicitHeight + 24
            Accessible.role: Accessible.Grouping
            Accessible.name: qsTr("Switch controller")
            ColumnLayout {
                id: formCol
                anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter }
                anchors.leftMargin: 18
                anchors.rightMargin: 18
                // on a phone each field has its 44 px reach; how tall a field is depends on the font
                spacing: Look.phoneRoom(Window.width) ? Math.max(12, Look.minHit - addr.implicitHeight) : 8
                BodyText {
                    Layout.fillWidth: true
                    visible: text.length > 0
                    text: page.error.length ? page.error : Settings.catalog.description("controller.switch")
                    font.pixelSize: Look.line
                    color: page.error.length ? Look.danger : Look.textSecondary
                }
                TaosField {
                    id: addr
                    pill: true
                    Layout.fillWidth: true
                    Layout.preferredHeight: 36
                    placeholderText: qsTr("http://controller:6969")
                    accessibleName: qsTr("Controller address")
                    onTextChanged: page.address = text
                }
                TaosField {
                    id: user
                    pill: true
                    Layout.fillWidth: true
                    Layout.preferredHeight: 36
                    placeholderText: qsTr("Username (optional)")
                    accessibleName: qsTr("Username")
                    onTextChanged: page.username = text
                }
                TaosField {
                    id: pass
                    pill: true
                    Layout.fillWidth: true
                    Layout.preferredHeight: 36
                    echoMode: TextInput.Password
                    placeholderText: page.username.trim().length ? qsTr("Password") : qsTr("No account: leave blank")
                    accessibleName: qsTr("Password")
                }
                RowLayout {
                    Layout.topMargin: Look.phoneRoom(Window.width) ? 1 : 0
                    spacing: 8
                    PillButton { big: true;
                        text: qsTr("Switch")
                        variant: "primary"
                        enabled: page.canSwitch
                        onClicked: page.doSwitch()
                    }
                    BodyText {
                        visible: page.busy
                        text: qsTr("Switching...")
                        color: Look.textSecondary
                        font.pixelSize: Look.line
                    }
                }
            }
        }
    }
}
