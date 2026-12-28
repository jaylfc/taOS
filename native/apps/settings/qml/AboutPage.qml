// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos 1.0
import Taos.Apps 1.0
import Taos.Settings 1.0

PageFrame {
    id: page
    sectionId: "about"
    readonly property var about: Settings.about
    property string version: ""
    property string versionState: "loading"   // loading | ready | error
    // Diagnostics: the controller this device's apps talk to. One session is
    // stored per user, so every native app shares it (tsk-edrlfa).
    readonly property string controllerUrl: Taos.session.baseUrl

    function loadVersion() {
        versionState = "loading"
        Taos.http("GET", "/api/version", ({}), null, function (ok, value, error) {
            if (ok && value && value.version) { page.version = String(value.version); page.versionState = "ready" }
            else page.versionState = "error"
        })
    }
    Component.onCompleted: { about.refresh(); loadVersion() }

    SettingGroup {
        heading: qsTr("This device")
        SettingRow {
            settingId: "about.device"
            BodyText { text: page.about.deviceName; color: Look.textSecondary; wrapMode: Text.NoWrap; textFormat: Text.PlainText }
        }
        SettingRow {
            settingId: "about.controller"
            BodyText {
                text: page.controllerUrl.length ? page.controllerUrl : qsTr("Not signed in")
                color: Look.textSecondary
                wrapMode: Text.NoWrap
                textFormat: Text.PlainText
            }
        }
        SettingRow {
            settingId: "about.version"
            note: page.versionState === "error" ? qsTr("The controller did not answer.") : ""
            BodyText {
                visible: page.versionState !== "error"
                text: page.versionState === "ready" ? page.version : qsTr("Looking up...")
                color: Look.textSecondary
                wrapMode: Text.NoWrap
            }
            PillButton { big: true; visible: page.versionState === "error"; text: qsTr("Try again"); onClicked: page.loadVersion() }
        }
    }
    SettingGroup {
        settingId: "about.hardware"
        heading: qsTr("Hardware")
        Repeater {
            model: page.about.rows
            delegate: SettingRow {
                required property var modelData
                title: modelData.label
                BodyText { text: modelData.value; color: Look.textSecondary; wrapMode: Text.NoWrap }
            }
        }
    }
    SettingGroup {
        SettingRow {
            settingId: "about.activity"
            PillButton { big: true; text: qsTr("Open Activity"); onClicked: page.about.openActivity() }
        }
    }
}
