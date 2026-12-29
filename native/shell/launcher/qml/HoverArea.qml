// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Launcher

// The mouse area of everything that reacts to hover. Hover counts only once the pointer has really moved
// (Launcher.pointer, src/pointergate.h): use `pointAt` to move a selection and `lit` for the hover colour.
MouseArea {
    hoverEnabled: true
    readonly property bool pointed: containsMouse && Launcher.pointer.active
    readonly property bool lit: pointed || pressed
    signal pointAt()
    onPointedChanged: if (pointed) pointAt()
    onPositionChanged: if (pointed) pointAt()
}
