// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos 1.0
import Taos.Apps 1.0

// Every shared part of the look, in every state. The names and words are examples for pictures only.
Window {
    id: win
    width: 1240
    height: 800
    visible: true
    color: Look.ground
    title: "Parts of the look"
    readonly property string view: {
        const a = Taos.arguments.filter(function (s) { return s.indexOf("--view=") === 0 })
        return a.length ? a[0].slice(7) : "scene"
    }
    Loader {
        anchors.fill: parent
        source: win.view === "states" ? "States.qml" : win.view === "detail" ? "Detail.qml" : "Scene.qml"
        onLoaded: if (item.hasOwnProperty("variant")) item.variant = win.view
    }
}
