// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0

// A day, shown in words on a pill; pressing it opens a month to choose from.
PillButton {
    id: root
    property string date: ""   // YYYY-MM-DD, "" = none chosen
    property string today: ""
    property string label: ""
    signal picked(string date)

    big: true
    glyph: "calendar"
    text: date === "" ? label : new Date(date + "T12:00:00").toLocaleDateString(Qt.locale("en_GB"), "d MMM yyyy")
    accessibleName: label + (date !== "" ? ": " + text : "")
    onClicked: pop.open()

    C.Popup {
        id: pop
        objectName: root.objectName + "Calendar"
        parent: C.Overlay.overlay
        anchors.centerIn: parent
        modal: true
        dim: true
        focus: true
        padding: Look.space4
        width: Math.min(360, parent ? parent.width - 2 * Look.space4 : 360)
        C.Overlay.modal: Rectangle { color: Look.scrim }
        background: Rectangle { radius: Look.radiusAsk; color: Look.surface; border.width: 1; border.color: Look.hairline }
        onOpened: month.take()
        contentItem: MonthGrid {
            id: month
            selected: root.date
            today: root.today
            onPicked: (d) => {
                pop.close()
                root.picked(d)
            }
        }
    }
}
