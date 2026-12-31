// SPDX-License-Identifier: AGPL-3.0-or-later
// Now: everything on this controller, then the other machines.
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

PageScroll {
    id: page
    objectName: "page_now"
    property var eng
    property var feed
    property bool admin: false

    ControllerHeader { eng: page.eng; admin: page.admin; Layout.fillWidth: true }
    Meters { eng: page.eng; Layout.fillWidth: true }
    MachineSections { eng: page.eng; admin: page.admin }
    NowLists { eng: page.eng; feed: page.feed; Layout.fillWidth: true }
}
