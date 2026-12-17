// SPDX-License-Identifier: AGPL-3.0-or-later
// Throwaway spike program for game-bakeoff E0-3.
// Loads the same small 3D scene (scene.html) in a Qt WebEngine view.
// Not part of any taOS build; built and run standalone for the spike.
import QtQuick 2.15
import QtQuick.Window 2.15
import QtWebEngine 1.15

Window {
    id: root
    visible: true
    width: 800
    height: 600
    title: qsTr("Game bakeoff E0-3 - WebEngine view")

    WebEngineView {
        id: webView
        anchors.fill: parent
        url: "qrc:///scene.html"

        // Frame time reported back from the page via console messages.
        onConsoleMessage: function(msg) {
            if (msg.startsWith("frame-time|")) {
                var parts = msg.split("|");
                frameTimeMs.text = "frame ms: " + parts[1];
                fps.text = "fps: " + parts[2];
                stability.text = "stability: " + parts[3];
                // Forward to stdout for the measurement script to capture
                print(msg);
            }
        }
    }

    Column {
        anchors.bottom: parent.bottom
        anchors.left: parent.left
        anchors.margins: 10
        spacing: 4

        Text { id: frameTimeMs; text: "frame ms: -"; color: "white"; font.family: "monospace"; fontSize: 14 }
        Text { id: fps; text: "fps: -"; color: "white"; font.family: "monospace"; fontSize: 14 }
        Text { id: stability; text: "stability: -"; color: "white"; font.family: "monospace"; fontSize: 14 }
    }
}