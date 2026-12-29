// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// When a routine comes due: a choice in plain words, in this computer's time,
// or cron text typed exactly. `cron` is what will be sent (UTC).
ColumnLayout {
    id: root
    objectName: "schedulePicker"
    property var engine
    property string cron: ""
    property var choice: ({})
    readonly property var about: {
        if (cron === "" || !engine)
            return ({})
        engine.utcOffset // words follow the zone
        return engine.describe(cron)
    }
    readonly property bool custom: choice.every === "custom"
    spacing: Look.space3

    readonly property var kinds: [
        { id: "minutes", text: qsTr("Every few minutes") }, { id: "hour", text: qsTr("Every hour") },
        { id: "day", text: qsTr("Every day") }, { id: "weekdays", text: qsTr("Monday to Friday") },
        { id: "week", text: qsTr("Every week") }, { id: "month", text: qsTr("Every month") },
        { id: "custom", text: qsTr("Exact (cron)") }]
    readonly property var dayNames: [qsTr("Sunday"), qsTr("Monday"), qsTr("Tuesday"), qsTr("Wednesday"),
                                     qsTr("Thursday"), qsTr("Friday"), qsTr("Saturday")]
    readonly property bool timed: ["day", "weekdays", "week", "month"].indexOf(choice.every) >= 0

    function load(text) {
        const c = text === "" ? { every: "day", step: 15, hour: 9, minute: 0, weekday: 1, day: 1 } : engine.choiceOf(text)
        choice = c
        cron = text === "" ? engine.cronFor(c) : text
        time.text = two(c.hour) + ":" + two(c.minute)
        exact.text = cron
    }
    function two(n) { return (n < 10 ? "0" : "") + n }
    function set(key, value) {
        const c = Object.assign({}, choice)
        c[key] = value
        choice = c
        if (c.every !== "custom")
            cron = engine.cronFor(c)
        else
            exact.text = cron
    }
    function numbers(from, to, step) {
        const out = []
        for (let i = from; i <= to; i += step)
            out.push(i)
        return out
    }
    /// The list, with what is chosen now in it even when it is not a usual value.
    function including(list, value) {
        return value === undefined || list.indexOf(value) >= 0 ? list : [value].concat(list)
    }

    FormField {
        Layout.fillWidth: true
        label: qsTr("Repeats")
        TaosCombo {
            objectName: "every"
            Layout.fillWidth: true
            accessibleName: qsTr("Repeats")
            textRole: "text"
            valueRole: "id"
            model: root.kinds
            currentIndex: root.kinds.findIndex((k) => k.id === root.choice.every)
            onActivated: root.set("every", currentValue)
        }
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: Look.space3
        FormField {
            Layout.fillWidth: true
            visible: root.choice.every === "minutes"
            label: qsTr("Minutes apart")
            TaosCombo {
                objectName: "step"
                Layout.fillWidth: true
                accessibleName: qsTr("Minutes apart")
                model: root.including([5, 10, 15, 20, 30], root.choice.step)
                currentIndex: model.indexOf(root.choice.step)
                onActivated: (i) => root.set("step", model[i])
            }
        }
        FormField {
            Layout.fillWidth: true
            visible: root.choice.every === "hour"
            label: qsTr("Minutes past the hour")
            TaosCombo {
                objectName: "past"
                Layout.fillWidth: true
                accessibleName: qsTr("Minutes past the hour")
                model: root.including(root.numbers(0, 55, 5), root.choice.minute)
                currentIndex: model.indexOf(root.choice.minute)
                onActivated: (i) => root.set("minute", model[i])
            }
        }
        FormField {
            Layout.fillWidth: true
            visible: root.choice.every === "week"
            label: qsTr("Day")
            TaosCombo {
                objectName: "weekday"
                Layout.fillWidth: true
                accessibleName: qsTr("Day of the week")
                model: root.dayNames
                currentIndex: root.choice.weekday === undefined ? -1 : root.choice.weekday
                onActivated: (i) => root.set("weekday", i)
            }
        }
        FormField {
            Layout.fillWidth: true
            visible: root.choice.every === "month"
            label: qsTr("Day of the month")
            TaosCombo {
                objectName: "monthDay"
                Layout.fillWidth: true
                accessibleName: qsTr("Day of the month")
                model: root.numbers(1, 31, 1)
                currentIndex: root.choice.day === undefined ? -1 : root.choice.day - 1
                onActivated: (i) => root.set("day", i + 1)
            }
        }
        FormField {
            Layout.fillWidth: true
            visible: root.timed
            label: qsTr("Time")
            TaosField {
                id: time
                objectName: "time"
                Layout.fillWidth: true
                accessibleName: qsTr("Time, hours and minutes")
                placeholderText: "09:00"
                maximumLength: 5
                invalid: !/^([01]?\d|2[0-3]):[0-5]\d$/.test(text)
                onTextEdited: {
                    const m = /^([01]?\d|2[0-3]):([0-5]\d)$/.exec(text)
                    if (!m) {
                        root.cron = ""
                        return
                    }
                    const c = Object.assign({}, root.choice, { hour: Number(m[1]), minute: Number(m[2]) })
                    root.choice = c
                    root.cron = root.engine.cronFor(c)
                }
            }
        }
    }
    FormField {
        Layout.fillWidth: true
        visible: root.custom
        label: qsTr("Cron, in UTC")
        help: qsTr("Minute, hour, day, month, weekday")
        TaosField {
            id: exact
            objectName: "exact"
            Layout.fillWidth: true
            accessibleName: qsTr("Cron expression, in UTC")
            placeholderText: "0 9 * * 1-5"
            font.family: Look.monoFamily
            onTextEdited: root.cron = text
        }
    }
    TaosText {
        objectName: "schedulePreview"
        Layout.fillWidth: true
        text: root.cron === ""
              ? (root.choice.every === "month" && !time.invalid
                 ? qsTr("This time falls in another month on the controller. Pick a later or earlier hour.")
                 : qsTr("Write the time as 09:00."))
              : root.about.ok !== true ? (root.about.problem || "")
              : qsTr("%1. Next: %2.").arg(root.about.words).arg(root.about.next)
                + (root.custom || root.engine.utcOffset === 0 ? "" : " " + qsTr("Stored as %1 (UTC); it shifts when your clocks change.").arg(root.cron))
        wrapMode: Text.Wrap
        font.pixelSize: Look.small
        color: root.about.ok === true ? Look.textSecondary : Look.danger
        Accessible.ignored: false
        Accessible.role: Accessible.StaticText
        Accessible.name: text
    }
}
