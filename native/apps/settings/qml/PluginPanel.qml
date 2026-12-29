// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Settings 1.0

// A plugin's settings.panel: its declarative widgets drawn as Settings rows (status, battery, one segmented
// choice, switches, a name field, buttons). The plugin supplies data only; Settings decides the look.
// Below 520 px the rows stack and the segmented choice takes the whole width.
SettingGroup {
    id: g
    property var face: null
    property bool active: false           // the page is on screen: the engine is asked for
    readonly property bool narrow: width < 520
    readonly property int rev: face ? face.revision : -1
    objectName: "pluginPanel"
    heading: face ? face.settingsTitle : ""
    visible: !!face && face.available && face.test(face.settingsVisibleIf)
    onActiveChanged: if (active && face) face.ensure()
    Component.onCompleted: if (active && face) face.ensure()

    Repeater {
        model: g.face ? g.face.settingsSection : []
        delegate: Loader {
            id: ld
            required property var modelData
            readonly property bool shown: g.rev >= 0 && g.face.test(modelData.visibleIf || "")
            width: parent ? parent.width : 400
            active: shown
            visible: shown
            sourceComponent: modelData.type === "status" ? statusRow : modelData.type === "battery" ? batteryRow
                           : modelData.type === "segmented" ? segmentedRow : modelData.type === "toggle" ? toggleRow
                           : modelData.type === "rename" ? renameRow : modelData.type === "button" ? buttonRow : null
            onLoaded: item.spec = ld.modelData
        }
    }
    BodyText {
        visible: g.face && g.face.errorText.length > 0
        width: parent.width
        leftPadding: 18; rightPadding: 18; topPadding: 8; bottomPadding: 10
        text: g.face ? g.face.errorText : ""
        color: Look.danger
        Accessible.role: Accessible.AlertMessage
    }

    Component {
        id: statusRow
        SettingRow {
            property var spec: ({})
            objectName: "pluginStatus"
            divider: !!parent && parent.y > 0
            title: g.rev >= 0 ? g.face.fill(spec.text || "") : ""
        }
    }
    Component {
        id: batteryRow
        Item {
            id: br
            property var spec: ({})
            objectName: "pluginBattery"
            height: cells.implicitHeight + 28
            Rectangle { x: 18; width: parent.width - 36; height: 1; color: Look.hairline; visible: !!br.parent && br.parent.y > 0 }
            Row {
                id: cells
                x: 18; y: 14; width: parent.width - 36
                Repeater {
                    model: br.spec.cells || []
                    delegate: Column {
                        required property var modelData
                        readonly property int level: g.rev >= 0 ? g.face.num(modelData.level, -1) : -1
                        readonly property bool charging: g.rev >= 0 && modelData.charging ? g.face.flag(modelData.charging) : false
                        width: cells.width / Math.max(1, (br.spec.cells || []).length)
                        spacing: 2
                        Accessible.role: Accessible.StaticText
                        Accessible.name: level < 0 ? qsTr("%1 battery, not available").arg(modelData.label)
                                         : charging ? qsTr("%1 battery, %2 percent, charging").arg(modelData.label).arg(level)
                                         : qsTr("%1 battery, %2 percent").arg(modelData.label).arg(level)
                        BodyText { text: modelData.label; font.pixelSize: Look.small; color: Look.textSecondary; Accessible.ignored: true }
                        Row {
                            spacing: 6
                            // the same battery glyph as the sound menu: outline, fill to the level, a nub
                            Item {
                                visible: level >= 0
                                width: 22; height: 12
                                anchors.verticalCenter: parent.verticalCenter
                                readonly property color tone: charging ? Look.accent : level <= 10 ? Look.danger : Look.text
                                Rectangle { x: 0; y: 1; width: 19; height: 10; radius: 2.5; color: "transparent"; border.width: 1.5; border.color: parent.tone
                                            Rectangle { x: 2.5; y: 2.5; height: parent.height - 5; radius: 1; color: parent.parent.tone
                                                        width: Math.max(1, (parent.width - 5) * Math.max(0, Math.min(100, level)) / 100) } }
                                Rectangle { x: 19.5; y: 4; width: 2; height: 4; radius: 1; color: parent.tone }
                            }
                            BodyText {
                                elide: Text.ElideRight
                                wrapMode: Text.NoWrap
                                text: level < 0 ? qsTr("Not available") : level + "%"
                                font.pixelSize: level < 0 ? Look.body : Look.pageTitle
                                font.weight: level < 0 ? Font.Normal : Font.DemiBold
                                color: level < 0 ? Look.textSecondary : level <= 10 ? Look.danger : Look.text
                                Accessible.ignored: true
                            }
                        }
                        BodyText {
                            visible: level >= 0 && charging
                            text: qsTr("Charging")
                            font.pixelSize: Look.small
                            color: Look.accent
                            Accessible.ignored: true
                        }
                    }
                }
            }
        }
    }
    Component {
        id: segmentedRow
        Item {
            id: sr
            property var spec: ({})
            readonly property var values: g.rev < 0 ? [] : typeof spec.options === "string" ? g.face.list(spec.options)
                                          : (spec.options || []).map(function (o) { return typeof o === "string" ? o : o.value })
            function labelOf(v) { const l = spec.labels ? spec.labels[v] : undefined; return l && l.label ? l.label : v }
            objectName: "pluginSegmented"
            height: grid.implicitHeight + 22
            readonly property var words: values.map(function (v) { return labelOf(v) })
            readonly property string current: g.rev < 0 ? "" : (spec.pending && g.face.str(spec.pending).length > 0 ? g.face.str(spec.pending) : g.face.str(spec.current))
            readonly property real room: width - 36
            readonly property var widths: words.map(function (w) { return measure.advanceWidth(w) })
            // beside the label each segment is as wide as its words; under it they share the line equally
            readonly property bool beside: !g.narrow && widths.reduce(function (a, w) { return a + w + 32 }, 6) + caption.implicitWidth + 16 <= room
            readonly property bool fits: beside || words.length * (Math.max.apply(null, [0].concat(widths)) + 16) + Math.max(0, words.length - 1) * 4 + 6 <= room
            function pick(v) { if (v !== current) g.face.invoke(spec.action, v) }
            FontMetrics { id: measure; font.family: Look.family; font.pixelSize: Look.line; font.weight: Font.DemiBold }
            Rectangle { x: 18; width: parent.width - 36; height: 1; color: Look.hairline; visible: !!sr.parent && sr.parent.y > 0 }
            GridLayout {
                id: grid
                anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 18; rightMargin: 18 }
                columns: sr.beside ? 2 : 1
                columnSpacing: 16
                rowSpacing: 8
                BodyText { id: caption; Layout.fillWidth: true; text: sr.spec.label || "" }
                Choice {
                    objectName: "pluginSegmentedControl"
                    visible: sr.fits
                    fill: !sr.beside
                    Layout.fillWidth: !sr.beside
                    Layout.alignment: sr.beside ? Qt.AlignRight : Qt.AlignLeft
                    label: sr.spec.label || ""
                    options: sr.values.map(function (v) { return { value: v, label: sr.labelOf(v) } })
                    current: sr.current
                    onPicked: function (v) { sr.pick(v) }
                }
                Picker {
                    id: list
                    objectName: "pluginSegmentedPicker"
                    visible: !sr.fits
                    Layout.fillWidth: true
                    label: sr.spec.label || ""
                    model: sr.words
                    function stored() { return sr.values.indexOf(sr.current) }
                    currentIndex: stored()
                    // choosing moves the list by itself: go back to showing what is in force
                    onActivated: (i) => { sr.pick(sr.values[i]); list.currentIndex = Qt.binding(list.stored) }
                }
            }
        }
    }
    Component {
        id: toggleRow
        SettingRow {
            id: tg
            property var spec: ({})
            objectName: "pluginToggle"
            divider: !!parent && parent.y > 0
            title: spec.title || ""
            note: spec.note || ""
            TaosSwitch {
                label: tg.title
                checked: g.rev >= 0 ? g.face.flag(tg.spec.bind) : false
                onFlipped: (on) => g.face.invoke(tg.spec.action, on)
            }
        }
    }
    Component {
        id: renameRow
        Item {
            id: rr
            property var spec: ({})
            objectName: "pluginRename"
            height: nameGrid.implicitHeight + 22
            GridLayout {
                id: nameGrid
                anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 18; rightMargin: 18 }
                columns: g.narrow ? 1 : 3
                columnSpacing: 8
                // stacked on a phone, the field and the button each keep their own 44 px reach
                rowSpacing: Look.phoneRoom(Window.width)
                            ? Math.max(8, Math.ceil(Look.minHit - (nameField.implicitHeight + renameButton.implicitHeight) / 2)) : 8
                BodyText { Layout.fillWidth: true; text: rr.spec.label || qsTr("Name") }
                TaosField {
                    id: nameField
                    pill: true
                    Layout.preferredWidth: g.narrow ? -1 : 200
                    Layout.preferredHeight: 36
                    Layout.fillWidth: g.narrow
                    text: g.rev >= 0 ? g.face.str(rr.spec.bind) : ""
                    maximumLength: 32
                    accessibleName: rr.spec.label || qsTr("Name")
                    onAccepted: if (text.trim().length > 0 && text.trim() !== g.face.str(rr.spec.bind)) g.face.invoke(rr.spec.action, text.trim())
                }
                PillButton {
                    id: renameButton
                    big: true
                    text: qsTr("Rename")
                    variant: enabled ? "primary" : "tint"
                    enabled: nameField.text.trim().length > 0 && g.rev >= 0 && nameField.text.trim() !== g.face.str(rr.spec.bind)
                    onClicked: g.face.invoke(rr.spec.action, nameField.text.trim())
                }
            }
        }
    }
    Component {
        id: buttonRow
        Item {
            id: bt
            property var spec: ({})
            objectName: "pluginButton"
            height: 56
            PillButton {
                big: true
                anchors { left: parent.left; leftMargin: 18; verticalCenter: parent.verticalCenter }
                text: bt.spec.label || ""
                onClicked: g.face.invoke(bt.spec.action)
            }
        }
    }
}
