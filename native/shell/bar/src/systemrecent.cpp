// SPDX-License-Identifier: AGPL-3.0-or-later
#include "systemmenu.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QUrl>
#include <QXmlStreamReader>
#include <algorithm>

void SystemMenu::loadRecentItems() {
    m_recentItems.clear();
    if (m_deps.recentXbelPath.isEmpty() || !m_hasXdgOpen) return;
    QFile f(m_deps.recentXbelPath);
    if (!f.open(QIODevice::ReadOnly)) return;

    struct Entry {
        QString title;
        QString subtitle;
        QString target;
        QString modified;
    };
    QList<Entry> entries;
    QXmlStreamReader xml(&f);
    while (!xml.atEnd()) {
        if (xml.readNext() == QXmlStreamReader::StartElement && xml.name() == QLatin1String("bookmark")) {
            const QString href = xml.attributes().value(QLatin1String("href")).toString();
            const QString mod = xml.attributes().value(QLatin1String("modified")).toString();
            QString title;
            while (!xml.atEnd()) {
                const auto tok = xml.readNext();
                if (tok == QXmlStreamReader::EndElement && xml.name() == QLatin1String("bookmark")) break;
                if (tok == QXmlStreamReader::StartElement && xml.name() == QLatin1String("title"))
                    title = xml.readElementText().trimmed();
            }
            if (href.isEmpty()) continue;
            const QUrl url(href);
            const QString local = url.isLocalFile() ? url.toLocalFile() : href;
            if (title.isEmpty()) title = QFileInfo(local).fileName();
            if (title.isEmpty()) title = local;
            entries.append({title, QFileInfo(local).dir().dirName(), local, mod});
        }
    }
    std::sort(entries.begin(), entries.end(), [](const Entry &a, const Entry &b) {
        return a.modified > b.modified;
    });
    const int limit = qMin(8, int(entries.size()));
    for (int i = 0; i < limit; ++i) {
        m_recentItems.append(QVariantMap{
            {QStringLiteral("title"), entries[i].title},
            {QStringLiteral("subtitle"), entries[i].subtitle},
            {QStringLiteral("target"), entries[i].target},
        });
    }
}

void SystemMenu::clearRecent() {
    if (!m_deps.recentXbelPath.isEmpty()) {
        QFile f(m_deps.recentXbelPath);
        if (f.open(QIODevice::WriteOnly | QIODevice::Truncate)) {
            f.write("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<xbel version=\"1.1\"/>\n");
            f.close();
        }
    }
    m_recentItems.clear();
    emit changed();
}
