// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos 1.0
import Taos.Mail 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

TaosWindow {
    id: win
    width: 1200
    height: 760
    minimumWidth: 360
    minimumHeight: 560
    title: qsTr("Mail")

    readonly property bool signedIn: Taos.session.state === Session.SignedIn
    readonly property bool narrow: width < 760
    property alias engine: mail
    connectionText: Taos.client.connectionState === Client.Reconnecting ? qsTr("Can't reach the controller. Retrying.") : ""

    MailEngine {
        id: mail
        objectName: "engine"
        running: win.signedIn
        windowActive: win.active
    }

    readonly property bool textInputFocused: win.activeFocusItem && (win.activeFocusItem.metaObject.className.includes("TextEdit") || win.activeFocusItem.metaObject.className.includes("TextInput") || win.activeFocusItem.metaObject.className.includes("TextArea") || win.activeFocusItem.metaObject.className.includes("Field"))

    Shortcut {
        sequence: "Ctrl+N"
        enabled: win.signedIn
        onActivated: mail.openCompose()
    }
    Shortcut {
        sequence: "C"
        enabled: win.signedIn && !mail.composeOpen && !textInputFocused
        onActivated: mail.openCompose()
    }
    Shortcut {
        sequence: "R"
        enabled: win.signedIn && !mail.composeOpen && mail.selectedUid !== "" && !textInputFocused
        onActivated: mail.openReply()
    }
    Shortcut {
        sequence: "J"
        enabled: win.signedIn && !mail.composeOpen && !textInputFocused
        onActivated: mail.selectNext()
    }
    Shortcut {
        sequence: "K"
        enabled: win.signedIn && !mail.composeOpen && !textInputFocused
        onActivated: mail.selectPrevious()
    }
    Shortcut {
        sequence: "/"
        enabled: win.signedIn && !mail.composeOpen && !textInputFocused
        onActivated: {
            if (win.narrow)
                phone.focusSearch()
            else
                desktop.focusSearch()
        }
    }
    Shortcut {
        sequence: "Ctrl+Return"
        enabled: win.signedIn && mail.composeOpen
        onActivated: mail.send()
    }
    Shortcut {
        sequence: "Escape"
        enabled: mail.composeOpen
        onActivated: mail.closeCompose()
    }

    SignInForm { anchors.fill: parent; visible: !win.signedIn; appName: qsTr("Mail") }

    Item {
        anchors.fill: parent
        anchors.topMargin: win.connectionText.length > 0 ? 32 : 0
        visible: win.signedIn

        DesktopLayout {
            id: desktop
            anchors.fill: parent
            engine: mail
            visible: !win.narrow
        }

        PhoneLayout {
            id: phone
            anchors.fill: parent
            engine: mail
            visible: win.narrow
        }
    }
}
