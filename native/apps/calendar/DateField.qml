// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0

// A date, typed (2026-12-31 or 31 Dec 2026) or picked from a small month.
TaosField {
    id: root
    required property var engine
    property bool compact: false
    property string value: ""          // yyyy-MM-dd, "" while what is typed is no date
    signal picked(string date)
    signal entered()
    property string shown: value

    implicitHeight: compact ? 48 : 32
    rightPadding: implicitHeight
    function show() { if (value !== "") text = engine.dateText(value) }
    onValueChanged: if (!activeFocus) show()
    onActiveFocusChanged: if (!activeFocus) show()
    Component.onCompleted: show()
    onTextEdited: picked(engine.parseDate(text))
    onAccepted: entered()

    RoundButton {
        anchors { right: parent.right; rightMargin: 2; verticalCenter: parent.verticalCenter }
        size: root.compact ? 48 : 28
        glyph: "calendar"
        objectName: root.objectName + ".pick"
        accessibleName: qsTr("Pick: %1").arg(root.accessibleName)
        onClicked: { picker.month = root.value; picker.open() }
    }
    C.Popup {
        id: picker
        property string month: ""
        function turn(by) {
            const d = new Date((month || root.engine.today) + "T12:00:00Z")
            month = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + by, 1, 12)).toISOString().slice(0, 10)
        }
        objectName: "cal.picker"
        y: root.height + 4
        width: root.compact ? 7 * 48 + 2 * padding : 252
        padding: Look.space3
        margins: Look.space2           // never off the window, however low the field is
        focus: true
        background: Rectangle { radius: Look.radiusCard; color: Look.raised; border.width: 1; border.color: Look.hairline }
        contentItem: Column {
            spacing: Look.space2
            Item {
                width: picker.availableWidth
                height: previous.height
                RoundButton {
                    id: previous
                    size: root.compact ? 48 : 28
                    objectName: "cal.pick.prev"
                    glyph: "chevron-left"
                    accessibleName: qsTr("Previous month")
                    onClicked: picker.turn(-1)
                }
                TaosText {
                    anchors.centerIn: parent
                    text: picker.visible ? Qt.locale().toString(new Date((picker.month || root.engine.today) + "T12:00:00"), "MMMM yyyy") : ""
                    font.weight: Font.DemiBold
                }
                RoundButton {
                    anchors.right: parent.right
                    size: root.compact ? 48 : 28
                    objectName: "cal.pick.next"
                    glyph: "chevron-right"
                    accessibleName: qsTr("Next month")
                    onClicked: picker.turn(1)
                }
            }
            MiniMonth {
                width: picker.availableWidth
                tall: root.compact ? 48 : 28
                cellPrefix: "cal.pick."
                weekdays: root.engine.weekdays
                days: picker.visible ? root.engine.monthDays(picker.month) : []
                onPicked: function(date) {
                    picker.close()
                    root.text = root.engine.dateText(date)
                    root.picked(date)
                }
            }
        }
    }
}
