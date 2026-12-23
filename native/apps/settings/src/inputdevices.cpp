// SPDX-License-Identifier: AGPL-3.0-or-later
#include "inputdevices.h"

#include <linux/input-event-codes.h>

#include <algorithm>
#include <cctype>

#include <QFile>

#include "taosqt/qmlapp.h"

namespace TaosSettings {

namespace {

// The bitmap is hex words, most significant first, one unsigned long (64 bit) each, so the letter keys (all under
// 64) are in the last one. Every word has to be well formed.
bool hasLetters(const QByteArray &bitmap)
{
    const QList<QByteArray> words = bitmap.simplified().split(' ');
    for (const QByteArray &w : words)
        if (w.isEmpty() || w.size() > 16
            || !std::all_of(w.begin(), w.end(), [](char c) { return std::isxdigit(static_cast<unsigned char>(c)); }))
            return false;
    const quint64 low = words.last().toULongLong(nullptr, 16);
    constexpr int rows[][2] = {{KEY_Q, KEY_P}, {KEY_A, KEY_L}, {KEY_Z, KEY_M}};
    for (const auto &row : rows)
        for (int key = row[0]; key <= row[1]; ++key)
            if (!(low & (quint64(1) << key)))
                return false;
    return true;
}

} // namespace

bool hasTypingKeyboard(const QByteArray &devices)
{
    // one KEY line per device, so each device is judged by itself
    const QList<QByteArray> lines = devices.split('\n');
    return std::any_of(lines.begin(), lines.end(), [](const QByteArray &line) {
        return line.startsWith("B: KEY=") && hasLetters(line.mid(7));
    });
}

QByteArray readInputDevices(const QString &path)
{
    QFile f(path);
    return f.open(QIODevice::ReadOnly) ? f.readAll() : QByteArray();
}

bool keyboardShortcutsApply()
{
    if (!Taos::phoneChrome())
        return true;
    const QString path = qEnvironmentVariable("TAOS_INPUT_DEVICES", QStringLiteral("/proc/bus/input/devices"));
    return hasTypingKeyboard(readInputDevices(path));
}

} // namespace TaosSettings
