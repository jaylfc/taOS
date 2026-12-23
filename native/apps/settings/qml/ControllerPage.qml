// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos 1.0
import Taos.Settings 1.0
import Taos.Style 1.0

// The Switch controller flow (tsk-edrlfa): shows the controller this device is
// signed in to and signs in to another one. After a successful switch every
// native app talks to the new controller: the per-user session file carries the
// new address, so each app picks it up (its next request is refused by the old
// controller and it restores the stored session).
// The page holds no password: it leaves the field as it is sent. Name and password are empty after a switch and
// when the session ends, and a typed password goes when the page is put away.
PageBase {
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

    Group {
        heading: qsTr("Signed in to")
        footnote: qsTr("All native apps on this device share this sign-in.")
        SRow {
            settingId: "controller.current"
            Txt {
                text: page.current.length ? page.current : qsTr("Not signed in")
                color: TaosStyle.textSecondary
                wrapMode: Text.NoWrap
                textFormat: Text.PlainText
            }
        }
    }

    Group {
        heading: qsTr("Switch controller")
        // A form row, not an SRow: the slot of an SRow is a single line.
        Item {
            id: form
            width: parent ? parent.width : 400
            implicitHeight: formCol.implicitHeight + 24
            Accessible.role: Accessible.Grouping
            Accessible.name: qsTr("Switch controller")
            Rectangle {
                anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 16 }
                height: 1
                color: TaosStyle.hairline
            }
            ColumnLayout {
                id: formCol
                anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter }
                anchors.leftMargin: 16
                anchors.rightMargin: 16
                // on a phone each field has its 44 px reach; how tall a field is depends on the font
                spacing: TaosStyle.phoneRoom(Window.width) ? Math.max(12, TaosStyle.minHit - addr.implicitHeight) : 8
                Txt {
                    Layout.fillWidth: true
                    text: Settings.catalog.title("controller.switch")
                    textFormat: Text.PlainText
                    Accessible.ignored: true
                }
                Txt {
                    Layout.fillWidth: true
                    visible: text.length > 0
                    text: page.error.length ? page.error : Settings.catalog.description("controller.switch")
                    textFormat: Text.PlainText
                    font.pixelSize: 12
                    color: page.error.length ? TaosStyle.danger : TaosStyle.textSecondary
                    wrapMode: Text.WordWrap
                    Accessible.ignored: true
                }
                C.TextField {
                    id: addr
                    TouchTarget {}
                    Layout.fillWidth: true
                    placeholderText: qsTr("http://controller:6969")
                    color: TaosStyle.text
                    placeholderTextColor: TaosStyle.textTertiary
                    selectionColor: TaosStyle.selection
                    selectedTextColor: TaosStyle.text
                    font.family: "Inter"
                    font.pixelSize: TaosStyle.bodySize
                    Accessible.name: qsTr("Controller address")
                    Accessible.role: Accessible.EditableText
                    onTextChanged: page.address = text
                    background: Rectangle {
                        radius: 7
                        color: TaosStyle.track
                        border.width: addr.activeFocus ? 2 : 1
                        border.color: addr.activeFocus ? TaosStyle.focusRing : TaosStyle.hairline
                    }
                }
                C.TextField {
                    id: user
                    TouchTarget {}
                    Layout.fillWidth: true
                    placeholderText: qsTr("Username (optional)")
                    color: TaosStyle.text
                    placeholderTextColor: TaosStyle.textTertiary
                    selectionColor: TaosStyle.selection
                    selectedTextColor: TaosStyle.text
                    font.family: "Inter"
                    font.pixelSize: TaosStyle.bodySize
                    Accessible.name: qsTr("Username")
                    Accessible.role: Accessible.EditableText
                    onTextChanged: page.username = text
                    background: Rectangle {
                        radius: 7
                        color: TaosStyle.track
                        border.width: user.activeFocus ? 2 : 1
                        border.color: user.activeFocus ? TaosStyle.focusRing : TaosStyle.hairline
                    }
                }
                C.TextField {
                    id: pass
                    TouchTarget {}
                    Layout.fillWidth: true
                    echoMode: TextInput.Password
                    placeholderText: page.username.trim().length ? qsTr("Password") : qsTr("No account: leave blank")
                    color: TaosStyle.text
                    placeholderTextColor: TaosStyle.textTertiary
                    selectionColor: TaosStyle.selection
                    selectedTextColor: TaosStyle.text
                    font.family: "Inter"
                    font.pixelSize: TaosStyle.bodySize
                    Accessible.name: qsTr("Password")
                    Accessible.role: Accessible.EditableText
                    background: Rectangle {
                        radius: 7
                        color: TaosStyle.track
                        border.width: pass.activeFocus ? 2 : 1
                        border.color: pass.activeFocus ? TaosStyle.focusRing : TaosStyle.hairline
                    }
                }
                RowLayout {
                    Layout.topMargin: TaosStyle.isCompact(Window.width) ? 1 : 0
                    spacing: 8
                    Btn {
                        text: qsTr("Switch")
                        kind: "accent"
                        enabled: page.canSwitch
                        onClicked: page.doSwitch()
                    }
                    Txt {
                        visible: page.busy
                        text: qsTr("Switching...")
                        color: TaosStyle.textSecondary
                        font.pixelSize: 12
                    }
                }
            }
        }
    }
}