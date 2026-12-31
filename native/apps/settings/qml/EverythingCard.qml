// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos 1.0
import Taos.Apps 1.0
import Taos.Settings 1.0

// Every machine of the controller in one card: what an update would do, and while it runs, how far each one is. Only an
// administrator gets the buttons; a controller that knows no such update shows no card.
SettingGroup {
    id: card
    property bool shown: true       // the page can be seen
    property bool signedIn: Taos.session.state === Session.SignedIn
    property var admin: signedIn && Taos.session.user ? Taos.session.user.is_admin : undefined   // undefined: not known yet
    readonly property var plan: Settings.updatePlan
    readonly property bool may: admin === true
    readonly property string said: visible ? plan.title : ""
    readonly property bool asks: plan.confirmOld

    objectName: "everythingCard"
    visible: signedIn && plan.known && plan.phase !== "unavailable"
    heading: qsTr("Update for all machines")
    onSaidChanged: if (said !== "") Settings.announce(card, said)
    onAsksChanged: if (asks) question.open(); else question.close()

    Binding { target: card.plan; property: "active"; value: card.shown && card.signedIn }
    StableModel { id: machines; source: card.plan.rows }   // the focus stays on a button while the list is read again

    SettingRow {
        title: card.plan.title
        note: card.plan.hint
        control: RowLayout {
            visible: card.may
            spacing: 8
            PillButton {
                objectName: "planCheck"
                visible: !card.plan.going
                big: true
                text: card.plan.checking ? qsTr("Checking...") : qsTr("Check now")
                enabled: !card.plan.busy && !card.plan.checking
                onClicked: card.plan.check()
            }
            PillButton {
                objectName: "planStart"
                visible: card.plan.anyNeeded && card.plan.previewError === ""
                big: true
                variant: "primary"
                text: qsTr("Update everything")
                enabled: !card.plan.busy
                onClicked: card.plan.askStart()
            }
            PillButton {
                objectName: "planStop"
                visible: card.plan.going
                big: true
                text: card.plan.paused ? qsTr("Stop here") : card.plan.stopping ? qsTr("Stops after this one") : qsTr("Stop after this one")
                enabled: !card.plan.busy && (card.plan.paused || !card.plan.stopping)
                onClicked: card.plan.stop()
            }
        }
    }
    Item {
        visible: card.plan.going && !card.plan.paused
        width: parent.width
        height: 18
        Accessible.role: Accessible.ProgressBar
        Accessible.name: qsTr("Update progress")
        Accessible.description: qsTr("%1 percent").arg(Math.round(card.plan.progress * 100))
        Rectangle {
            id: track
            anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: 18; rightMargin: 18 }
            height: 5
            radius: 2.5
            color: Look.control
            Rectangle {
                height: parent.height
                radius: parent.radius
                color: Look.accent
                width: parent.width * card.plan.progress
                Behavior on width { NumberAnimation { duration: Look.base } }
            }
        }
    }
    SettingRow {
        visible: card.plan.phase === "restarting"
        glyph: "refresh"
        title: qsTr("The controller is restarting. This goes on by itself.")
    }
    SettingRow {
        visible: card.plan.phase === "lost"
        glyph: "alert"
        title: qsTr("The controller has not come back yet.")
        control: PillButton { big: true; text: qsTr("Try again"); enabled: !card.plan.checking; onClicked: card.plan.check() }
    }
    SettingRow {
        objectName: "planError"
        visible: note !== ""
        glyph: "alert"
        glyphColor: Look.warning
        title: qsTr("That did not work")
        note: card.plan.error
        Accessible.role: Accessible.AlertMessage
    }
    SettingRow {
        visible: note !== ""
        glyph: "alert"
        glyphColor: Look.warning
        title: qsTr("The controller could not look for a new version")
        note: card.plan.previewError
    }
    SettingRow {
        objectName: "planMembers"
        visible: card.admin === false && card.plan.anyNeeded && card.plan.previewError === ""
        glyph: "lock"
        title: qsTr("Only an administrator can start this.")
    }

    Repeater {
        model: machines.value
        delegate: Column {
            id: machine
            required property var modelData
            width: parent ? parent.width : 0
            SettingRow {
                divider: true
                glyph: machine.modelData.glyph
                title: machine.modelData.name
                note: machine.modelData.note
                Accessible.description: machine.modelData.word !== "" ? machine.modelData.word + ". " + note : note
                control: RowLayout {
                    visible: machine.modelData.word !== ""
                    spacing: 6
                    Glyph { visible: name !== ""; name: machine.modelData.wordGlyph; size: 15; color: word.color }
                    TaosText {
                        id: word
                        text: machine.modelData.word
                        color: machine.modelData.tone !== "" ? Look.tone(machine.modelData.tone) : Look.textSecondary
                        font.pixelSize: Look.line
                        font.weight: Font.DemiBold
                    }
                }
            }
            Flow {
                visible: machine.modelData.canRetry && card.may
                x: 52   // under the words of the row
                width: parent.width - x - 18
                height: visible ? implicitHeight + 14 : 0
                spacing: 8
                PillButton {
                    objectName: "retry-" + machine.modelData.device
                    big: true
                    variant: "primary"
                    text: qsTr("Try again")
                    accessibleName: qsTr("Try again: %1").arg(machine.modelData.name)
                    enabled: !card.plan.busy
                    onClicked: card.plan.retry(machine.modelData.device)
                }
                PillButton {
                    objectName: "leave-" + machine.modelData.device
                    visible: machine.modelData.canLeaveOut
                    big: true
                    text: qsTr("Leave it out")
                    accessibleName: qsTr("Leave it out: %1").arg(machine.modelData.name)
                    enabled: !card.plan.busy
                    onClicked: card.plan.leaveOut(machine.modelData.device)
                }
            }
        }
    }

    ConfirmSheet {
        id: question
        title: qsTr("Update workers on an older version?")
        detail: card.plan.oldMessage !== "" ? card.plan.oldMessage
                : qsTr("While this update runs, workers that still have the earlier version cannot work. Start it only if that is all right.")
        confirmText: qsTr("Update everything")
        onAccepted: card.plan.confirmStart()
        onRejected: card.plan.cancelStart()
    }
}
