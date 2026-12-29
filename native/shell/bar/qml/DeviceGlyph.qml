// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Shapes
import Taos.Bar

// Small line glyphs for the device kinds: usb, bluetooth, hdmi, analog,
// speaker, headphones, mic. Drawn, not loaded.
Item {
    id: g
    property string kind: "speaker"
    property color color: Theme.textSecondary
    width: 18
    height: 16

    BluetoothGlyph { visible: g.kind === "bluetooth"; anchors.centerIn: parent; color: g.color }
    // USB: a stem with a circle, a square and an arrow head.
    Shape {
        visible: g.kind === "usb"
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: g.color; strokeWidth: 1.5; fillColor: "transparent"; capStyle: ShapePath.RoundCap; joinStyle: ShapePath.RoundJoin
            startX: 3; startY: 8
            PathLine { x: 15; y: 8 }
            PathMove { x: 9; y: 8 }
            PathLine { x: 9; y: 3 }
            PathMove { x: 5; y: 8 }
            PathLine { x: 5; y: 12 }
            PathMove { x: 9; y: 8 }
            PathLine { x: 12; y: 5 }
            PathLine { x: 14; y: 5 }
        }
    }
    // HDMI: a trapezoid plug.
    Shape {
        visible: g.kind === "hdmi"
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: g.color; strokeWidth: 1.5; fillColor: "transparent"; joinStyle: ShapePath.RoundJoin
            startX: 2; startY: 4
            PathLine { x: 16; y: 4 }
            PathLine { x: 16; y: 8.5 }
            PathLine { x: 13.5; y: 12 }
            PathLine { x: 4.5; y: 12 }
            PathLine { x: 2; y: 8.5 }
            PathLine { x: 2; y: 4 }
        }
    }
    // Headphones: a band and two cups.
    Item {
        visible: g.kind === "headphones"
        anchors.fill: parent
        Shape {
            anchors.fill: parent
            preferredRendererType: Shape.CurveRenderer
            ShapePath {
                strokeColor: g.color; strokeWidth: 1.5; fillColor: "transparent"; capStyle: ShapePath.RoundCap
                startX: 2.5; startY: 11
                PathLine { x: 2.5; y: 8 }
                PathArc { x: 15.5; y: 8; radiusX: 6.5; radiusY: 6.5 }
                PathLine { x: 15.5; y: 11 }
            }
        }
        Rectangle { x: 2.5; y: 9.5; width: 3.5; height: 5.5; radius: 1.5; color: "transparent"; border.width: 1.5; border.color: g.color }
        Rectangle { x: 12; y: 9.5; width: 3.5; height: 5.5; radius: 1.5; color: "transparent"; border.width: 1.5; border.color: g.color }
    }
    // Earbuds: two buds, each with its stem.
    Item {
        visible: g.kind === "earbuds"
        anchors.fill: parent
        Rectangle { x: 1; y: 1.5; width: 6.5; height: 6.5; radius: 3.25; color: "transparent"; border.width: 1.5; border.color: g.color }
        Rectangle { x: 5.6; y: 5.5; width: 1.9; height: 9.5; radius: 0.95; color: g.color }
        Rectangle { x: 10.5; y: 1.5; width: 6.5; height: 6.5; radius: 3.25; color: "transparent"; border.width: 1.5; border.color: g.color }
        Rectangle { x: 10.5; y: 5.5; width: 1.9; height: 9.5; radius: 0.95; color: g.color }
    }
    // Plus: add a device.
    Item {
        visible: g.kind === "plus"
        anchors.fill: parent
        Rectangle { x: 3; y: 7.25; width: 12; height: 1.5; radius: 0.75; color: g.color }
        Rectangle { x: 8.25; y: 2; width: 1.5; height: 12; radius: 0.75; color: g.color }
    }
    // Microphone: a capsule, the holder round it and a stem.
    Item {
        visible: g.kind === "mic"
        anchors.fill: parent
        Rectangle { x: 6.25; y: 0.5; width: 5.5; height: 10; radius: 2.75; color: "transparent"; border.width: 1.5; border.color: g.color }
        Shape {
            anchors.fill: parent
            preferredRendererType: Shape.CurveRenderer
            ShapePath {
                strokeColor: g.color; strokeWidth: 1.5; fillColor: "transparent"; capStyle: ShapePath.RoundCap
                startX: 3.75; startY: 7.5
                PathArc { x: 14.25; y: 7.5; radiusX: 5.25; radiusY: 5.25; direction: PathArc.Counterclockwise }
                PathMove { x: 9; y: 12.75 }
                PathLine { x: 9; y: 15.25 }
            }
        }
    }
    // Ethernet socket.
    Shape {
        visible: g.kind === "eth"
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: g.color; strokeWidth: 1.5; fillColor: "transparent"; joinStyle: ShapePath.RoundJoin; capStyle: ShapePath.RoundCap
            startX: 2; startY: 2
            PathLine { x: 16; y: 2 }
            PathLine { x: 16; y: 11 }
            PathLine { x: 13; y: 11 }
            PathLine { x: 13; y: 14.5 }
            PathLine { x: 5; y: 14.5 }
            PathLine { x: 5; y: 11 }
            PathLine { x: 2; y: 11 }
            PathLine { x: 2; y: 2 }
            PathMove { x: 6; y: 2 }
            PathLine { x: 6; y: 5 }
            PathMove { x: 9; y: 2 }
            PathLine { x: 9; y: 5 }
            PathMove { x: 12; y: 2 }
            PathLine { x: 12; y: 5 }
        }
    }
    // Sun: brightness.
    Item {
        visible: g.kind === "sun"
        anchors.fill: parent
        Rectangle { x: 5.5; y: 4.5; width: 7; height: 7; radius: 3.5; color: "transparent"; border.width: 1.5; border.color: g.color }
        Repeater {
            model: 8
            Item {
                required property int index
                x: 9; y: 8
                rotation: index * 45
                Rectangle { x: -0.75; y: -8; width: 1.5; height: 2.5; radius: 0.75; color: g.color }
            }
        }
    }
    // Mouse and keyboard.
    Item {
        visible: g.kind === "mouse"
        anchors.fill: parent
        Rectangle { x: 4; y: 0.5; width: 10; height: 15; radius: 5; color: "transparent"; border.width: 1.5; border.color: g.color }
        Rectangle { x: 8.3; y: 3.5; width: 1.4; height: 3.5; radius: 0.7; color: g.color }
    }
    Item {
        visible: g.kind === "keyboard"
        anchors.fill: parent
        Rectangle { x: 0.5; y: 3; width: 17; height: 10.5; radius: 2.5; color: "transparent"; border.width: 1.5; border.color: g.color }
        Rectangle { x: 5; y: 9.5; width: 8; height: 1.4; radius: 0.7; color: g.color }
        Repeater {
            model: 4
            Rectangle { required property int index; x: 3.5 + index * 3; y: 6; width: 1.6; height: 1.6; radius: 0.8; color: g.color }
        }
    }
    // Speaker (and analog jack): the bar's speaker glyph.
    VolumeIcon { visible: g.kind === "speaker" || g.kind === "analog"; level: "medium"; color: g.color; anchors.centerIn: parent }
}
