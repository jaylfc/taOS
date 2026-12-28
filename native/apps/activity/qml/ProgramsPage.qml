// SPDX-License-Identifier: AGPL-3.0-or-later
// Programs: the ten that hold the most memory, as the controller reports them.
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

PageScroll {
    id: page
    objectName: "page_programs"
    property var eng
    title: qsTr("Programs")
    RowLayout {
        Layout.fillWidth: true
        TaosText { text: qsTr("The programs holding the most memory on the controller."); color: Look.textSecondary
                   Layout.fillWidth: true; wrapMode: Text.Wrap }
        RoundButton { glyph: "refresh"; accessibleName: qsTr("Refresh programs"); onClicked: page.eng.refresh() }
    }
    ProcessesList { processes: page.eng.activity.processes || []; compact: page.width < 520 }
}
