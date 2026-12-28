// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// The question before an install: Docker, a licence, or a container app's group. Nothing is sent until it is answered.
Rectangle {
    id: root
    property var engine
    property var e: ({})
    property var st: ({})
    property string appId: ""
    visible: root.st.state === "consent"
    objectName: "consentCard"
    Layout.fillWidth: true
    implicitHeight: consentCol.implicitHeight + 28
    radius: Look.radiusControl
    color: Look.tint(Look.warning, 0.10)
    border.width: 1; border.color: Look.tint(Look.warning, 0.32)
    ColumnLayout {
        id: consentCol
        anchors { fill: parent; margins: 14 }
        spacing: 10
        Accessible.role: Accessible.Dialog
        Accessible.name: root.st.consent === "containerapp" || root.st.consent === "desktopplugin" ? qsTr("Install %1").arg(root.e.name ? root.e.name : "")
                         : root.st.consent === "license" ? qsTr("Licence to accept") : qsTr("Docker is needed")
        TaosText {
            text: root.st.consent === "containerapp" || root.st.consent === "desktopplugin" ? qsTr("Install %1").arg(root.e.name ? root.e.name : "")
                  : root.st.consent === "license" ? qsTr("Licence to accept") : qsTr("Needs Docker")
            font.weight: Font.DemiBold
            Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text
        }
        TaosText { Layout.fillWidth: true; wrapMode: Text.Wrap; text: root.st.consentText ? root.st.consentText : ""; font.pixelSize: Look.small }
        // container apps: which group, and the licence when the publisher requires it
        GroupPicker {
            visible: root.st.consent === "containerapp"
            Layout.fillWidth: true
            engine: root.engine
            suggested: root.e.defaultGroup ? root.e.defaultGroup : ({})
            // chosen afresh each time the card is shown, so the row that looks selected is the group used
            onVisibleChanged: if (visible) Qt.callLater(reset)   // not inside the state change that showed the card
            onPicked: (g) => root.engine.chooseGroup(root.appId, g)
        }
        ColumnLayout {
            visible: root.st.consent === "containerapp" && root.e.licenceRequired === true
            objectName: "licenceBlock"
            Layout.fillWidth: true
            spacing: 4
            TaosText { text: qsTr("Licence"); font.pixelSize: Look.small; color: Look.textSecondary }
            TaosText { Layout.fillWidth: true; wrapMode: Text.Wrap; font.weight: Font.DemiBold; text: root.e.license ? root.e.license : "" }
            TaosText { Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: Look.small; color: Look.textSecondary
                       visible: !!root.e.termsNote; text: root.e.termsNote ? root.e.termsNote : "" }
            TaosButton {
                text: qsTr("Read the licence"); glyph: "external"; variant: "ghost"; compact: true
                objectName: "readLicence"
                Layout.bottomMargin: Look.phoneRoom(Window.width) ? 10 : 0
                accessibleName: qsTr("Read the licence of %1 in your browser").arg(root.e.name ? root.e.name : "")
                onClicked: Qt.openUrlExternally(root.e.licenceUrl)
            }
        }
        RowLayout {
            spacing: 8
            TaosButton {
                objectName: "consentAccept"
                // not while a group is still being made: the install would go to the wrong place
                enabled: root.st.consent !== "containerapp" || root.engine.groupWork.state !== "creating"
                text: root.st.consent === "desktopplugin" ? qsTr("Install for me")
                      : root.st.consent === "containerapp" ? (root.e.licenceRequired === true ? qsTr("I agree and install") : qsTr("Install"))
                      : root.st.consent === "license" ? qsTr("I agree and install") : qsTr("Install with Docker")
                variant: "primary"
                onClicked: root.engine.acceptConsent(root.appId)
            }
            TaosButton { objectName: "consentCancel"; text: qsTr("Cancel"); variant: "ghost"; onClicked: root.engine.cancelConsent(root.appId) }
        }
    }
}
