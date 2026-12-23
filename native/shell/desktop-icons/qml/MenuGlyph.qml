// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.DesktopIcons

// The submenu chevron, drawn from two bars in a theme colour (same mark as the dock's menu).
Item {
    id: g
    property color color: Theme.text
    width: 14
    height: 14
    Rectangle { x: 4.34; y: 3.89; width: 6.4; height: 1.7; radius: 0.85; rotation: 45; color: g.color }
    Rectangle { x: 4.34; y: 8.41; width: 6.4; height: 1.7; radius: 0.85; rotation: -45; color: g.color }
}
