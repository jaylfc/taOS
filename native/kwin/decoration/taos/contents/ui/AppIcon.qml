// SPDX-License-Identifier: AGPL-3.0-or-later
// Loaded through a Loader so the frame still loads cleanly in minimal Qt test
// environments without Kirigami, while rendering the real QIcon from KWin's
// decoration.client.icon on the desktop.
import QtQuick
import org.kde.kirigami as Kirigami

Kirigami.Icon {
    id: appIcon
    property var iconSource: null
    // "valid" is also true for an icon that draws nothing (a missing theme icon), so the pixels decide.
    readonly property bool hasIcon: checkLoader.item ? checkLoader.item.draws(iconSource) : valid
    source: iconSource
    fallback: ""
    isMask: false
    smooth: true

    Loader { id: checkLoader; source: "IconCheckBridge.qml" }
}
