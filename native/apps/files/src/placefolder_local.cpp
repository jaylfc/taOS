// SPDX-License-Identifier: AGPL-3.0-or-later
// This computer: folders are read off the GUI thread, and the changes a person makes, here and on the
// controller's places.
#include <QCoreApplication>
#include <QJsonObject>
#include <QThreadPool>
#include <QUrl>

#include "filerows.h"
#include "placefolder.h"
#include "placesources.h"

using namespace Qt::StringLiterals;

namespace Taos::FilesApp {

namespace {
/// Runs `work` on another thread and hands its result to `then` on the GUI thread, if `who` still lives.
template<typename Work, typename Then>
void inBackground(QObject *who, Work work, Then then)
{
    QThreadPool::globalInstance()->start([guard = QPointer<QObject>(who), work, then] {
        auto result = work();
        QMetaObject::invokeMethod(qApp, [guard, then, result] {
            if (guard)
                then(result);
        }, Qt::QueuedConnection);
    });
}

QString relative(const QString &folder, const QString &name) { return folder.isEmpty() ? name : folder + u'/' + name; }
} // namespace

QString PlaceFolder::localDir(const QString &folder) const
{
    const QString root = m_location.mid(5);
    return folder.isEmpty() ? root : root + u'/' + folder;
}

/// Reads the folder shown. One reading per folder at a time: a change during it asks for one more.
void PlaceFolder::scan()
{
    if (!m_active || !local())
        return;
    if (m_scanning && m_scanGen == m_gen) {
        m_again = true;
        return;
    }
    m_scanning = true;
    m_again = false;
    m_scanGen = m_gen;
    // read, made into rows and sorted over there: with very many names that takes long enough to be felt
    inBackground(this,
                 [read = m_scan, dir = localDir(m_path), folder = m_path, key = m_sortKey, up = m_ascending] {
                     Read out{read(dir), {}, {}, key, up};
                     out.entries = FileParts::Rows::build(out.listing.rows, folder);
                     out.ordered = FileParts::Rows::sorted(out.entries, key, up);
                     return out;
                 },
                 [this, gen = m_gen](const Read &result) { scanned(gen, result); });
}

void PlaceFolder::scanned(int gen, const Read &result)
{
    const Listing &listing = result.listing;
    if (gen != m_gen)
        return; // an earlier folder's answer
    m_scanning = false;
    if (!m_active)
        return;
    switch (listing.status) {
    case Listing::Ok:
        // the order may have been changed while it was read
        adopt(result.entries, result.key == m_sortKey && result.ascending == m_ascending ? &result.ordered : nullptr);
        break;
    case Listing::Denied:
        unwatch();
        fail(u"refused"_s, u"refused"_s, u"You do not have permission to open this folder."_s);
        return;
    case Listing::Gone:
        if (m_path.isEmpty())
            fail(u"missing"_s, u"error"_s, u"This folder is not there any more."_s);
        else
            vanished();
        return;
    case Listing::Failed:
        fail(u"error"_s, u"error"_s, u"This folder could not be read."_s);
        return;
    }
    if (m_again) {
        m_again = false;
        m_settle.start();
    }
}

void PlaceFolder::setBusy(bool on)
{
    if (on == m_busy)
        return;
    m_busy = on;
    Q_EMIT busyChanged();
}

void PlaceFolder::setActionError(const QString &text)
{
    if (text == m_actionError)
        return;
    m_actionError = text;
    Q_EMIT actionErrorChanged();
}

bool PlaceFolder::has(const QString &name) const
{
    for (const QJsonValue &v : m_entries)
        if (v.toObject().value(u"name"_s).toString() == name)
            return true;
    return false;
}

/// Whether `what` may start now; says why not.
bool PlaceFolder::allowed(const QString &what)
{
    QString why;
    if (!can().contains(what))
        why = u"That cannot be done in this place."_s;
    else if (busy())
        why = u"The last change is still going on."_s;
    else if (m_state != "ready"_L1)
        why = u"This folder is not open."_s;
    setActionError(why);
    return why.isEmpty();
}

bool PlaceFolder::finish(bool ok, const QString &error)
{
    setActionError(ok ? QString() : error);
    if (ok && m_active)
        list();
    Q_EMIT actionDone(ok);
    return true;
}

#define REFUSE_IF(condition, words)                                                                          \
    do {                                                                                                     \
        if (condition) {                                                                                     \
            setActionError(words);                                                                           \
            return false;                                                                                    \
        }                                                                                                    \
    } while (false)

static QString takenWords(const QString &n) { return u"Something named \u201c%1\u201d is already there."_s.arg(n); }
static QString goneWords(const QString &n) { return u"\u201c%1\u201d is not in this folder."_s.arg(n); }

bool PlaceFolder::newFolder(const QString &name)
{
    if (!allowed(u"newFolder"_s))
        return false;
    REFUSE_IF(!nameProblem(name).isEmpty(), nameProblem(name));
    REFUSE_IF(has(name), takenWords(name));
    if (local()) {
        QString why;
        const bool ok = FilesApp::newFolder(localDir(m_path), name, &why);
        return finish(ok, why);
    }
    m_actions.clearError();
    m_actions.newFolder(name);
    return true;
}

bool PlaceFolder::rename(const QString &name, const QString &newName)
{
    if (!allowed(u"rename"_s))
        return false;
    REFUSE_IF(!has(name), goneWords(name));
    REFUSE_IF(!nameProblem(newName).isEmpty(), nameProblem(newName));
    REFUSE_IF(newName != name && has(newName), takenWords(newName));
    if (newName == name)
        return finish(true);
    if (local()) {
        QString why;
        const bool ok = renameEntry(localDir(m_path), name, newName, &why);
        return finish(ok, why);
    }
    send(u"/api/workspace/rename"_s,
         {{u"src"_s, relative(m_path, name)}, {u"dst"_s, relative(m_path, newName)}});
    return true;
}

bool PlaceFolder::copy(const QString &name, const QString &toDir, const QString &newName)
{
    if (!allowed(u"copy"_s))
        return false;
    const QString as = newName.isEmpty() ? name : newName;
    REFUSE_IF(!has(name), goneWords(name));
    REFUSE_IF(!nameProblem(as).isEmpty(), nameProblem(as));
    for (const QString &part : toDir.split(u'/', Qt::SkipEmptyParts))
        REFUSE_IF(!nameProblem(part).isEmpty(), nameProblem(part));
    REFUSE_IF(toDir == m_path && has(as), takenWords(as));
    if (!local()) {
        send(u"/api/workspace/copy"_s, {{u"src"_s, relative(m_path, name)}, {u"dst"_s, relative(toDir, as)}});
        return true;
    }
    setBusy(true);
    inBackground(this, [from = localDir(relative(m_path, name)), to = localDir(toDir), as] {
        QString why;
        const bool ok = copyEntry(from, to, as, &why);
        return std::pair(ok, why);
    }, [this](const std::pair<bool, QString> &result) {
        setBusy(false);
        finish(result.first, result.second);
    });
    return true;
}

bool PlaceFolder::moveToBin(const QString &name)
{
    if (!allowed(u"bin"_s))
        return false;
    REFUSE_IF(!has(name) || !nameProblem(name).isEmpty(), goneWords(name));
    if (local()) {
        QString why;
        const bool ok = FilesApp::moveToBin(localDir(relative(m_path, name)), &why);
        return finish(ok, why);
    }
    const QString path = relative(m_path, name);
    if (m_location == "photos"_L1) {
        const QString encoded = QString::fromLatin1(QUrl::toPercentEncoding(path, "/"));
        setBusy(true);
        client()->http(u"DELETE"_s, u"/api/photos/files/"_s + encoded)->then(this, [this, name](const Taos::Result &r) {
            setBusy(false);
            finish(r.ok(), u"\u201c%1\u201d could not be moved to the bin."_s.arg(name));
        });
        return true;
    }
    m_actions.clearError();
    m_actions.moveToTrash({{u"name"_s, name}, {u"path"_s, path}});
    return true;
}

/// A rename or a copy on the controller. Its refusal is said even when the person has moved on: the words
/// name the file.
void PlaceFolder::send(const QString &route, const QJsonObject &body)
{
    setBusy(true);
    const QString name = body.value(u"src"_s).toString();
    client()->http(u"POST"_s, route, {}, body)->then(this, [this, name](const Taos::Result &r) {
        setBusy(false);
        QString why;
        if (!r.ok() && r.error.kind() == Taos::Error::Conflict)
            why = u"\u201c%1\u201d: something with that name is already there."_s.arg(name);
        else if (!r.ok())
            why = u"\u201c%1\u201d was not changed. %2."_s.arg(
                name, stateWords(r.error.kind() == Taos::Error::Network ? u"offline"_s : u"error"_s));
        finish(r.ok(), why);
    });
}

} // namespace Taos::FilesApp
