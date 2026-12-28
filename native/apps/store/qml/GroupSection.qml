// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// An installed container app: the group it lives in, moving it, its licence and its updates.
ColumnLayout {
    id: root
    property var engine
    property var e: ({})
    property var st: ({})
    property string appId: ""
    property bool known: false
    property var moveDialog
    visible: root.known && root.e.kind === "containerapp" && root.e.installed === true
    objectName: "groupSection"
    Layout.fillWidth: true
    spacing: 6
    TaosText { text: qsTr("Where it lives"); font.pixelSize: Look.title; font.weight: Font.DemiBold
               Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text }
    Rectangle {
        Layout.fillWidth: true
        implicitHeight: groupFlow.implicitHeight + 24
        radius: Look.radiusCard; color: Look.surface
        border.width: 1; border.color: Look.hairline
        Flow {
            id: groupFlow
            x: 14; y: 12
            width: parent.width - 28
            spacing: 12
            ColumnLayout {
                width: Math.max(180, groupFlow.width - moveBtn.width - groupFlow.spacing)
                spacing: 2
                TaosText { objectName: "groupName"; text: root.e.groupName ? root.e.groupName : ""; font.weight: Font.DemiBold
                           Accessible.ignored: false; Accessible.role: Accessible.StaticText; Accessible.name: qsTr("App group: %1").arg(text) }
                TaosText { Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: Look.small; color: Look.textSecondary
                           text: [root.e.installedVersion ? qsTr("Version %1").arg(root.e.installedVersion) : "", root.e.licenceAcceptedText ? root.e.licenceAcceptedText : ""].filter(x => x).join("  ·  ") }
            }
            TaosButton {
                id: moveBtn
                objectName: "moveToGroup"
                text: qsTr("Move to group…"); variant: "outline"; compact: true
                enabled: root.st.state === "idle" || root.st.state === "installed"
                accessibleName: qsTr("Move %1 to another app group").arg(root.e.name ? root.e.name : "")
                onClicked: moveDialog.openFor(root.appId, root.e.name, root.e.group)
            }
        }
    }
    // an app installed before licences were recorded: say so, and let the person accept (or read) it now
    RowLayout {
        visible: root.e.needsLicenceAcceptance === true
        objectName: "licenceAcceptRow"
        Layout.bottomMargin: Look.phoneRoom(Window.width) ? 14 : 0
        Layout.fillWidth: true
        spacing: 8
        TaosText { Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: Look.small; color: Look.textSecondary
                   text: qsTr("You have not accepted the licence of %1 yet.").arg(root.e.name ? root.e.name : "")
                   Accessible.ignored: false; Accessible.role: Accessible.StaticText; Accessible.name: text }
        TaosButton { text: qsTr("Read it"); variant: "ghost"; compact: true; onClicked: Qt.openUrlExternally(root.e.licenceUrl) }
        TaosButton { objectName: "acceptLicence"; text: qsTr("I accept"); variant: "primary"; compact: true
                     accessibleName: qsTr("Accept the licence of %1").arg(root.e.name ? root.e.name : "")
                     onClicked: root.engine.acceptInstalledLicence(root.appId) }
    }
    RowLayout {
        visible: root.e.canUpdate === true
        Layout.fillWidth: true
        spacing: 8
        readonly property var up: root.engine.revision >= 0 ? root.engine.updateState(root.appId) : ({})
        TaosText { Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: Look.small; color: Look.textSecondary
                   text: parent.up.text ? parent.up.text : qsTr("Updates come from the publisher when you ask for them.")
                   Accessible.ignored: false; Accessible.role: Accessible.StaticText; Accessible.name: text }
        TaosButton {
            objectName: "updateButton"
            readonly property string us: parent.up.state ? parent.up.state : "idle"
            // a vouched-for update is pressed at the top of the page; here only the check and "Install anyway"
            visible: !((us === "available" || us === "updating") && !parent.up.unverified)
            text: us === "available" ? (parent.up.unverified ? qsTr("Install anyway") : qsTr("Update")) : qsTr("Check for updates")
            variant: us === "available" ? "primary" : "outline"; compact: true
            enabled: us !== "checking" && us !== "updating" && (root.st.state === "idle" || root.st.state === "installed")
            accessibleName: us === "available" ? qsTr("Install the new version of %1").arg(root.e.name) : qsTr("Check whether %1 has an update").arg(root.e.name)
            onClicked: us === "available" ? root.engine.updateContainerApp(root.appId) : root.engine.checkAppUpdate(root.appId)
        }
    }
}
