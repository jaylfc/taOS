// SPDX-License-Identifier: AGPL-3.0-or-later
#include "config.h"

#include <QDir>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>

namespace {
// A web address counts only when it starts with https:// or http:// and holds {query} exactly once.
bool validWebUrl(const QJsonValue &v) {
    if (!v.isString()) return false;
    const QString u = v.toString();
    if (!u.startsWith(QLatin1String("https://")) && !u.startsWith(QLatin1String("http://"))) return false;
    return u.count(QLatin1String("{query}")) == 1;
}
}  // namespace

namespace taos::search {

QString LauncherConfig::defaultPath() {
    QString base = qEnvironmentVariable("XDG_CONFIG_HOME");
    if (base.isEmpty()) base = QDir::homePath() + QStringLiteral("/.config");
    return base + QStringLiteral("/taos/launcher.json");
}

void LauncherConfig::load() {
    bool open = false;
    QStringList ask;
    QString web = QStringLiteral("https://duckduckgo.com/?q={query}");
    QHash<QString, taos::search::WebWord> words{
        { QStringLiteral("w"), { QStringLiteral("Wikipedia"), QStringLiteral("https://en.wikipedia.org/w/index.php?search={query}") } },
        { QStringLiteral("yt"), { QStringLiteral("YouTube"), QStringLiteral("https://www.youtube.com/results?search_query={query}") } },
        { QStringLiteral("gh"), { QStringLiteral("GitHub"), QStringLiteral("https://github.com/search?q={query}") } },
        { QStringLiteral("maps"), { QStringLiteral("OpenStreetMap"), QStringLiteral("https://www.openstreetmap.org/search?query={query}") } },
    };
    QFile f(m_path);
    if (f.open(QIODevice::ReadOnly)) {
        const QJsonDocument d = QJsonDocument::fromJson(f.read(256 * 1024));
        if (d.isObject()) {
            const QJsonObject o = d.object();
            open = o.value(QStringLiteral("mentionAction")).toString() == QLatin1String("send_and_open");
            for (const QJsonValue &v : o.value(QStringLiteral("askCommand")).toArray()) if (v.isString()) ask << v.toString();
            if (validWebUrl(o.value(QStringLiteral("webSearch")))) web = o.value(QStringLiteral("webSearch")).toString();
            const QJsonObject own = o.value(QStringLiteral("webWords")).toObject();
            for (auto it = own.constBegin(); it != own.constEnd(); ++it) {
                const QJsonObject w = it.value().toObject();
                const QString name = w.value(QStringLiteral("name")).toString().trimmed();
                const QString word = it.key().trimmed().toLower();
                if (word.isEmpty() || word.contains(QLatin1Char(' ')) || name.isEmpty() || !validWebUrl(w.value(QStringLiteral("url")))) continue;   // malformed: ignored
                words.insert(word, { name, w.value(QStringLiteral("url")).toString() });
            }
        }
    }
    QMutexLocker l(&m_mu);
    m_sendAndOpen = open;
    m_ask = ask;
    m_web = web;
    m_words = words;
}

}  // namespace taos::search
