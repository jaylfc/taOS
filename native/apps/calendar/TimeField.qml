// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// A time as the person's clock writes it; typed as 14:30, 1430 or 2:30 pm.
TaosField {
    id: root
    required property var engine
    property bool compact: false
    property string value: ""          // HH:mm, "" while what is typed is no time
    signal picked(string time)
    signal entered()

    implicitHeight: compact ? 48 : 32
    implicitWidth: 90
    function show() { if (value !== "") text = engine.showTime(value) }
    onValueChanged: if (!activeFocus) show()
    onActiveFocusChanged: if (!activeFocus) show()
    Component.onCompleted: show()
    onTextEdited: picked(engine.parseTime(text))
    onAccepted: entered()
}
