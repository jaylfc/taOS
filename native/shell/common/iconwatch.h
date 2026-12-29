// SPDX-License-Identifier: AGPL-3.0-or-later
// Icons of an app installed or updated while a shell part runs, without a restart. One per process.
//
// Three layers remember an icon (or that there was none), and each has to be told:
//  - Qt's icon loader keeps the theme folders and their icon-theme.cache for the life of the process; setting the
//    search paths again (even to the same list) is what drops them (QIconLoader::setThemeSearchPath);
//  - QML keeps a picture per URL, so every image:// icon URL carries revision();
//  - a part with a cache of its own drops it on changed().
// Driven by folder notifications only, never a timer poll. A folder is reloaded when its time moved or the names in it
// changed: two files can arrive in the same clock step, so the time alone is not enough.
#pragma once

#include <QFileSystemWatcher>
#include <QObject>
#include <QStringList>
#include <QTimer>

namespace taos {

class IconWatch : public QObject {
    Q_OBJECT
public:
    // appDirs: application folders beyond the XDG ones.
    explicit IconWatch(const QStringList &appDirs = {}, QObject *parent = nullptr);
    static int revision();                              // 0 until something changed
    static QString url(const QString &imageUrl);        // the URL with the revision on it
    static QString plainId(const QString &providerId);  // the id a provider got, without the revision
signals:
    void changed();
private:
    QStringList folders() const;   // every folder an icon or an entry can arrive in, existing or not
    QString stamp() const;         // existing folders, their time, and the names inside
    void rewatch();
    void check();
    QStringList m_appDirs;
    QString m_stamp;
    QFileSystemWatcher m_watch;
    QTimer m_settle;
};

}  // namespace taos
