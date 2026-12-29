// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock
import "../qml"

// Dev scene for dockshot: a stand-in wallpaper, the dock where its surface would be, and optionally an overlay.
Item {
    id: scene
    property string overlay: ""
    property string wallpaper: ""
    property real sx: 0
    property real sy: 0
    property real sw: 100
    property real sh: 100
    property real ax: 0
    property real ay: 0
    property int subRow: -1
    property string tipText: ""
    property string tipDetail: ""
    Rectangle {
        anchors.fill: parent
        visible: scene.wallpaper === ""
        gradient: Gradient {
            GradientStop { position: 0.0; color: Theme.dark ? "#33425e" : "#9fb4d6" }
            GradientStop { position: 1.0; color: Theme.dark ? "#1b2233" : "#d8e2f2" }
        }
    }
    Image {
        anchors.fill: parent
        visible: scene.wallpaper !== ""
        source: scene.wallpaper !== "" ? "file://" + scene.wallpaper : ""
        fillMode: Image.PreserveAspectCrop
        smooth: true
    }
    // two stand-in windows (only when no wallpaper is requested)
    Rectangle { visible: scene.wallpaper === ""; x: 120; y: 90; width: 560; height: 340; radius: 10; color: Theme.surface; border.width: 1; border.color: Theme.hairline }
    Rectangle { visible: scene.wallpaper === ""; x: 360; y: 200; width: 520; height: 320; radius: 10; color: Theme.raised; border.width: 1; border.color: Theme.hairline }
    Dock { visible: scene.overlay !== "taskbar-menu"; x: scene.sx; y: scene.sy; width: scene.sw; height: scene.sh }
    Taskbar { visible: scene.overlay === "taskbar-menu"; x: 0; y: scene.height - Theme.taskbarHeight; width: scene.width; height: Theme.taskbarHeight }
    Tip {   // the hover tooltip, where DockManager::showTip puts it: centred on the item, 6 px above the strip
        visible: scene.overlay === "tip"
        text: scene.tipText
        detail: scene.tipDetail
        x: Math.round(scene.ax - width / 2)
        y: Math.round(scene.ay - height - 6)
    }
    Loader {
        anchors.fill: parent
        source: scene.overlay === "menu" || scene.overlay === "taskbar-menu" ? "../qml/DockMenu.qml" : scene.overlay === "customise" ? "../qml/DockCustomise.qml" : ""
        onLoaded: {
            item.anchorX = Qt.binding(() => scene.ax); item.anchorY = Qt.binding(() => scene.ay)
            if (scene.overlay === "taskbar-menu") { item.edge = Theme.dockEdge; item.clearance = Theme.taskbarHeight / 2 + 6 }
            else item.edge = Dock.position
            if (scene.subRow >= 0 && item.open) item.open(0, scene.subRow)
        }
    }
}
