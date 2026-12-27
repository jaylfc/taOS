// SPDX-License-Identifier: AGPL-3.0-or-later
// Loaded through a Loader so the frame still loads cleanly in minimal Qt test
// environments without Kirigami, while rendering the real QIcon from KWin's
// decoration.client.icon on the desktop.
import QtQuick
import org.kde.kirigami as Kirigami

Kirigami.Icon {
    id: appIcon
    property var iconSource: null
    readonly property bool hasIcon: valid
    source: iconSource
    fallback: ""
    isMask: false
    smooth: true
}
