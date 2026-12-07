// SPDX-License-Identifier: AGPL-3.0-or-later
#include "boardcache.h"

#include <QDir>
#include <QFile>
#include <QJsonDocument>
#include <QRegularExpression>
#include <QJsonObject>
#include <QSaveFile>
#include <QStandardPaths>

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp::BoardCache {

QString directory()
{
    const QByteArray env = qgetenv("TAOS_PROJECTS_CACHE");
    if (!env.isEmpty())
        return QString::fromLocal8Bit(env);
    return QStandardPaths::writableLocation(QStandardPaths::CacheLocation) + u"/projects"_s;
}

static QString fileFor(const QString &key)
{
    QString safe = key;
    safe.replace(QRegularExpression(u"[^A-Za-z0-9_-]"_s), u"_"_s);
    return directory() + u'/' + safe + u".json"_s;
}

bool write(const QString &key, const QJsonArray &cards, double savedAt)
{
    QDir d(directory());
    if (!d.mkpath(u"."_s))
        return false;
    QFile::setPermissions(d.absolutePath(), QFileDevice::ReadOwner | QFileDevice::WriteOwner | QFileDevice::ExeOwner);
    QSaveFile f(fileFor(key));
    if (!f.open(QIODevice::WriteOnly))
        return false;
    f.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner);
    f.write(QJsonDocument(QJsonObject{{u"saved_at"_s, savedAt}, {u"cards"_s, cards}}).toJson(QJsonDocument::Compact));
    return f.commit();
}

bool read(const QString &key, QJsonArray *cards, double *savedAt)
{
    QFile f(fileFor(key));
    if (!f.open(QIODevice::ReadOnly))
        return false;
    const QJsonObject o = QJsonDocument::fromJson(f.readAll()).object();
    if (!o.contains(u"cards"_s))
        return false;
    *cards = o.value(u"cards"_s).toArray();
    *savedAt = o.value(u"saved_at"_s).toDouble();
    return true;
}

void clear()
{
    QDir d(directory());
    for (const QString &n : d.entryList({u"*.json"_s}, QDir::Files))
        QFile::remove(d.absoluteFilePath(n));
}

} // namespace Taos::ProjectsApp::BoardCache
