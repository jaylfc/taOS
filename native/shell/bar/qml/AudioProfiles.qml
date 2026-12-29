// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// A sound card's modes: one segmented control for up to three short ones, else a tile each.
Column {
    id: root
    property bool show: false
    property string title: ""
    property var model: null        // Audio.outputProfiles or Audio.inputProfiles
    property bool output: true
    property var list: []           // [{ card, name, label, active }]
    readonly property bool asSegments: list.length > 1 && list.length <= 3 && choice.fits
    visible: show
    width: parent ? parent.width : 360
    spacing: 8

    function read() {
        const l = []
        for (var i = 0; i < rows.count; ++i) {
            const o = rows.objectAt(i)
            if (o) l.push({ card: o.card, name: o.name, label: o.label, active: o.active })
        }
        list = l
    }
    Instantiator {
        id: rows
        model: root.model
        delegate: QtObject {
            required property int card
            required property string name
            required property string label
            required property bool active
            onActiveChanged: Qt.callLater(root.read)
            onLabelChanged: Qt.callLater(root.read)
        }
        onObjectAdded: root.read()
        onObjectRemoved: Qt.callLater(root.read)
    }
    function pick(name) {
        const p = root.list.filter(function (x) { return x.name === name })
        if (p.length) Audio.selectProfile(p[0].card, name, root.output)
    }

    SectionLabel { text: root.title }
    Choice {
        id: choice
        visible: root.asSegments
        label: root.title
        namePrefix: root.output ? "outMode_" : "inMode_"
        options: root.list.length <= 3 ? root.list.map(function (p) { return { value: p.name, label: p.label } }) : []
        current: { const a = root.list.filter(function (p) { return p.active }); return a.length ? a[0].name : "" }
        onPicked: function (v) { root.pick(v) }
    }
    Repeater {
        model: root.asSegments ? [] : root.list
        delegate: MenuRow {
            id: mode
            required property var modelData
            title: modelData.label
            accessibleName: modelData.active ? qsTr("%1, selected").arg(modelData.label) : modelData.label
            emphasized: modelData.active
            onActivated: root.pick(modelData.name)
            DeviceGlyph { kind: root.output ? "speaker" : "mic"; color: mode.glyphColor; anchors.centerIn: parent }
        }
    }
}
