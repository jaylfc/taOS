// SPDX-License-Identifier: AGPL-3.0-or-later
// The Updates dot. `taos-desktop-update check` uses the network, so it runs at most every few hours and its
// answer is kept (also across a bar restart); `status` is local and drops the dot once the offer is installed.
#include "systemmenu.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSaveFile>

namespace {
constexpr qint64 kCheckEveryMs = 4 * 60 * 60 * 1000;

void writeCache(const QString &path, qint64 checkedAt, qint64 offerBuild) {
    if (path.isEmpty()) return;
    QDir().mkpath(QFileInfo(path).absolutePath());
    QSaveFile f(path);
    if (!f.open(QIODevice::WriteOnly)) return;
    f.write(QJsonDocument(QJsonObject{{QStringLiteral("checked_at"), checkedAt},
                                      {QStringLiteral("offer_build"), offerBuild}}).toJson());
    if (!f.commit()) qWarning("taos-bar: could not keep the update check in %s", qPrintable(path));
}
}

void SystemMenu::refreshUpdates() {
    if (m_updater.isEmpty() || !m_deps.runCommand || !m_deps.now) {
        m_updateAvailable = false;
        return;
    }
    const auto show = [this] {
        const bool next = m_offerBuild > 0 && m_offerBuild > m_installedBuild;
        if (next == m_updateAvailable) return;
        m_updateAvailable = next;
        emit changed();
    };
    if (!m_updateCacheRead) {
        m_updateCacheRead = true;
        QFile f(m_deps.updateCachePath);
        if (f.open(QIODevice::ReadOnly)) {
            const QJsonObject o = QJsonDocument::fromJson(f.readAll()).object();
            m_checkedAt = o.value(QStringLiteral("checked_at")).toInteger();
            m_offerBuild = o.value(QStringLiteral("offer_build")).toInteger();
        }
    }
    const qint64 now = m_deps.now();
    if (!m_checking && (m_checkedAt <= 0 || now < m_checkedAt || now - m_checkedAt >= kCheckEveryMs)) {
        m_checking = true;
        m_checkedAt = now;
        m_deps.runCommand(m_updater, {QStringLiteral("check")}, [this, show](int code, const QByteArray &out) {
            m_checking = false;
            const QJsonObject o = QJsonDocument::fromJson(out).object();
            const QString state = code == 0 ? o.value(QStringLiteral("state")).toString() : QString();
            // Offline, unverified or an error says nothing new: what was known stays.
            if (state == QLatin1String("available"))
                m_offerBuild = o.value(QStringLiteral("offer")).toObject().value(QStringLiteral("build")).toInteger();
            else if (state == QLatin1String("up-to-date"))
                m_offerBuild = 0;
            writeCache(m_deps.updateCachePath, m_checkedAt, m_offerBuild);
            show();
        });
    }
    m_deps.runCommand(m_updater, {QStringLiteral("status")}, [this, show](int code, const QByteArray &out) {
        if (code == 0) m_installedBuild = QJsonDocument::fromJson(out).object().value(QStringLiteral("build")).toInteger();
        show();
    });
    show();
}
