// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// PaneLayout arranges the cluster shell's panes - sidebar, list, detail and
// inspector - from the window's width class (compact, expanded, wide, xwide).
// The width class comes from WidthClass, never from a width comparison in here.
Item {
    id: root
    property string widthClass: "compact"
    property Component sidebar: null
    property Component list: null
    property Component detail: null
    property Component inspector: null

    RowLayout {
        anchors.fill: parent
        spacing: 0

        Loader {
            sourceComponent: root.sidebar
            visible: root.widthClass !== "compact" && root.sidebar !== null
            Layout.preferredWidth: 240
            Layout.fillHeight: true
        }

        Loader {
            sourceComponent: root.list
            visible: root.list !== null
            Layout.fillHeight: true
            Layout.preferredWidth: (root.widthClass === "compact" || root.widthClass === "expanded") ? -1 : 400
            Layout.fillWidth: root.widthClass === "compact" || root.widthClass === "expanded"
        }

        Loader {
            sourceComponent: root.detail
            visible: root.widthClass !== "compact" && root.widthClass !== "expanded" && root.detail !== null
            Layout.fillHeight: true
            Layout.fillWidth: true
        }

        Loader {
            sourceComponent: root.inspector
            visible: root.widthClass === "xwide" && root.inspector !== null
            Layout.fillHeight: true
            Layout.preferredWidth: 400
        }
    }
}
