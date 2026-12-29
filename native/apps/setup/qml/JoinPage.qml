// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos 1.0
import Taos.Style 1.0

// Page 2: connect to an existing controller. Shows controllers found on the LAN
// through mDNS (the design's step 2b, #4567), plus the advanced address field.
// Join pairing (item 4, lead msg 10077, manual PIN): this machine generates the
// pairing code and SHOWS it (design step 2b: "this machine shows a PIN, and the
// controller asks its owner to approve"); the controller owner types the code
// and this machine's address into taOS > Cluster > Add worker. While the owner
// decides, the window polls /api/setup/first-run/join/status (Main.qml); this
// page renders the pairing state the poll produces.
//
// Polish pass (msg 10125 item 4): once the owner approved, the instructions are
// hidden and a clear success state with a primary Continue replaces them. The
// Continue is the wizard's job to honour (it moves to done); this page only
// emits the signal.
Item {
    id: page
    signal back()
    signal join()
    signal pickController(string url)
    signal peerUrlEdited(string value)
    signal pairingContinue()
    property string peerUrl
    property bool busy
    property string errorText
    property var controllers: []
    property bool discovering: false
    // Pairing state (item 4), bound from the wizard root (Main.qml): empty
    // pairingCode = the form; a code = the owner is deciding; status "paired"
    // = approved, show the success state.
    property string pairingCode
    property string pairingStatus
    property string workerName
    property string workerUrl

    // Phone width: compact margins so everything stays above the fold.
    readonly property bool narrowMode: parent ? parent.width < 640 : false

    // Browse the LAN for taOS controllers (bounded; empty list = fall back to the field).
    function discover() {
        page.discovering = true
        Taos.http("GET", "/api/setup/first-run/discover", {}, {}, function (ok, value, error) {
            page.discovering = false
            if (!ok) { page.controllers = []; return }
            page.controllers = value.controllers || []
        })
    }

    Component.onCompleted: page.discover()

    // ---- the pairing panel: shown once this machine has a pairing code -------
    ColumnLayout {
        id: pairingPanel
        anchors { fill: parent; margins: page.narrowMode ? 20 : 28 }
        spacing: 16
        visible: page.pairingCode.length > 0

        // The success mark replaces the title once approved (msg 10125 item 4).
        Rectangle {
            width: 56; height: 56; radius: 28
            visible: page.pairingStatus === "paired"
            color: TaosStyle.ok
            Txt {
                anchors.centerIn: parent
                text: "\u2713"
                color: TaosStyle.ground
                font.pixelSize: 28
                font.weight: Font.Bold
            }
        }
        Txt {
            text: page.pairingStatus === "paired"
                    ? qsTr("Approved")
                    : qsTr("Waiting for approval")
            font.pixelSize: TaosStyle.titleSize
            font.weight: Font.DemiBold
        }
        // The instructions: shown only while the owner is deciding (item 4).
        Txt {
            id: pairingInstructions
            objectName: "pairingInstructions"
            Layout.fillWidth: true
            visible: page.pairingStatus !== "paired"
            text: qsTr("On the controller you are joining, open taOS > Cluster > Add worker and enter this code and address. This machine joins automatically once the owner approves.")
            color: TaosStyle.textSecondary
            font.pixelSize: TaosStyle.smallSize
            wrapMode: Text.Wrap
        }
        Txt {
            Layout.fillWidth: true
            visible: page.pairingStatus === "paired"
            text: qsTr("This machine is joined and registered. You can continue to finish setup.")
            color: TaosStyle.textSecondary
            font.pixelSize: TaosStyle.smallSize
            wrapMode: Text.Wrap
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 6
            visible: page.pairingStatus !== "paired"
            Txt { text: qsTr("Pairing code"); font.pixelSize: TaosStyle.smallSize; color: TaosStyle.textSecondary }
            Txt {
                text: page.pairingCode
                font.pixelSize: 34
                font.weight: Font.Bold
                font.letterSpacing: 4
                color: TaosStyle.text
                Accessible.name: qsTr("Pairing code %1").arg(page.pairingCode)
            }
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 6
            visible: page.workerUrl.length > 0
            Txt { text: qsTr("This machine's address"); font.pixelSize: TaosStyle.smallSize; color: TaosStyle.textSecondary }
            Txt {
                text: page.workerUrl
                color: TaosStyle.text
                wrapMode: Text.Wrap
                Accessible.name: qsTr("This machine's address %1").arg(page.workerUrl)
            }
        }
        RowLayout {
            spacing: 10
            visible: page.pairingStatus !== "paired"
            Txt {
                text: qsTr("Waiting for the owner to approve...")
                color: TaosStyle.textSecondary
                font.pixelSize: TaosStyle.smallSize
            }
        }
        Txt {
            Layout.fillWidth: true
            visible: page.errorText.length > 0
            text: page.errorText
            color: TaosStyle.danger
            font.pixelSize: TaosStyle.smallSize
            wrapMode: Text.Wrap
        }
        Item { Layout.fillHeight: true }
        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            Btn {
                kind: "secondary"
                text: qsTr("Back")
                enabled: !page.busy
                onClicked: page.back()
                Accessible.name: qsTr("Back")
            }
            Item { Layout.fillWidth: true }
            // The primary Continue, shown once the owner approved (item 4).
            Btn {
                id: pairingContinue
                objectName: "pairingContinue"
                visible: page.pairingStatus === "paired"
                text: qsTr("Continue")
                onClicked: page.pairingContinue()
                Accessible.name: qsTr("Continue")
            }
        }
    }

    // ---- the join form: shown while there is no pairing code -----------------
    ColumnLayout {
        id: joinForm
        anchors { fill: parent; margins: page.narrowMode ? 20 : 28 }
        spacing: 16
        visible: page.pairingCode.length === 0

        Txt {
            text: qsTr("Connect to a controller")
            font.pixelSize: TaosStyle.titleSize
            font.weight: Font.DemiBold
        }
        Txt {
            Layout.fillWidth: true
            text: qsTr("Pick a controller found on this network, or enter its address. This machine then shows a pairing code; the controller's owner approves it in taOS > Cluster > Add worker.")
            color: TaosStyle.textSecondary
            font.pixelSize: TaosStyle.smallSize
            wrapMode: Text.Wrap
        }

        // ---- found on this network ---------------------------------------------------
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 6
            RowLayout {
                spacing: 8
                Txt { text: qsTr("Found on this network"); font.pixelSize: TaosStyle.smallSize; color: TaosStyle.textSecondary }
                Btn {
                    kind: "secondary"
                    text: page.discovering ? qsTr("Looking...") : qsTr("Refresh")
                    enabled: !page.discovering && !page.busy
                    onClicked: page.discover()
                    Accessible.name: qsTr("Refresh controller list")
                }
            }
            Txt {
                Layout.fillWidth: true
                visible: page.controllers.length === 0 && !page.discovering
                text: qsTr("No controllers found. Use the address field below.")
                color: TaosStyle.textTertiary
                font.pixelSize: TaosStyle.smallSize
                wrapMode: Text.Wrap
            }
            Repeater {
                model: page.controllers
                delegate: Item {
                    required property var modelData
                    Layout.fillWidth: true
                    height: 44
                    Rectangle {
                        anchors.fill: parent
                        radius: 8
                        color: area.pressed ? TaosStyle.raised : TaosStyle.surface
                        border.width: 1
                        border.color: TaosStyle.hairline
                    }
                    RowLayout {
                        anchors { fill: parent; leftMargin: 12; rightMargin: 12 }
                        spacing: 10
                        Txt { text: modelData.name; font.weight: Font.DemiBold; Layout.fillWidth: true; elide: Text.ElideRight }
                        Txt { text: modelData.host + ":" + modelData.port; color: TaosStyle.textSecondary; font.pixelSize: TaosStyle.smallSize }
                    }
                    MouseArea {
                        id: area
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: page.pickController("http://" + modelData.host + ":" + modelData.port)
                    }
                    Accessible.role: Accessible.Button
                    Accessible.name: qsTr("Join %1 at %2").arg(modelData.name).arg(modelData.host)
                }
            }
        }

        // ---- advanced: address by hand ---------------------------------------------
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 6
            Txt { text: qsTr("Controller address"); font.pixelSize: TaosStyle.smallSize; color: TaosStyle.textSecondary }
            C.TextField {
                id: urlField
                TouchTarget {}
                Layout.fillWidth: true
                Layout.preferredHeight: 40
                placeholderText: qsTr("http://192.168.1.10:30000")
                text: page.peerUrl
                onTextChanged: page.peerUrlEdited(text)
                color: TaosStyle.text
                placeholderTextColor: TaosStyle.textTertiary
                selectionColor: TaosStyle.selection
                selectedTextColor: TaosStyle.text
                font.family: "Inter"
                font.pixelSize: TaosStyle.bodySize
                background: Rectangle {
                    radius: 8
                    color: TaosStyle.track
                    border.width: urlField.activeFocus ? 2 : 1
                    border.color: urlField.activeFocus ? TaosStyle.focusRing : TaosStyle.hairline
                }
                Accessible.name: qsTr("Controller address")
                Accessible.role: Accessible.EditableText
            }
        }

        Txt {
            Layout.fillWidth: true
            visible: page.errorText.length > 0
            text: page.errorText
            color: TaosStyle.danger
            font.pixelSize: TaosStyle.smallSize
            wrapMode: Text.Wrap
        }

        Item { Layout.fillHeight: true }

        RowLayout {
            Layout.fillWidth: true
            spacing: 12
            Btn {
                kind: "secondary"
                text: qsTr("Back")
                enabled: !page.busy
                onClicked: page.back()
                Accessible.name: qsTr("Back")
            }
            Item { Layout.fillWidth: true }
            Btn {
                text: qsTr("Join")
                enabled: !page.busy && page.peerUrl.length > 0
                onClicked: page.join()
                Accessible.name: qsTr("Join")
            }
        }
    }
}