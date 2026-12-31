// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The Store's search index of all Flathub and Debian programs. Lives on the main thread and never waits: a worker
// thread touches the disk, the index itself is built by the program taos-store-index.
#include "appsource.h"
#include "cataloguefiles.h"

#include <QDateTime>
#include <QObject>
#include <QProcess>
#include <QThread>

#include <atomic>
#include <memory>

namespace Taos::Store {

struct ScanResult {
    CatalogueFiles files;
    QByteArray fingerprint;       // of the files on disk now
    QByteArray indexFingerprint;  // of the files the index was built from
    bool readable = false;
    int broken = 0;
};

class SysIndexWorker;

class SysIndex : public QObject {
    Q_OBJECT
public:
    enum State { Building, Ready, Missing };
    Q_ENUM(State)

    explicit SysIndex(QObject *parent = nullptr);
    ~SysIndex() override;

    void setIndexPath(const QString &path);
    // Not called: the places where Flatpak and apt keep their catalogues.
    void setRoots(const QStringList &flatpak, const QStringList &debian);
    void setIndexer(const QString &path) { m_indexer = path; }
    void setSameAppMap(const QString &path) { m_sameApp = path; }
    void setOwnIdMap(const QString &path) { m_ownIds = path; }

    State state(const QString &source) const;    // "flathub" or "debian"
    bool usable() const { return m_usable; }     // there is an index to search in, perhaps an older one
    int broken() const { return m_broken; }      // entries of the catalogues that could not be read

    // Each call gets one answer with the number it returned, except a search that a newer search has overtaken.
    quint64 search(const QString &text, const QString &category, int limit, int offset);
    quint64 byId(const QString &id);
    quint64 categories();

    // Looks at the catalogues and builds the index again when they changed.
    void refresh() { scan(true); }

Q_SIGNALS:
    void stateChanged();
    void found(quint64 number, const QList<Taos::Store::SysApp> &apps);
    void appFound(quint64 number, const Taos::Store::SysApp &app);
    void categoriesFound(quint64 number, const QStringList &categories);

private:
    void scan(bool asked);
    void onScanned(const ScanResult &result);
    bool mayBuild(const QByteArray &fingerprint);
    void build(const CatalogueFiles &files);
    void buildEnded();

    // before m_worker, which gets a share of it
    std::shared_ptr<std::atomic<quint64>> m_newestSearch = std::make_shared<std::atomic<quint64>>(0);
    QThread m_thread;
    SysIndexWorker *m_worker = nullptr;  // lives in m_thread
    QProcess *m_builder = nullptr;       // set while a build runs

    QString m_indexPath, m_indexer, m_sameApp, m_ownIds;
    QStringList m_flatpakRoots, m_debianRoots;
    bool m_rootsSet = false;

    State m_flathub = Missing, m_debian = Missing;
    bool m_usable = false;
    int m_broken = 0;

    bool m_scanning = false, m_again = false, m_againAsked = false;
    // One state of the catalogues is built once. Again only when the person asks or after ten minutes.
    bool m_asked = false;
    QByteArray m_tried;
    QDateTime m_triedAt, m_askedAt;
    quint64 m_number = 0;
};

} // namespace Taos::Store
