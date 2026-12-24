// SPDX-License-Identifier: AGPL-3.0-or-later
#include "fileactions.h"

#include "taosqt/api.h"

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

FileActions::FileActions(QObject *parent)
    : QObject(parent)
{
}

void FileActions::newFolder(const QString &name)
{
    emit newFolderRequested(name);
}

void FileActions::deleteFile(const QString &path)
{
    emit fileDeleted(path);
}

void FileActions::refresh()
{
    emit refreshRequested();
}

} // namespace Taos::ProjectsApp