// SPDX-License-Identifier: AGPL-3.0-or-later
#include "systemmenu.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QSaveFile>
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

// Other apps read this file, so it is replaced in one step and never seen half written.
void SystemMenu::clearRecent() {
    if (m_deps.recentXbelPath.isEmpty()) return;
    QSaveFile f(m_deps.recentXbelPath);
    const QByteArray empty("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<xbel version=\"1.1\"/>\n");
    if (!f.open(QIODevice::WriteOnly) || f.write(empty) != empty.size() || !f.commit()) {
        fail(tr("Could not clear the recent items."));
        return;
    }
    m_recentItems.clear();
    emit changed();
}
