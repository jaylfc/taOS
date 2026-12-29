// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The folder of any place in the Files app. It is the shared folder engine (Taos::FileParts::FilesEngine),
// so the shared list and breadcrumb show it, with more places:
//   here:/absolute/folder   this computer, read directly (works without the controller)
//   workspace, agent:<name>, project:<slug>   the shared engine's own places
//   photos, shared:<name>   the controller's Pictures and a shared folder (no watch, no count)
// state stays what the shared list knows (loading | ready | refused | error); `reason` says which case it is.
#include <QStringList>
#include <QTimer>
#include <functional>

#include "dirwatch.h"
#include "fileactions.h"
#include "filesengine.h"
#include "localfiles.h"

namespace Taos::FilesApp {

class PlaceFolder : public FileParts::FilesEngine
{
    Q_OBJECT
    /// "" | empty | offline | signedout | refused | missing | error
    Q_PROPERTY(QString reason READ reason NOTIFY reasonChanged)
    /// What this place can do: list, watch, newFolder, rename, copy, bin.
    Q_PROPERTY(QStringList can READ can NOTIFY locationChanged)
    /// An action is running; a second one is not started.
    Q_PROPERTY(bool busy READ busy NOTIFY busyChanged)
    /// Why the last action did not happen; "" when it did.
    Q_PROPERTY(QString actionError READ actionError NOTIFY actionErrorChanged)
public:
    explicit PlaceFolder(QObject *parent = nullptr);
    void setClient(Taos::Client *c);
    static QStringList capabilities(const QString &location);
    QStringList can() const { return capabilities(m_location); }
    QString reason() const { return m_reason; }
    bool busy() const { return m_busy || m_actions.busy(); }
    QString actionError() const { return m_actionError; }
    /// For tests: read this computer's folders through `scan` (to hold one back).
    void setScanner(std::function<Listing(const QString &)> scan) { m_scan = std::move(scan); }

    // Each returns true when the action was started; a refusal sends and changes nothing and says why in
    // actionError. `actionDone` follows every started action. Names are those of the folder shown.
    Q_INVOKABLE bool newFolder(const QString &name);
    Q_INVOKABLE bool rename(const QString &name, const QString &newName);
    /// Copy `name` to the folder `toDir` (relative to the place, "" its root) under `newName` (or its own).
    Q_INVOKABLE bool copy(const QString &name, const QString &toDir, const QString &newName = {});
    Q_INVOKABLE bool moveToBin(const QString &name);

Q_SIGNALS:
    void reasonChanged();
    void busyChanged();
    void actionErrorChanged();
    void actionDone(bool ok);

protected:
    void setState(const QString &s, const QString &err = {}) override;
    void load() override;
    void list() override;
    void watch() override;
    void unwatch() override;
    void fetchStats() override;

private:
    bool local() const;
    QString localDir(const QString &relative) const;
    bool allowed(const QString &what);
    bool has(const QString &name) const;
    void setReason(const QString &reason);
    void fail(const QString &reason, const QString &state, const QString &text);
    void setBusy(bool on);
    void setActionError(const QString &text);
    bool finish(bool ok, const QString &error = {});
    void scan();
    struct Read {
        Listing listing;
        QJsonArray entries, ordered;
        QString key;
        bool ascending;
    };
    void scanned(int gen, const Read &result);
    void send(const QString &route, const QJsonObject &body);

    FileParts::FileActions m_actions;
    DirWatch m_dirWatch;
    QTimer m_settle; ///< gathers a burst of changes into one reading
    std::function<Listing(const QString &)> m_scan = scanFolder;
    QString m_reason, m_nextReason, m_actionError;
    bool m_busy = false, m_scanning = false, m_again = false;
    int m_scanGen = 0;
};

} // namespace Taos::FilesApp
