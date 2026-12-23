// SPDX-License-Identifier: AGPL-3.0-or-later
#include "desktopcreds.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonObject>

#include <unistd.h>

using namespace Qt::StringLiterals;

namespace Taos::Shell {

Credentials readCredentials(const QString &runtimeDir)
{
    Credentials c;
    if (runtimeDir.isEmpty())
        return c;
    const QString path = QDir(runtimeDir).filePath(u"taos/session"_s);
    const QFileInfo fi(path);
    if (!fi.exists() || !fi.isFile() || fi.isSymLink())
        return c;
    // Never trust a file someone else owns or can read (same rule as the apps).
    if (fi.ownerId() != ::getuid() || (fi.permissions() & (QFileDevice::ReadGroup | QFileDevice::WriteGroup | QFileDevice::ExeGroup
                                                          | QFileDevice::ReadOther | QFileDevice::WriteOther | QFileDevice::ExeOther)))
        return c;
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly))
        return c;
    const QJsonObject o = QJsonDocument::fromJson(f.readAll()).object();
    c.baseUrl = o.value(u"base_url"_s).toString();
    c.userAgent = o.value(u"user_agent"_s).toString();
    c.session = o.value(u"session"_s).toString();
    c.csrf = o.value(u"csrf"_s).toString();
    return c;
}

} // namespace Taos::Shell
