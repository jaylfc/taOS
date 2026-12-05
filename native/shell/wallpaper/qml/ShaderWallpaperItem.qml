// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.ShaderEffect

// ShaderWallpaperItem: A QML component that renders a GLSL fragment shader
// as a live wallpaper. Supports frame rate capping, pause/resume, and
// uniform parameter updates.
//
// Usage:
//   ShaderWallpaperItem {
//       shaderPath: "file:///path/to/shader.frag"
//       frameCap: 30
//       paused: false
//       params: { "density": 1.0, "speed": 0.5 }
//   }

Item {
    id: root
    property url shaderPath: ""
    property int frameCap: 30
    property bool paused: false
    property var params: ({})
    property size outputSize: Qt.size(width, height)

    // Internal timer for frame rate capping
    Timer {
        id: frameTimer
        interval: root.frameCap > 0 ? 1000 / root.frameCap : 16
        running: !root.paused && root.shaderPath !== ""
        repeat: true
        onTriggered: {
            shaderEffect.update()
        }
    }

    ShaderEffect {
        id: shaderEffect
        anchors.fill: parent
        visible: root.shaderPath !== ""

        property variant source: null
        property real time: 0
        property real resolutionX: root.width
        property real resolutionY: root.height

        fragmentShader: root.shaderPath

        // Uniforms from params
        property real density: root.params.density || 1.0
        property real speed: root.params.speed || 0.5
        property real glow: root.params.glow || 0.0

        onTimeChanged: {
            // Time uniform updated automatically by Qt Quick
        }
    }

    // Update uniforms when params change
    function updateParams(newParams) {
        for (var key in newParams) {
            if (shaderEffect.hasOwnProperty(key)) {
                shaderEffect[key] = newParams[key];
            }
        }
    }

    onParamsChanged: {
        updateParams(params)
    }

    onFrameCapChanged: {
        frameTimer.interval = frameCap > 0 ? 1000 / frameCap : 16
    }

    onPausedChanged: {
        frameTimer.running = !paused && shaderPath !== ""
    }

    onShaderPathChanged: {
        frameTimer.running = !paused && shaderPath !== ""
    }

    onOutputSizeChanged: {
        shaderEffect.resolutionX = outputSize.width
        shaderEffect.resolutionY = outputSize.height
    }

    // Time uniform animation
    NumberAnimation on shaderEffect.time {
        running: !root.paused && root.shaderPath !== ""
        from: 0
        to: 3600 // 1 hour, loops
        duration: 3600000
        loops: Animation.Infinite
    }

    Component.onCompleted: {
        if (shaderPath !== "") {
            shaderEffect.resolutionX = width
            shaderEffect.resolutionY = height
        }
    }
}
