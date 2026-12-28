// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// The shared drop down for a setting. `model` is a list of strings, objects or a list model; `textRole` names the
// words. On a phone the list shows as many rows as the window has room for.
TaosCombo {
    id: pick
    property string label: ""
    pill: true
    accessibleName: label
    implicitWidth: 220
    implicitHeight: 36
    Layout.fillWidth: !!parent && parent.stackedRow === true
    popup.margins: TaosStyle.phoneRoom(pick.Window.width) ? 6 : 0
    popup.implicitHeight: TaosStyle.phoneRoom(pick.Window.width) ? popup.contentItem.implicitHeight + 8
                                                                : Math.min(popup.contentItem.implicitHeight + 8, 300)
}
