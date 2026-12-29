// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// One month. Arrow keys move by a day and a week, Page Up and Down by a month; Return chooses.
FocusScope {
    id: root
    property string selected: ""
    property string today: ""
    property string cursor: ""   // the day the keys are on
    signal picked(string date)

    readonly property var base: parse(cursor !== "" ? cursor : selected !== "" ? selected : today)
    readonly property int year: base.getFullYear()
    readonly property int month: base.getMonth()
    readonly property int lead: (new Date(year, month, 1, 12).getDay() + 6) % 7 // weeks begin on Monday
    readonly property int days: new Date(year, month + 1, 0, 12).getDate()
    readonly property real cell: Math.floor(width / 7)

    implicitHeight: column.implicitHeight
    implicitWidth: 280
    activeFocusOnTab: true

    function parse(s) { return s ? new Date(s + "T12:00:00") : new Date() }
    function iso(d) { return Qt.formatDate(d, "yyyy-MM-dd") }
    function take() { cursor = selected !== "" ? selected : today; forceActiveFocus(Qt.TabFocusReason) }
    function move(n) {
        const d = parse(cursor !== "" ? cursor : selected !== "" ? selected : today)
        d.setDate(d.getDate() + n)
        cursor = iso(d)
    }
    function turn(n) {
        const d = new Date(year, month + n, 1, 12)
        cursor = iso(d)
    }
    // the keys start on a day, however the focus arrived
    onActiveFocusChanged: if (activeFocus && cursor === "") cursor = selected !== "" ? selected : today
    Keys.onLeftPressed: move(-1)
    Keys.onRightPressed: move(1)
    Keys.onUpPressed: move(-7)
    Keys.onDownPressed: move(7)
    Keys.onReturnPressed: picked(cursor)
    Keys.onSpacePressed: picked(cursor)
    Keys.onPressed: (e) => {
        if (e.key === Qt.Key_PageUp || e.key === Qt.Key_PageDown) {
            turn(e.key === Qt.Key_PageUp ? -1 : 1)
            e.accepted = true
        }
    }
    Accessible.role: Accessible.Table
    Accessible.name: qsTr("Calendar")
    Accessible.description: cursor !== "" ? parse(cursor).toLocaleDateString(Qt.locale("en_GB"), "d MMMM yyyy") : ""

    ColumnLayout {
        id: column
        width: parent.width
        spacing: Look.space2
        RowLayout {
            Layout.fillWidth: true
            TaosText {
                objectName: "monthName"
                Layout.fillWidth: true
                Layout.leftMargin: Look.space2
                text: new Date(root.year, root.month, 1, 12).toLocaleDateString(Qt.locale("en_GB"), "MMMM yyyy")
                font.weight: Font.DemiBold
                Accessible.ignored: false
                Accessible.role: Accessible.StaticText
                Accessible.name: text
            }
            RoundButton { objectName: "monthBack"; glyph: "chevron-left"; accessibleName: qsTr("Previous month")
                          onClicked: root.turn(-1) }
            RoundButton { objectName: "monthNext"; glyph: "chevron-right"; accessibleName: qsTr("Next month")
                          onClicked: root.turn(1) }
        }
        Grid {
            columns: 7
            Repeater {
                model: [qsTr("Mo"), qsTr("Tu"), qsTr("We"), qsTr("Th"), qsTr("Fr"), qsTr("Sa"), qsTr("Su")]
                TaosText {
                    required property string modelData
                    width: root.cell
                    horizontalAlignment: Text.AlignHCenter
                    text: modelData
                    font.pixelSize: Look.caption
                    color: Look.textSecondary
                }
            }
            Repeater {
                model: root.lead + root.days
                C.AbstractButton {
                    id: dayButton
                    required property int index
                    readonly property int number: index - root.lead + 1
                    readonly property string date: number > 0 ? root.iso(new Date(root.year, root.month, number, 12)) : ""
                    readonly property bool chosen: date !== "" && date === root.selected
                    objectName: "day_" + date
                    enabled: number > 0 && (root.today === "" || date <= root.today)
                    width: root.cell
                    height: Math.min(Look.phoneRoom(Window.width) ? Look.minHit : 36, root.cell)
                    hoverEnabled: true
                    focusPolicy: Qt.NoFocus
                    Accessible.ignored: number <= 0
                    Accessible.role: Accessible.Button
                    Accessible.name: number <= 0 ? "" : root.parse(date).toLocaleDateString(Qt.locale("en_GB"), "d MMMM yyyy")
                                     + (date === root.today ? ", " + qsTr("today") : "")
                    Accessible.selected: chosen
                    Accessible.onPressAction: clicked()
                    onClicked: {
                        root.cursor = date
                        root.picked(date)
                    }
                    background: Item {
                        Rectangle {
                            anchors.centerIn: parent
                            width: Math.min(parent.width, parent.height)
                            height: width
                            radius: width / 2
                            color: dayButton.chosen ? Look.accent : dayButton.down ? Look.pressed
                                   : dayButton.hovered ? Look.hover : "transparent"
                            border.width: root.activeFocus && dayButton.date === root.cursor ? 2 : 0
                            border.color: Look.focusRing
                        }
                    }
                    contentItem: TaosText {
                        visible: dayButton.number > 0
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        text: dayButton.number
                        font.weight: dayButton.chosen || dayButton.date === root.today ? Font.Bold : Font.Normal
                        color: dayButton.chosen ? Look.accentText : !dayButton.enabled ? Look.textTertiary
                               : dayButton.date === root.today ? Look.accent : Look.text
                    }
                }
            }
        }
    }
}
