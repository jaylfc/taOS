// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Brings the catalogues to this computer: Flathub's through the person's own Flatpak folder (no administrator),
// at most once a day. Debian's comes with apt's own refresh; here it is only looked for. Never blocks the Store.
#include <QObject>
#include <QProcess>
#include <QTimer>

namespace Taos::Store {

class StoreCatalogues : public QObject {
    Q_OBJECT
public:
    explicit StoreCatalogues(QObject *parent = nullptr);
    ~StoreCatalogues() override;

    void setFlatpakRoots(const QStringList &roots) { m_flatpakRoots = roots; }
    void setDebianRoots(const QStringList &roots) { m_debianRoots = roots; }
    void setStampPath(const QString &path) { m_stampPath = path; }   // its date = the last full success
    void setFirstRetry(int ms) { m_firstRetryMs = m_retryMs = ms; }

    void prepare();
    void retry();   // the person asked: now, whatever the day's refresh or the waiting time says
    bool busy() const { return m_flatpak; }
    bool retryPlanned() const { return m_retryTimer.isActive(); }

Q_SIGNALS:
    void stateChanged(const QString &source, const QString &state);   // building | missing | ready
    void finished();

private:
    void start();
    void run(const QStringList &args);
    void stepEnded(bool ok);
    void end();
    bool refreshedToday() const;
    void tell(const QString &source);

    QStringList m_flatpakRoots, m_debianRoots;
    QString m_stampPath;
    QProcess *m_flatpak = nullptr;   // set while a step runs
    QList<QStringList> m_steps;
    QTimer m_retryTimer;
    int m_firstRetryMs = 30000;
    int m_retryMs = 30000;
};

} // namespace Taos::Store
