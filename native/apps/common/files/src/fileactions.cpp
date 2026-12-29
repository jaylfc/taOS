// SPDX-License-Identifier: AGPL-3.0-or-later
#include "fileactions.h"

#include <QClipboard>
#include <QCoreApplication>
#include <QGuiApplication>
#include <QtQml/qqml.h>

#include "filesengine.h"
#include "taosqt/api.h"

using namespace Qt::StringLiterals;

namespace Taos::ProjectsApp {

FileActions::FileActions(QObject *parent) : QObject(parent) {}

void FileActions::registerTypes()
{
    qmlRegisterType<FileActions>("Taos.Projects", 1, 0, "FileActions");
}

Taos::Client *FileActions::client() const { return m_client ? m_client.data() : Taos::defaultClient(); }

QObject *FileActions::files() const { return m_files.data(); }

void FileActions::setFiles(QObject *files)
{
    FilesEngine *engine = qobject_cast<FilesEngine *>(files);
    if (engine == m_files)
        return;
    if (m_files)
        m_files->disconnect(this);
    m_files = engine;
    if (m_files) {
        connect(m_files, &FilesEngine::slugChanged, this, &FileActions::placeChanged);
        connect(m_files, &FilesEngine::pathChanged, this, &FileActions::placeChanged);
        connect(m_files, &QObject::destroyed, this, &FileActions::placeChanged);
    }
    placeChanged();
    Q_EMIT filesChanged();
}

void FileActions::setBusy(bool on)
{
    if (m_busy == on)
        return;
    m_busy = on;
    Q_EMIT busyChanged();
}

void FileActions::setError(const QString &text)
{
    if (m_error == text)
        return;
    m_error = text;
    Q_EMIT errorTextChanged();
}

void FileActions::placeChanged()
{
    ++m_gen;
    setBusy(false);
}

QString FileActions::nameProblem(const QString &name) const
{
    const QString n = name.trimmed();
    if (n.isEmpty())
        return u"Type a name for the folder."_s;
    if (n == u"."_s || n == u".."_s || n.contains(u'/') || n.contains(QChar(u'\0')))
        return u"A folder name can't be . or .. or have a / in it."_s;
    if (n.toUtf8().size() > 255)
        return u"That name is too long."_s;
    if (m_files && m_files->names().contains(n))
        return u"There is already something called \"%1\" here."_s.arg(n);
    return {};
}

void FileActions::newFolder(const QString &name)
{
    if (!m_files || m_busy || !client())
        return;
    const QString problem = nameProblem(name);
    if (!problem.isEmpty()) {
        setError(problem);
        return;
    }
    const QString n = name.trimmed();
    const QString folder = m_files->path();
    setBusy(true);
    const int gen = m_gen;
    Taos::Files(client())
        .mkdir(u"project:"_s + m_files->slug(), folder.isEmpty() ? n : folder + u'/' + n)
        ->then(this, [this, gen, n](const Taos::Result &r) {
            if (gen != m_gen)
                return;
            setBusy(false);
            if (!r.ok()) {
                setError(r.error.userMessage());
                return;
            }
            setError({});
            if (m_files)
                m_files->refresh();
            Q_EMIT folderMade(n);
        });
}

void FileActions::moveToTrash(const QVariantMap &entry)
{
    if (!m_files || m_busy || !client())
        return;
    const QString path = entry.value(u"path"_s).toString();
    if (path.isEmpty())
        return;   // an empty path would mean the whole folder
    const QString name = entry.value(u"name"_s).toString();
    setBusy(true);
    const int gen = m_gen;
    Taos::Files(client())
        .trash(u"project:"_s + m_files->slug(), path)
        ->then(this, [this, gen, name](const Taos::Result &r) {
            if (gen != m_gen)
                return;
            setBusy(false);
            if (!r.ok()) {
                setError(r.error.userMessage());
                return;
            }
            setError({});
            if (m_files)
                m_files->refresh();
            Q_EMIT trashed(name);
        });
}

void FileActions::clearError()
{
    if (m_files)
        setError({});
}

void FileActions::copyPath(const QVariantMap &entry)
{
    if (!m_files)
        return;
    if (QClipboard *clipboard = QGuiApplication::clipboard())
        clipboard->setText(entry.value(u"path"_s).toString());
}

} // namespace Taos::ProjectsApp

namespace {
void registerFileActionsTypes() { Taos::ProjectsApp::FileActions::registerTypes(); }
}
Q_COREAPP_STARTUP_FUNCTION(registerFileActionsTypes)
