// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Settings 1.0
import Taos.Style 1.0

// A plugin's settings.panel: its declarative widgets drawn as Settings rows (status, battery, one segmented
// choice, switches, a name field, buttons). The plugin supplies data only; Settings decides the look.
// Below 520 px the rows stack and the segmented choice takes the whole width.
Group {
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
    Txt {
        visible: g.face && g.face.errorText.length > 0
        width: parent.width
        leftPadding: 16; rightPadding: 16; topPadding: 8; bottomPadding: 10
        text: g.face ? g.face.errorText : ""
        textFormat: Text.PlainText
        color: TaosStyle.danger
        Accessible.role: Accessible.AlertMessage
    }

    Component {
        id: statusRow
        SRow {
            property var spec: ({})
            objectName: "pluginStatus"
            title: g.rev >= 0 ? g.face.fill(spec.text || "") : ""
        }
    }
    Component {
        id: batteryRow
        Item {
            id: br
            property var spec: ({})
            objectName: "pluginBattery"
            height: 72
            Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 16 } height: 1; color: TaosStyle.hairline }
            Row {
                id: cells
                anchors { fill: parent; leftMargin: 16; rightMargin: 16 }
                Repeater {
                    model: br.spec.cells || []
                    delegate: Column {
                        required property var modelData
                        readonly property int level: g.rev >= 0 ? g.face.num(modelData.level, -1) : -1
                        readonly property bool charging: g.rev >= 0 && modelData.charging ? g.face.flag(modelData.charging) : false
                        width: cells.width / Math.max(1, (br.spec.cells || []).length)
                        y: 14
                        spacing: 2
                        Accessible.role: Accessible.StaticText
                        Accessible.name: level < 0 ? qsTr("%1 battery, not available").arg(modelData.label)
                                         : charging ? qsTr("%1 battery, %2 percent, charging").arg(modelData.label).arg(level)
                                         : qsTr("%1 battery, %2 percent").arg(modelData.label).arg(level)
                        Txt { text: modelData.label; font.pixelSize: TaosStyle.smallSize; color: TaosStyle.textSecondary; Accessible.ignored: true }
                        Row {
                            spacing: 6
                            // the same battery glyph as the sound menu: outline, fill to the level, a nub
                            Item {
                                visible: level >= 0
                                width: 22; height: 12
                                anchors.verticalCenter: parent.verticalCenter
                                readonly property color tone: charging ? TaosStyle.accent : level <= 10 ? TaosStyle.danger : TaosStyle.text
                                Rectangle { x: 0; y: 1; width: 19; height: 10; radius: 2.5; color: "transparent"; border.width: 1.5; border.color: parent.tone
                                            Rectangle { x: 2.5; y: 2.5; height: parent.height - 5; radius: 1; color: parent.parent.tone
                                                        width: Math.max(1, (parent.width - 5) * Math.max(0, Math.min(100, level)) / 100) } }
                                Rectangle { x: 19.5; y: 4; width: 2; height: 4; radius: 1; color: parent.tone }
                            }
                        Txt {
                            elide: Text.ElideRight
                            wrapMode: Text.NoWrap
                            text: level < 0 ? qsTr("Not available") : level + "%"
                            font.pixelSize: level < 0 ? TaosStyle.bodySize : TaosStyle.figureSize
                            font.weight: level < 0 ? Font.Normal : Font.DemiBold
                            color: level < 0 ? TaosStyle.textSecondary : level <= 10 ? TaosStyle.danger : TaosStyle.text
                            Accessible.ignored: true
                        }
                        }
                        Txt {
                            visible: level >= 0 && charging
                            text: qsTr("Charging")
                            font.pixelSize: TaosStyle.smallSize
                            color: TaosStyle.accent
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
            Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 16 } height: 1; color: TaosStyle.hairline }
            GridLayout {
                id: grid
                anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 16; rightMargin: 16 }
                columns: g.narrow ? 1 : 2
                columnSpacing: 16
                rowSpacing: 8
                Txt { Layout.fillWidth: true; text: sr.spec.label || "" }
                Segmented {
                    objectName: "pluginSegmentedControl"
                    fill: g.narrow
                    Layout.fillWidth: g.narrow
                    Layout.alignment: g.narrow ? Qt.AlignLeft : Qt.AlignRight
                    label: sr.spec.label || ""
                    options: sr.values.map(function (v) { return { value: v, label: sr.labelOf(v) } })
                    current: g.rev < 0 ? "" : (sr.spec.pending && g.face.str(sr.spec.pending).length > 0 ? g.face.str(sr.spec.pending) : g.face.str(sr.spec.current))
                    onPicked: function (v) { if (v !== current) g.face.invoke(sr.spec.action, v) }
                }
            }
        }
    }
    Component {
        id: toggleRow
        SRow {
            id: tg
            property var spec: ({})
            objectName: "pluginToggle"
            title: spec.title || ""
            note: spec.note || ""
            Toggle { label: tg.title; checked: g.rev >= 0 ? g.face.flag(tg.spec.bind) : false
                     onFlipped: (on) => g.face.invoke(tg.spec.action, on) }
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
                anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 16; rightMargin: 16 }
                columns: g.narrow ? 1 : 3
                columnSpacing: 8
                // stacked on a phone, the field and the button each keep their own 44 px reach
                rowSpacing: TaosStyle.phoneRoom(Window.width)
                            ? Math.max(8, Math.ceil(TaosStyle.minHit - (nameField.implicitHeight + renameButton.implicitHeight) / 2)) : 8
                Txt { Layout.fillWidth: true; text: rr.spec.label || qsTr("Name") }
                C.TextField {
                    id: nameField
                    TouchTarget {}
                    Layout.preferredWidth: g.narrow ? -1 : 200
                    Layout.fillWidth: g.narrow
                    text: g.rev >= 0 ? g.face.str(rr.spec.bind) : ""
                    maximumLength: 32
                    color: TaosStyle.text
                    selectionColor: TaosStyle.selection
                    font.family: "Inter"
                    font.pixelSize: TaosStyle.bodySize
                    Accessible.name: rr.spec.label || qsTr("Name")
                    background: Rectangle {
                        radius: 7; color: TaosStyle.track
                        border.width: nameField.activeFocus ? 2 : 1
                        border.color: nameField.activeFocus ? TaosStyle.focusRing : TaosStyle.hairline
                    }
                    onAccepted: if (text.trim().length > 0 && text.trim() !== g.face.str(rr.spec.bind)) g.face.invoke(rr.spec.action, text.trim())
                }
                Btn {
                    id: renameButton
                    text: qsTr("Rename")
                    kind: enabled ? "accent" : "normal"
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
            height: 52
            Btn {
                anchors { left: parent.left; leftMargin: 16; verticalCenter: parent.verticalCenter }
                text: bt.spec.label || ""
                onClicked: g.face.invoke(bt.spec.action)
            }
        }
    }
}
