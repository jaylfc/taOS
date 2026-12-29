// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// New folder, Move to trash and Copy path for the Files tab of a project, with no UI in it.
// The page does not use it yet. It talks to the controller through Taos::Files with the project slug.
#include <QObject>
#include <QPointer>
#include <QVariantMap>

#include "taosqt/client.h"

namespace Taos::ProjectsApp {

class FilesEngine;

class FileActions : public QObject
{
    Q_OBJECT
    /// The FilesEngine of the page. Anything else counts as none.
    Q_PROPERTY(QObject *files READ files WRITE setFiles NOTIFY filesChanged)
    /// A new folder or a move to the trash is waiting for its answer.
    Q_PROPERTY(bool busy READ busy NOTIFY busyChanged)
    /// Why the last action did not happen; empty when there is nothing to say.
    Q_PROPERTY(QString errorText READ errorText NOTIFY errorTextChanged)
public:
    explicit FileActions(QObject *parent = nullptr);
    static void registerTypes();
    /// For tests: use this client instead of the default one.
    void setClient(Taos::Client *c) { m_client = c; }

    QObject *files() const;
    void setFiles(QObject *files);
    bool busy() const { return m_busy; }
    QString errorText() const { return m_error; }

    /// "" when the folder name can be used, else one plain sentence saying why not.
    Q_INVOKABLE QString nameProblem(const QString &name) const;
    Q_INVOKABLE void newFolder(const QString &name);
    /// `entry` is a row of the engine; its "path" and "name" are used.
    Q_INVOKABLE void moveToTrash(const QVariantMap &entry);
    Q_INVOKABLE void clearError();
    /// Puts `entry`'s "path" on the clipboard.
    Q_INVOKABLE void copyPath(const QVariantMap &entry);

Q_SIGNALS:
    void filesChanged();
    void busyChanged();
    void errorTextChanged();
    void folderMade(const QString &name);
    void trashed(const QString &name);

private:
    Taos::Client *client() const;
    void setBusy(bool on);
    void setError(const QString &text);
    /// The folder or project changed, or the engine went away: an answer still on its way is for the old page.
    void placeChanged();

    QPointer<Taos::Client> m_client;
    QPointer<FilesEngine> m_files;
    QString m_error;
    bool m_busy = false;
    int m_gen = 0;
};

} // namespace Taos::ProjectsApp
