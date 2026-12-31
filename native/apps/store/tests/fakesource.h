// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include "systemapps/appsource.h"
#include <QHash>

namespace Taos::Store {

class FakeSource : public AppSource {
    Q_OBJECT
public:
    explicit FakeSource(QString key, QObject *parent = nullptr) : AppSource(parent), m_key(std::move(key)) {}

    QString key() const override { return m_key; }
    bool available() const override { return m_available; }
    QStringList installedIds() const override { return m_installed; }

    void prepare() override { Q_EMIT prepared(m_prepareOk, m_prepareError); }
    void details(const QString &id) override { Q_EMIT detailsReady(id, m_details.value(id)); }
    void install(const InstallRequest &r) override {
        m_lastInstall = r;
        if (!m_installOk) { Q_EMIT finished(r.id, false, m_installErrorKey, m_installErrorText); return; }
        m_installed.append(r.id);
        Q_EMIT progress(r.id, QStringLiteral("installing"), 1, 1);
        Q_EMIT finished(r.id, true, {}, {});
        Q_EMIT installedChanged();
    }
    void remove(const QString &id) override {
        m_lastRemove = id;
        m_installed.removeAll(id);
        Q_EMIT finished(id, m_removeOk, m_removeOk ? QString() : QStringLiteral("failed"), {});
        Q_EMIT installedChanged();
    }
    void cancel(const QString &id) override { Q_EMIT finished(id, false, QStringLiteral("cancelled"), {}); }
    void checkUpdates() override { Q_EMIT updatesReady(m_updates); }
    void update(const QString &id) override { Q_EMIT finished(id, m_updateOk, m_updateOk ? QString() : QStringLiteral("failed"), {}); }
    void dataSize(const QString &id) override { Q_EMIT dataSizeReady(id, m_dataSizes.value(id, -1)); }
    void dataToBin(const QString &id) override { Q_EMIT finished(id, true, {}, {}); }
    void unusedShared() override { Q_EMIT unusedSharedReady(m_unusedShared); }
    void freeUnusedShared() override { Q_EMIT unusedSharedReady(0); }

    // test controls
    QString m_key;
    bool m_available = true;
    bool m_prepareOk = true;
    QString m_prepareError;
    bool m_installOk = true;
    QString m_installErrorKey, m_installErrorText;
    bool m_removeOk = true;
    bool m_updateOk = true;
    qint64 m_unusedShared = -1;
    QStringList m_installed;
    QList<AppUpdate> m_updates;
    QHash<QString, AppVersion> m_details;
    QHash<QString, qint64> m_dataSizes;
    InstallRequest m_lastInstall;
    QString m_lastRemove;
};

} // namespace Taos::Store
