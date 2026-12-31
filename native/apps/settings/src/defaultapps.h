// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QFileSystemWatcher>
#include <QObject>
#include <QTimer>
#include <QVariantList>

namespace TaosSettings {

// Settings > Default apps: which app opens web pages, mail, folders, text, pictures, PDF files, videos and music.
// It reads what the desktop itself asks when it opens a file (MimeApps) and writes the person's own mimeapps.list,
// so every program follows the choice. Folders come from the XDG variables.
class DefaultApps : public QObject {
    Q_OBJECT
    // One map per row: id, currentId, currentName ("" when nothing opens it), mixed (types this app could open too
    // go to another one), choices ([{id, name}] by name: installed apps that name the row's main type themselves).
    Q_PROPERTY(QVariantList rows READ rows NOTIFY changed)
    Q_PROPERTY(QString errorText READ errorText NOTIFY changed)
public:
    explicit DefaultApps(bool watch = true, QObject *parent = nullptr);
    QVariantList rows() const { return m_rows; }
    QString errorText() const { return m_error; }
    // Opens every type of the row that the app names itself with `appId` ("x.desktop"). False: not saved, said in errorText.
    Q_INVOKABLE bool choose(const QString &rowId, const QString &appId);
    Q_INVOKABLE void openStore();
    Q_INVOKABLE void reload();
    // `text`, a mimeapps.list, with `app` as the first choice of `types`; nothing else changes. `onlyListed`: only
    // types that [Default Applications] has a line for already.
    static QByteArray withDefault(const QByteArray &text, const QByteArrayList &types, const QByteArray &app, bool onlyListed);
signals:
    void changed();
private:
    void rewatch();
    QVariantList m_rows;
    QString m_error;
    QFileSystemWatcher m_watcher;
    QTimer m_quiet;
};

}  // namespace TaosSettings
