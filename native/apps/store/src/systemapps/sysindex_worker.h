// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Everything of SysIndex that touches the disk. Lives in SysIndex's thread, with one read-only connection.
#include "sysindex.h"

#include <QSqlDatabase>
#include <QVariant>

namespace Taos::Store {

class SysIndexWorker : public QObject {
    Q_OBJECT
public:
    explicit SysIndexWorker(std::shared_ptr<std::atomic<quint64>> newestSearch);
    ~SysIndexWorker() override;

    void setIndexPath(const QString &path);
    void scan(const QStringList &flatpakRoots, const QStringList &debianRoots);
    void search(quint64 number, const QString &text, const QString &category, int limit, int offset);
    void byId(quint64 number, const QString &id);
    void categories(quint64 number);

Q_SIGNALS:
    void scanned(const Taos::Store::ScanResult &result);
    void found(quint64 number, const QList<Taos::Store::SysApp> &apps);
    void appFound(quint64 number, const Taos::Store::SysApp &app);
    void categoriesFound(quint64 number, const QStringList &categories);

private:
    bool open();   // the index as it is on disk now; a new one replaces the file
    void close();
    QString meta(const QString &key);
    QList<SysApp> apps(const QString &where, const QVariantList &values);
    QList<qint64> ranked(const QString &text, const QString &category);

    const QString m_connection;
    const std::shared_ptr<std::atomic<quint64>> m_newestSearch;
    QString m_path;
    quint64 m_inode = 0;
    qint64 m_changed = 0;
};

} // namespace Taos::Store
