// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// Asks what to do with unsaved text before it is left behind: a dialog in the middle of a wide window, a sheet from the
// bottom of a narrow one. The engine asks (`engine.asking`) and gets the answer; nothing is decided here.
C.Popup {
    id: root
    required property var engine
    readonly property string asking: engine.asking
    readonly property bool saving: engine.askSaving
    readonly property string errorText: engine.askError
    readonly property bool compactLayout: parent ? Look.isCompact(parent.width) : false
    readonly property string noteName: engine.askTitle.trim() !== "" ? engine.askTitle.trim() : qsTr("Untitled note")
    readonly property string heading: qsTr("Save \"%1\"?").arg(noteName)
    readonly property string detail: asking === "project" ? qsTr("This note was not saved before you changed project. Keep it for later and it waits in its project for as long as Projects is open.")
                                   : !engine.askCanSave ? qsTr("It was also changed somewhere else. Stay to compare both and choose, or discard what you wrote.")
                                   : asking === "close" ? qsTr("You are closing Projects. What you wrote is lost if you do not save it.")
                                   : qsTr("What you wrote is lost if you do not save it.")
    property Item opener: null      // what had the focus before; it gets it back

    function focusStart() {
        if (opened && !saving)
            (engine.askCanSave ? save : stay).forceActiveFocus(Qt.TabFocusReason)
    }
    onAskingChanged: if (asking !== "") open(); else close()
    onAboutToShow: opener = parent && parent.Window.window ? parent.Window.window.activeFocusItem : null
    onOpened: focusStart()
    onClosed: {
        if (opener && opener.visible && opener.enabled)
            opener.forceActiveFocus(Qt.PopupFocusReason)
        opener = null
    }
    onSavingChanged: if (!saving) Qt.callLater(focusStart)  // the buttons lost the focus while they were off
    onErrorTextChanged: if (asking !== "" && errorText !== "") contentItem.Accessible.announce(errorText, Accessible.Assertive)

    parent: C.Overlay.overlay
    modal: true
    dim: true
    focus: true
    padding: 0
    closePolicy: C.Popup.NoAutoClose   // Escape is an answer the engine has to hear
    width: parent ? parent.width : 0
    height: parent ? parent.height : 0
    C.Overlay.modal: Rectangle { color: Look.scrim }
    background: null
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Look.base; easing.type: Look.ease } }

    component Answer: TaosButton {
        enabled: !root.saving
        Layout.fillWidth: root.compactLayout
        Layout.preferredHeight: root.compactLayout ? 48 : implicitHeight
        Keys.onReturnPressed: (event) => { if (!event.isAutoRepeat) clicked() }
        Keys.onEnterPressed: (event) => { if (!event.isAutoRepeat) clicked() }
    }

    contentItem: FocusScope {
        Accessible.role: Accessible.Dialog
        Accessible.name: root.heading
        Accessible.description: root.detail
        Keys.onEscapePressed: root.engine.answerStay()

        Rectangle {
            objectName: "noteLeaveBox"
            width: root.compactLayout ? parent.width : Math.min(440, parent.width - 2 * Look.space5)
            height: column.implicitHeight + 2 * Look.space5
            x: Math.round((parent.width - width) / 2)
            y: root.compactLayout ? parent.height - height : Math.round((parent.height - height) / 2)
            topLeftRadius: Look.radiusCard
            topRightRadius: Look.radiusCard
            bottomLeftRadius: root.compactLayout ? 0 : Look.radiusCard
            bottomRightRadius: bottomLeftRadius
            color: Look.surface
            border.width: 1
            border.color: Look.hairline

            ColumnLayout {
                id: column
                anchors.fill: parent
                anchors.margins: Look.space5
                spacing: Look.space4
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: Look.space2
                    TaosText {
                        objectName: "noteLeaveTitle"
                        Layout.fillWidth: true
                        text: root.heading
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        maximumLineCount: 3
                        elide: Text.ElideRight
                        font.pixelSize: Look.heading
                        font.weight: Font.DemiBold
                        Accessible.ignored: false    // TaosText leaves itself out unless told
                        Accessible.role: Accessible.Heading
                        Accessible.name: text
                    }
                    TaosText {
                        Layout.fillWidth: true
                        text: root.detail
                        wrapMode: Text.Wrap
                        color: Look.textSecondary
                    }
                }
                TaosText {
                    objectName: "noteLeaveError"
                    Layout.fillWidth: true
                    visible: root.errorText !== "" && !root.saving
                    text: root.errorText
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    color: Look.danger
                    Accessible.ignored: false
                    Accessible.role: Accessible.AlertMessage
                    Accessible.name: text
                }
                GridLayout {    // a row on a wide window, one under the other on a phone with Save on top
                    Layout.fillWidth: true
                    columnSpacing: Look.space2
                    rowSpacing: Look.space2
                    Answer {
                        id: save
                        visible: root.engine.askCanSave
                        objectName: "noteLeaveSave"
                        Layout.row: 0
                        Layout.column: root.compactLayout ? 0 : 3
                        variant: "primary"
                        text: root.saving ? qsTr("Saving...") : root.errorText !== "" ? qsTr("Try again") : qsTr("Save")
                        onClicked: root.engine.answerSave()
                    }
                    Answer {
                        id: stay
                        objectName: "noteLeaveStay"
                        variant: root.engine.askCanSave ? "default" : "primary"
                        Layout.row: root.compactLayout ? 1 : 0
                        Layout.column: root.compactLayout ? 0 : 2
                        text: root.asking === "project" ? qsTr("Keep for later") : qsTr("Stay")
                        onClicked: root.engine.answerStay()
                    }
                    Answer {
                        objectName: "noteLeaveDiscard"
                        Layout.row: root.compactLayout ? 2 : 0
                        Layout.column: 0
                        variant: "danger"
                        text: qsTr("Discard")
                        onClicked: root.engine.answerDiscard()
                    }
                    Item { visible: !root.compactLayout; Layout.row: 0; Layout.column: 1; Layout.fillWidth: true }
                }
            }
        }
    }
}
