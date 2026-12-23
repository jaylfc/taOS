// SPDX-License-Identifier: AGPL-3.0-or-later
// Stub: behaves as Settings did before there was any question about a keyboard, so that the tests build and fail for
// what is missing. The parser follows.
#include "inputdevices.h"

namespace TaosSettings {

bool hasTypingKeyboard(const QByteArray &) { return true; }

QByteArray readInputDevices(const QString &) { return {}; }

bool keyboardShortcutsApply() { return true; }

} // namespace TaosSettings
