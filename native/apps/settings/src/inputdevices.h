// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QByteArray>
#include <QString>

namespace TaosSettings {

// Is a keyboard one can type on attached? `devices` is the text of /proc/bus/input/devices. A phone's power and
// volume keys and its headset jack are "keyboards" to the kernel too, so only a device whose KEY bitmap has every
// letter key counts. Anything missing or malformed is no keyboard.
bool hasTypingKeyboard(const QByteArray &devices);

// The text of `path`, empty when it cannot be read.
QByteArray readInputDevices(const QString &path);

// Whether keyboard shortcuts mean something here: always, except on a phone (Taos::phoneChrome) with no typing
// keyboard. Reads the devices at each call (TAOS_INPUT_DEVICES, else /proc/bus/input/devices), so one connected
// while Settings is open counts the next time.
bool keyboardShortcutsApply();

} // namespace TaosSettings
