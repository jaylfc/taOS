// SPDX-License-Identifier: GPL-3.0-or-later
// Moonlight sends Windows virtual key codes. A US layout on the host is assumed for signs.
#pragma once
#include <QChar>
#include <Qt>
namespace keys {
constexpr int Shift = 0xA0, Ctrl = 0xA2, Alt = 0xA4;
inline int fromQt(int k) {
    if ((k >= Qt::Key_A && k <= Qt::Key_Z) || (k >= Qt::Key_0 && k <= Qt::Key_9)) return k;
    if (k >= Qt::Key_F1 && k <= Qt::Key_F12) return 0x70 + (k - Qt::Key_F1);
    switch (k) {
    case Qt::Key_Backspace: return 0x08;
    case Qt::Key_Tab: case Qt::Key_Backtab: return 0x09;
    case Qt::Key_Return: case Qt::Key_Enter: return 0x0D;
    case Qt::Key_Escape: return 0x1B;
    case Qt::Key_Space: return 0x20;
    case Qt::Key_PageUp: return 0x21;
    case Qt::Key_PageDown: return 0x22;
    case Qt::Key_End: return 0x23;
    case Qt::Key_Home: return 0x24;
    case Qt::Key_Left: return 0x25;
    case Qt::Key_Up: return 0x26;
    case Qt::Key_Right: return 0x27;
    case Qt::Key_Down: return 0x28;
    case Qt::Key_Insert: return 0x2D;
    case Qt::Key_Delete: return 0x2E;
    case Qt::Key_Shift: return Shift;
    case Qt::Key_Control: return Ctrl;
    case Qt::Key_Alt: return Alt;
    case Qt::Key_Meta: return 0x5B;
    case Qt::Key_CapsLock: return 0x14;
    default: return 0;
    }
}
// Signs and letters. *shift: needs Shift. 0: not on the layout, send it as text.
inline int fromChar(QChar c, bool *shift) {
    const ushort u = c.unicode();
    *shift = false;
    if (u >= 'a' && u <= 'z') return u - 32;
    if (u >= 'A' && u <= 'Z') { *shift = true; return u; }
    if (u >= '0' && u <= '9') return u;
    if (u == ' ') return 0x20;
    if (u == '\n' || u == '\r') return 0x0D;
    if (u == '\t') return 0x09;
    static const char plain[] = ";=,-./`[\\]'", shifted[] = ":+<_>?~{|}\"", digits[] = ")!@#$%^&*(";
    static const unsigned char vk[] = {0xBA, 0xBB, 0xBC, 0xBD, 0xBE, 0xBF, 0xC0, 0xDB, 0xDC, 0xDD, 0xDE};
    for (int i = 0; i < 11; ++i) {
        if (u == ushort(plain[i])) return vk[i];
        if (u == ushort(shifted[i])) { *shift = true; return vk[i]; }
    }
    for (int i = 0; i < 10; ++i)
        if (u == ushort(digits[i])) { *shift = true; return '0' + i; }
    return 0;
}
}  // namespace keys
