// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// What the desktop entry of an application says about it: its name, and its own "about" and "settings"
// actions when it declares them.
#include <QString>
#include <QStringList>

struct AppInfo {
    QString name;          // never empty when appId is not
    QString file;          // the desktop entry, empty when there is none
    QString aboutExec;     // Exec line of an "about" action, else empty
    QString settingsExec;  // Exec line of a "settings" or "preferences" action, else empty
};

namespace appinfo {
// Looks in the XDG data directories. appId is untrusted: anything with a path in it is never opened.
AppInfo lookup(const QString &appId, const QString &resClass);
// Text from an application as plain, short, one line text.
QString plain(const QString &s, int max = 64);
}  // namespace appinfo
