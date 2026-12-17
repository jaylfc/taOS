// SPDX-License-Identifier: AGPL-3.0-or-later
// E0-4 spike: first-person movement in a small level with Qt Quick 3D and
// the Qt Quick 3D Physics module, inside a TaosWindow built from the shared
// taOS components (Taos.Style, Taos.Apps). Throwaway: excluded from builds.
import QtQuick
import QtQuick3D
import QtQuick3D.Physics
import Taos.Style 1.0
import Taos.Apps 1.0

TaosWindow {
    id: win
    width: 1280
    height: 720
    title: qsTr("E0-4: Qt Quick 3D slice")

    property real moveSpeed: 5.0
    property real mouseSensitivity: 0.003
    property var moveDir: Qt.vector3d(0, 0, 0)
    property real yaw: 0
    property real pitch: 0
    property int frames: 0
    property real frameTimeMs: 0

    Item {
        id: input
        anchors.fill: parent
        focus: true

        Keys.onPressed: (event) => {
            if (event.key === Qt.Key_W) moveDir.z = -1
            else if (event.key === Qt.Key_S) moveDir.z = 1
            else if (event.key === Qt.Key_A) moveDir.x = -1
            else if (event.key === Qt.Key_D) moveDir.x = 1
            event.accepted = true
        }
        Keys.onReleased: (event) => {
            if (event.key === Qt.Key_W && moveDir.z < 0) moveDir.z = 0
            else if (event.key === Qt.Key_S && moveDir.z > 0) moveDir.z = 0
            else if (event.key === Qt.Key_A && moveDir.x < 0) moveDir.x = 0
            else if (event.key === Qt.Key_D && moveDir.x > 0) moveDir.x = 0
            event.accepted = true
        }

        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.LeftButton
            onPressed: (mouse) => { input.forceActiveFocus() }
            onPositionChanged: (mouse) => {
                if (mouse.pressed) {
                    yaw += mouse.delta.x * win.mouseSensitivity
                    pitch += mouse.delta.y * win.mouseSensitivity
                    pitch = Math.min(Math.max(pitch, -1.4), 1.4)
                }
            }
        }
    }

    View3D {
        id: view
        anchors.fill: parent
        camera: camera

        PerspectiveCamera {
            id: camera
            position: Qt.vector3d(playerBody.position.x, playerBody.position.y + 0.15, playerBody.position.z)
            eulerRotation.x: -pitch * 180 / Math.PI
            eulerRotation.y: yaw * 180 / Math.PI
        }

        DirectionalLight {
            position: Qt.vector3d(0, 4, 4)
            eulerRotation.x: -45
            eulerRotation.y: -30
        }

        PhysicsWorld {
            id: world
            fixedTimeStep: 1.0 / 60.0
            gravity: Qt.vector3d(0, -9.81, 0)
        }

        // ---- small level: floor and four walls ----
        Node {
            position: Qt.vector3d(0, -0.51, 0)
            Model {
                geometry: Box { size: Qt.vector3d(20, 1, 20) }
                materials: [PrincipledMaterial { baseColor: "#2A2A2E" }]
            }
            StaticRigidBody {
                position: Qt.vector3d(0, -0.51, 0)
                colliders: BoxCollider { size: Qt.vector3d(20, 1, 20) }
            }
        }
        Node {
            position: Qt.vector3d(0, 2.5, -10)
            Model {
                geometry: Box { size: Qt.vector3d(20, 6, 1) }
                materials: [PrincipledMaterial { baseColor: "#3A3A40" }]
            }
            StaticRigidBody {
                position: Qt.vector3d(0, 2.5, -10)
                colliders: BoxCollider { size: Qt.vector3d(20, 6, 1) }
            }
        }
        Node {
            position: Qt.vector3d(0, 2.5, 10)
            Model {
                geometry: Box { size: Qt.vector3d(20, 6, 1) }
                materials: [PrincipledMaterial { baseColor: "#3A3A40" }]
            }
            StaticRigidBody {
                position: Qt.vector3d(0, 2.5, 10)
                colliders: BoxCollider { size: Qt.vector3d(20, 6, 1) }
            }
        }
        Node {
            position: Qt.vector3d(-10, 2.5, 0)
            Model {
                geometry: Box { size: Qt.vector3d(1, 6, 20) }
                materials: [PrincipledMaterial { baseColor: "#3A3A40" }]
            }
            StaticRigidBody {
                position: Qt.vector3d(-10, 2.5, 0)
                colliders: BoxCollider { size: Qt.vector3d(1, 6, 20) }
            }
        }
        Node {
            position: Qt.vector3d(10, 2.5, 0)
            Model {
                geometry: Box { size: Qt.vector3d(1, 6, 20) }
                materials: [PrincipledMaterial { baseColor: "#3A3A40" }]
            }
            StaticRigidBody {
                position: Qt.vector3d(10, 2.5, 0)
                colliders: BoxCollider { size: Qt.vector3d(1, 6, 20) }
            }
        }
        // ---- pushable boxes ----
        Node {
            position: Qt.vector3d(-3, 0.5, -2)
            Model {
                geometry: Box { size: Qt.vector3d(1, 1, 1) }
                materials: [PrincipledMaterial { baseColor: "#C0A060" }]
            }
            RigidBody {
                position: Qt.vector3d(-3, 0.5, -2)
                colliders: BoxCollider { size: Qt.vector3d(1, 1, 1) }
                mass: 5
            }
        }
        Node {
            position: Qt.vector3d(2, 0.5, 4)
            Model {
                geometry: Box { size: Qt.vector3d(1, 1, 1) }
                materials: [PrincipledMaterial { baseColor: "#C0A060" }]
            }
            RigidBody {
                position: Qt.vector3d(2, 0.5, 4)
                colliders: BoxCollider { size: Qt.vector3d(1, 1, 1) }
                mass: 5
            }
        }
        // ---- player: capsule body with a box visual, camera rides on it ----
        Node {
            id: player
            position: playerBody.position
            Model {
                geometry: Box { size: Qt.vector3d(0.5, 1.7, 0.5) }
                materials: [PrincipledMaterial { baseColor: TaosStyle.accent }]
            }
        }
        RigidBody {
            id: playerBody
            position: Qt.vector3d(0, 1.6, 3)
            colliders: CapsuleCollider { radius: 0.25; height: 1.7 }
            mass: 60
            linearDamping: 0.6
        }
    }

    // ---- HUD from the shared components ----
    Column {
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.margins: Look.pad
        spacing: Look.gap

        TaosText {
            text: qsTr("E0-4 -- Qt Quick 3D slice")
            font.pixelSize: Look.titleSize
            color: Look.accent
        }
        TaosText {
            text: "speed: " + playerBody.linearVelocity.length().toFixed(1) + " m/s"
            font.pixelSize: Look.bodyMedium
        }
        TaosText {
            text: "position: " +
                  playerBody.position.x.toFixed(1) + ", " +
                  playerBody.position.y.toFixed(1) + ", " +
                  playerBody.position.z.toFixed(1)
        }
        TaosText {
            text: "frame time: " + frameTimeMs.toFixed(1) + " ms"
        }
        TaosText {
            text: qsTr("WASD = move, left drag = look, R = reset")
            font.pixelSize: Look.smallSize
            color: Look.textTertiary
        }
        TaosButton {
            text: qsTr("Reset player")
            variant: "ghost"
            onClicked: {
                playerBody.position = Qt.vector3d(0, 1.6, 3)
                playerBody.linearVelocity = Qt.vector3d(0, 0, 0)
                yaw = 0; pitch = 0
            }
        }
    }

    // ---- movement and measurement pulse ----
    Timer {
        interval: 16
        repeat: true
        running: true
        onTriggered: {
            var forward = Qt.vector3d(-Math.sin(yaw), 0, -Math.cos(yaw))
            var right = Qt.vector3d(Math.cos(yaw), 0, -Math.sin(yaw))
            var wish = Qt.vector3d(
                moveDir.x * right.x + moveDir.z * forward.x,
                0,
                moveDir.x * right.z + moveDir.z * forward.z)
            var len = Math.sqrt(wish.x * wish.x + wish.z * wish.z)
            if (len > 0) {
                wish.x = wish.x / len * win.moveSpeed
                wish.z = wish.z / len * win.moveSpeed
            }
            playerBody.linearVelocity = Qt.vector3d(wish.x, playerBody.linearVelocity.y, wish.z)
            frames += 1
        }
    }
    Timer {
        id: frameClock
        interval: 1000
        repeat: true
        running: true
        onTriggered: {
            frameTimeMs = 1000.0 / frames
            frames = 0
        }
    }
}
