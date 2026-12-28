// SPDX-License-Identifier: AGPL-3.0-or-later
// The live state, the three filters, refresh and the event list.
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Activity 1.0

ColumnLayout {
    id: p
    property var feed
    property var eng
    function place(w) { return eng ? eng.place(w) : w }
    property double nowSec: 0
    property bool compact: false
    property int listHeight: 340
    spacing: Look.space3

    function entries(first, values, labelFn) {
        var out = [{ text: first, value: "" }]
        for (var i = 0; i < values.length; ++i)
            out.push({ text: labelFn ? labelFn(values[i]) : values[i], value: values[i] })
        return out
    }
    component Filter: TaosCombo {
        property string current: ""
        signal picked(string value)
        textRole: "text"
        valueRole: "value"
        implicitWidth: 150
        currentIndex: {
            for (var i = 0; i < model.length; ++i) if (model[i].value === current) return i
            return 0
        }
        onActivated: (i) => picked(model[i].value)
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: Look.space2
        TaosText {
            Layout.fillWidth: true
            text: qsTr("Model activity")
            font.pixelSize: Look.title; font.weight: Font.DemiBold
            Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text
        }
        Rectangle { width: Look.space2; height: Look.space2; radius: width / 2; color: p.feed.live ? Look.live : Look.textTertiary }
        TaosText {
            text: p.feed.live ? qsTr("live") : qsTr("offline")
            font.pixelSize: Look.small; color: Look.textTertiary
            Accessible.ignored: false
            Accessible.role: Accessible.StaticText
            Accessible.name: qsTr("Model activity is %1").arg(text)
        }
        RoundButton { glyph: "refresh"; accessibleName: qsTr("Refresh model activity"); onClicked: p.feed.reload() }
    }
    Flow {
        Layout.fillWidth: true
        spacing: Look.phoneRoom(Window.width) ? Look.space4 : Look.space2
        Filter {
            accessibleName: qsTr("Filter by worker")
            model: p.entries(qsTr("All workers"), p.feed.workerOptions, p.place)
            current: p.feed.worker
            onPicked: (v) => p.feed.worker = v
        }
        Filter {
            accessibleName: qsTr("Filter by model")
            model: p.entries(qsTr("All models"), p.feed.modelOptions)
            current: p.feed.modelFilter
            onPicked: (v) => p.feed.modelFilter = v
        }
        Filter {
            accessibleName: qsTr("Filter by event type")
            model: p.entries(qsTr("All events"), p.feed.eventTypes, Fmt.eventLabel)
            current: p.feed.eventType
            onPicked: (v) => p.feed.eventType = v
        }
    }
    TaosText {
        visible: p.feed.errorText.length > 0
        text: p.feed.errorText
        color: p.feed.signInNeeded ? Look.textSecondary : Look.danger
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        Accessible.ignored: false; Accessible.role: Accessible.AlertMessage; Accessible.name: text
    }
    TaosText {
        visible: p.feed.count === 0 && !p.feed.signInNeeded
        text: p.feed.loading ? qsTr("Loading…") : qsTr("No model activity yet.")
        color: Look.textTertiary
    }
    ModelActivityList {
        eng: p.eng
        Layout.fillWidth: true
        Layout.preferredHeight: p.feed.count === 0 ? 0 : p.listHeight
        visible: p.feed.count > 0
        feed: p.feed
        nowSec: p.nowSec
        compact: p.compact
    }
}
