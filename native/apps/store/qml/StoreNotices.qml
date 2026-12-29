// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos 1.0
import Taos.Apps 1.0

// What the page is showing when it is not the live catalogue, in one strip: the saved catalogue while the controller
// did not answer, or a plain line when a loaded catalogue has since failed to refresh.
Column {
    id: root
    property var app
    property var engine
    readonly property bool inCatalogue: app.section !== "webapps" && app.section !== "themes"

    StatusBanner {
        objectName: "statusLine"
        width: parent.width
        wrap: true
        shown: root.engine.statusText !== "" && root.inCatalogue
        text: root.engine.statusText
        glyph: root.app.needsSignIn ? "lock" : "wifi-off"
        actionText: root.app.needsSignIn ? qsTr("Sign in") : qsTr("Try again")
        actionObjectName: root.app.needsSignIn ? "statusSignIn" : "statusRetry"
        actionAccessibleName: root.app.needsSignIn ? qsTr("Sign in to taOS") : qsTr("Try the controller again")
        onAction: {
            if (root.app.needsSignIn) { root.app.openSignIn(); return }
            if (Taos.session.unreachable) Taos.session.start()
            root.engine.refresh()
        }
    }
    StatusBanner {
        objectName: "errorLine"
        width: parent.width
        wrap: true
        shown: root.engine.errorText !== "" && !root.engine.usingSnapshot && root.inCatalogue
        text: root.app.needsSignIn ? qsTr("Sign in to taOS to see the live catalogue.")
                                   : qsTr("The catalogue could not be refreshed. %1").arg(root.engine.errorText)
        actionText: root.app.needsSignIn ? qsTr("Sign in") : ""
        actionObjectName: "errorSignIn"
        actionAccessibleName: qsTr("Sign in to taOS")
        onAction: root.app.openSignIn()
    }
}
