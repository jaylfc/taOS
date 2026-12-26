// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

C.Popup {
    id: root
    objectName: "confirmSheet"
    modal: true
    focus: true
    padding: 0

    property string title: ""
    property string detail: ""
    property string confirmText: qsTr("OK")
    property bool destructive: false
    property bool busy: false
    property string errorText: ""

    signal accepted()
    signal rejected()

    // Compact width threshold: use Look.isCompact
    readonly property bool isCompact: Look.isCompact(root.width)

    // Width: centred dialog up to 420px, or full width when compact
    property real width: isCompact ? parent.width : Math.min(420, parent ? parent.width - 48 : 420)
    property real height: isCompact ? parent.height * 0.94 : Math.max(280, contentItem ? contentItem.implicitHeight + 48 : 200)

    // Position
    x: isCompact ? 0 : (parent ? (parent.width - width) / 2 : 0)
    y: isCompact ? parent.height - height : (parent ? Math.max(24, Math.round(parent.height * 0.08)) : 0)

    closePolicy: C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutside

    C.Overlay.modal: Rectangle { color: Look.scrim }

    background: Rectangle {
        radius: isCompact ? Look.radiusControl : Look.radiusCard
        color: Look.ground
        border.width: 1
        border.color: Look.hairline
        anchors.centerIn: parent
        width: root.width
        height: root.height
    }

    // Header row when not compact (dialog mode)
    RowLayout {
        visible: !root.isCompact
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        Layout.fillWidth: true
        spacing: Look.space2

        TaosButton {
            id: cancelButton
            objectName: "cancelButton"
            visible: true
            glyph: "x"
            variant: "ghost"
            compact: true
            accessibleName: qsTr("Close")
            onClicked: root.reject()
            Layout.alignment: Qt.AlignStart
        }

        TaosButton {
            id: confirmButton
            objectName: "confirmButton"
            visible: true
            text: root.confirmText
            variant: root.destructive ? "destructive" : "primary"
            compact: true
            enabled: !root.busy
            Accessible.role: Accessible.Button
            Accessible.name: root.confirmText
            onClicked: root.accepted()
            Layout.alignment: Qt.AlignEnd
        }
    }

    // Compact sheet header bar
    RowLayout {
        visible: root.isCompact
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        Layout.fillWidth: true
        spacing: Look.space2

        TaosButton {
            id: compactCancelButton
            objectName: "compactCancelButton"
            visible: true
            glyph: "x"
            variant: "ghost"
            compact: true
            accessibleName: qsTr("Close")
            onClicked: root.reject()
            Layout.alignment: Qt.AlignStart
        }

        TaosText {
            visible: true
            text: root.title
            font.pixelSize: Look.title
            font.weight: Font.DemiBold
            Layout.fillWidth: true
            textFormat: Text.PlainText
            elide: Text.ElideRight
            color: Look.text
            Accessible.ignored: false
            Accessible.role: Accessible.StaticText
            Accessible.name: root.title
        }

        TaosButton {
            id: compactConfirmButton
            objectName: "compactConfirmButton"
            visible: true
            text: root.confirmText
            variant: root.destructive ? "destructive" : "primary"
            compact: true
            enabled: !root.busy
            Accessible.role: Accessible.Button
            Accessible.name: root.confirmText
            onClicked: root.accept()
            Layout.alignment: Qt.AlignEnd
        }
    }

    // Detail text
    TaosText {
        id: detailText
        objectName: "detailText"
        visible: !root.isCompact && root.detail !== ""
        anchors.top: !root.isCompact ? (root.cancelButton ? root.cancelButton.parent : root.confirmButton.parent) : root.background
        anchors.topMargin: Look.space3
        anchors.left: parent.left
        anchors.right: parent.right
        text: root.detail
        font.pixelSize: Look.body
        textFormat: Text.PlainText
        color: Look.text
        Accessible.ignored: false
        Accessible.role: Accessible.StaticText
        Accessible.name: root.detail
    }

    // Error text shown inside the sheet
    TaosText {
        id: errorTextItem
        objectName: "errorTextItem"
        visible: !root.isCompact && root.errorText !== ""
        anchors.top: detailText ? detailText.bottom : root.background.top
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.topMargin: Look.space1
        text: root.errorText
        font.pixelSize: Look.body
        textFormat: Text.PlainText
        color: Look.danger
        Accessible.ignored: false
        Accessible.role: Accessible.StaticText
        Accessible.name: root.errorText
    }

    // Busy indicator shown when busy
    Item {
        visible: root.isCompact ? root.busy : false
        anchors.centerIn: parent
        TaosCheck {
            checked: root.busy
            enabled: false
        }
    }

    // Busy overlay for non-compact (dialog mode)
    Item {
        visible: !root.isCompact && root.busy
        anchors.fill: parent
        ColorOverlay {
            anchors.fill: parent
            color: Look.scrim
        }
        Loader {
            anchors:centerIn: parent
            sourceComponent: busyIndicatorComponent
        }
    }

    Component {
        id: busyIndicatorComponent
        RowLayout {
            spacing: Look.space2
            TaosText {
                text: qsTr("Working...")
                font.pixelSize: Look.body
                textFormat: Text.PlainText
                color: Look.text
            }
            C.ProgressBar {
                implicitWidth: 20
                implicitHeight: 20
            }
        }
    }

    Keys.onPressed: (event) => {
        if (event.key === Qt.Key_Escape) {
            event.accepted = true
            root.reject()
            return
        }
        if (event.key === Qt.Key_Tab) {
            event.accepted = true
            // Cycle focus: cancel -> confirm (or detail -> error -> cancel)
            if (root.destructive) {
                // When destructive, focus starts on Cancel
                // Tab moves from Cancel to Confirm, and from Confirm back to Cancel
                if (cancelButton.hasActiveFocus) {
                    confirmButton.forceActiveFocus()
                } else if (confirmButton.hasActiveFocus) {
                    cancelButton.forceActiveFocus()
                }
            }
            return
        }
    }

    // Focus handling: when opened, focus starts on Cancel if destructive, otherwise on Confirm
    onVisibleChanged: {
        if (visible) {
            if (root.destructive) {
                // Focus starts on Cancel when destructive
                cancelButton.forceActiveFocus()
            } else {
                confirmButton.forceActiveFocus()
            }
        }
    }
}