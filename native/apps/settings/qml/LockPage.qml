// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Settings 1.0
import Taos.Style 1.0

// Lock and screen: when the display turns off, when a password is needed, when the computer sleeps. The choices live in
// ~/.config/taos/power.json; the taos-power service re-reads it at once, and `taos-power set` changes the same file.
PageBase {
    id: page
    sectionId: "lock"
    readonly property var pw: Settings.power
    readonly property bool stackedPicker: contentWidth < 420
    readonly property int pickerWidth: stackedPicker ? Math.max(180, contentWidth - 32) : (contentWidth < 520 ? 170 : 220)
    readonly property var advancedRows: ["lock.keepOnMedia", "lock.dim"]
    property bool advancedOpen: advancedRows.indexOf(Settings.nav.setting) >= 0   // a deep link to an advanced row opens it
    readonly property bool showAdvanced: advancedOpen
    Component.onCompleted: { pw.refresh(); Settings.saver.refresh() }
    Connections {
        target: Settings.nav
        function onRevealRequested(id) { if (page.advancedRows.indexOf(id) >= 0) page.advancedOpen = true }
    }

    readonly property var offChoices: [
        { value: 1, text: qsTr("1 minute") }, { value: 2, text: qsTr("2 minutes") }, { value: 5, text: qsTr("5 minutes") },
        { value: 10, text: qsTr("10 minutes") }, { value: 15, text: qsTr("15 minutes") }, { value: 30, text: qsTr("30 minutes") },
        { value: 60, text: qsTr("1 hour") }, { value: 180, text: qsTr("3 hours") }, { value: 360, text: qsTr("6 hours") },
        { value: 0, text: qsTr("Never") }]
    readonly property var sleepChoices: [
        { value: 0, text: qsTr("Never") }, { value: 5, text: qsTr("5 minutes") }, { value: 10, text: qsTr("10 minutes") },
        { value: 15, text: qsTr("15 minutes") }, { value: 30, text: qsTr("30 minutes") }, { value: 60, text: qsTr("1 hour") },
        { value: 120, text: qsTr("2 hours") }]
    readonly property var passwordChoices: [
        { value: 0, text: qsTr("Immediately") }, { value: 1, text: qsTr("After 1 minute") }, { value: 5, text: qsTr("After 5 minutes") },
        { value: 15, text: qsTr("After 15 minutes") }, { value: 30, text: qsTr("After 30 minutes") }, { value: 60, text: qsTr("After 1 hour") },
        { value: -1, text: qsTr("Never") }]
    readonly property var saverChoices: [
        { value: 0, text: qsTr("Never") }, { value: 1, text: qsTr("1 minute") }, { value: 2, text: qsTr("2 minutes") },
        { value: 5, text: qsTr("5 minutes") }, { value: 10, text: qsTr("10 minutes") }, { value: 15, text: qsTr("15 minutes") },
        { value: 30, text: qsTr("30 minutes") }, { value: 60, text: qsTr("1 hour") }]

    Txt {
        width: parent.width
        visible: page.pw.errorText.length > 0
        text: page.pw.errorText
        color: TaosStyle.danger
        Accessible.role: Accessible.AlertMessage
    }
    Txt {
        width: parent.width
        visible: !page.pw.serviceRunning
        text: qsTr("The screen timer is not running right now. Your choices are saved and apply as soon as it starts.")
        color: TaosStyle.textSecondary
        font.pixelSize: TaosStyle.smallSize
    }
    Group {
        heading: qsTr("Screensaver")
        footnote: page.pw.saverNote
        SRow {
            settingId: "lock.saverStart"
            MinutesPicker {
                implicitWidth: page.pickerWidth
                label: qsTr("Start screensaver after")
                choices: page.saverChoices
                value: page.pw.saverStart
                onPicked: (v) => page.pw.set("saver_start", v)
            }
        }
    }
    // What the screensaver may show, per computer account, from the hub's own rows (SettingsContext::saver).
    Group {
        heading: qsTr("Screensaver, what it may show")
        Txt {
            width: parent.width
            visible: Settings.saver.phase === "empty"
            text: qsTr("Start the screensaver once, then choose here.")
            color: TaosStyle.textSecondary
            font.pixelSize: TaosStyle.smallSize
        }
        // More than one computer and this one cannot be found: the rows are listed with their names instead.
        Txt {
            width: parent.width
            visible: Settings.saver.phase === "ready" && Settings.saver.row.node_did === undefined && Settings.saver.rows.length > 0
            text: {
                const names = Settings.saver.rows.map((r) => r.computer).join(", ")
                return qsTr("This computer is not among them: %1.").arg(names)
            }
            color: TaosStyle.textSecondary
            font.pixelSize: TaosStyle.smallSize
        }
        Txt {
            width: parent.width
            visible: Settings.saver.phase === "error"
            text: Settings.saver.message
            color: TaosStyle.danger
            Accessible.role: Accessible.AlertMessage
        }
        SRow {
            settingId: "lock.saverAgents"
            visible: Settings.saver.row.node_did !== undefined
            unavailable: Settings.saver.busy
            Toggle {
                label: qsTr("Show my agents")
                checked: Settings.saver.row.shown === true
                onFlipped: (on) => { Settings.saver.set("shown", on); checked = Qt.binding(() => Settings.saver.row.shown === true) }
            }
        }
        SRow {
            settingId: "lock.saverLockedLevel"
            visible: Settings.saver.row.node_did !== undefined
            unavailable: Settings.saver.busy
            note: qsTr("Anybody in the room can read it.")
            Segmented {
                label: qsTr("While locked, show")
                options: [
                    { value: "all", label: qsTr("Everything") },
                    { value: "names", label: qsTr("Names and cards, no messages") },
                    { value: "none", label: qsTr("Nothing readable") }]
                current: Settings.saver.row.locked_level !== undefined ? Settings.saver.row.locked_level : "none"
                onPicked: (v) => Settings.saver.set("locked_level", v)
            }
        }
    }
    Group {
        heading: qsTr("Display")
        footnote: page.pw.displayNote
        SRow {
            settingId: "lock.displayOff"
            MinutesPicker {
                implicitWidth: page.pickerWidth
                label: qsTr("Turn display off after")
                choices: page.offChoices
                value: page.pw.displayOff
                onPicked: (v) => page.pw.set("display_off", v)
            }
        }
        SRow {
            settingId: "lock.oled"
            note: qsTr("On an OLED screen the clock, date, counts and ring are drawn only for a moment after movement; off, they are always drawn.")
            Toggle { label: qsTr("OLED screen"); checked: page.pw.oled; onFlipped: (on) => { page.pw.set("oled", on); checked = Qt.binding(() => page.pw.oled) } }
        }
    }
    Group {
        heading: qsTr("Lock")
        footnote: page.pw.lockNote
        SRow {
            settingId: "lock.requirePassword"
            MinutesPicker {
                implicitWidth: page.pickerWidth
                label: qsTr("Require password")
                choices: page.passwordChoices
                value: page.pw.requirePassword
                onPicked: (v) => page.pw.set("require_password", v)
            }
        }
        SRow {
            settingId: "lock.lockNow"
            Btn { text: qsTr("Lock now"); onClicked: page.pw.lockNow() }
        }
    }
    Group {
        heading: qsTr("Sleep")
        footnote: page.pw.hasBattery ? "" : qsTr("A desktop computer does not sleep unless you choose a time.")
        SRow {
            settingId: "lock.sleepBattery"
            visible: page.pw.hasBattery
            MinutesPicker {
                implicitWidth: page.pickerWidth
                label: qsTr("Sleep on battery after")
                choices: page.sleepChoices
                value: page.pw.sleepBattery
                onPicked: (v) => page.pw.set("sleep_battery", v)
            }
        }
        SRow {
            settingId: "lock.sleep"
            title: page.pw.hasBattery ? qsTr("Sleep on the power adapter after") : Settings.catalog.title("lock.sleep")
            MinutesPicker {
                implicitWidth: page.pickerWidth
                label: qsTr("Sleep the computer after")
                choices: page.sleepChoices
                value: page.pw.sleepAc
                onPicked: (v) => page.pw.set("sleep_ac", v)
            }
        }
    }
    Group {
        SRow {
            title: qsTr("Advanced")
            description: qsTr("Playing media and dimming.")
            Btn {
                text: page.showAdvanced ? qsTr("Hide") : qsTr("Show")
                Accessible.name: page.showAdvanced ? qsTr("Hide advanced settings") : qsTr("Show advanced settings")
                onClicked: page.advancedOpen = !page.showAdvanced
            }
        }
    }
    Group {
        visible: page.showAdvanced
        SRow {
            settingId: "lock.keepOnMedia"
            Toggle { label: qsTr("Keep display on while media plays"); checked: page.pw.keepOnMedia; onFlipped: (on) => { page.pw.set("keep_on_media", on); checked = Qt.binding(() => page.pw.keepOnMedia) } }
        }
        SRow {
            settingId: "lock.dim"
            note: qsTr("Dims the screen briefly before turning off, when supported by the display.")
            Toggle { label: qsTr("Dim before turning off"); checked: page.pw.dimBeforeOff; onFlipped: (on) => { page.pw.set("dim_before_off", on); checked = Qt.binding(() => page.pw.dimBeforeOff) } }
        }
    }
}
