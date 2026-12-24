// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once

#include <QObject>
#include <QString>

namespace Taos::ProjectsApp {

class FileActions : public QObject
{
    Q_OBJECT
public:
    explicit FileActions(QObject *parent = nullptr);

    Q_INVOKABLE void newFolder(const QString &name);
    Q_INVOKABLE void deleteFile(const QString &path);
    Q_INVOKABLE void refresh();

signals:
    void newFolderRequested(const QString &name);
    void fileDeleted(const QString &path);
    void refreshRequested();
};

} // namespace Taos::ProjectsApp