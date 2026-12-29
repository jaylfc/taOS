// SPDX-License-Identifier: AGPL-3.0-or-later
#include "uploads.h"

#include <QCoreApplication>
#include <QDir>
#include <QFileInfo>
#include <QJsonObject>
#include <QQmlEngine>
#include <QRegularExpression>
#include <QTemporaryDir>
#include <QUrl>

#include "taosqt/api.h"
#include "taosqt/appcontext.h"

using namespace Qt::StringLiterals;

namespace Taos::FileParts {

namespace {
const QStringList kOver{u"done"_s, u"skipped"_s, u"cancelled"_s};
const QStringList kLive{u"waiting"_s, u"checking"_s, u"asking"_s, u"sending"_s};

QString placeOf(const QString &folder) { return folder.isEmpty() ? u"Files"_s : folder; }
} // namespace

UploadsEngine::UploadsEngine(QObject *parent)
    : QObject(parent),
      m_rows({u"id"_s, u"key"_s, u"name"_s, u"place"_s, u"state"_s, u"detail"_s, u"canCancel"_s, u"canRetry"_s}, u"key"_s)
{
}

UploadsEngine::~UploadsEngine() = default;

void UploadsEngine::registerTypes()
{
    // One for the app, made on first use: the Files page can come and go while the queue runs.
    qmlRegisterSingletonType<UploadsEngine>("Taos.FileParts", 1, 0, "Uploads", [](QQmlEngine *qml, QJSEngine *) {
        auto *engine = new UploadsEngine;
        if (auto *context = qml->singletonInstance<Taos::AppContext *>("Taos", "Taos"))
            engine->setSession(context->session());
        return engine;
    });
}

void UploadsEngine::setSession(Taos::Session *session)
{
    connect(session, &Taos::Session::stateChanged, this, [this](Taos::Session::State state) {
        if (state == Taos::Session::SignedOut)
            forget();
    });
}

Taos::Client *UploadsEngine::client() const { return m_client ? m_client.data() : Taos::defaultClient(); }

UploadsEngine::Job *UploadsEngine::find(int id)
{
    for (Job &job : m_jobs)
        if (job.id == id)
            return &job;
    return nullptr;
}

int UploadsEngine::finished() const
{
    return int(std::count_if(m_jobs.cbegin(), m_jobs.cend(), [](const Job &j) { return kOver.contains(j.state); }));
}

QString UploadsEngine::summary() const
{
    const int all = int(m_jobs.size());
    int done = 0, failed = 0, left = 0;
    for (const Job &j : m_jobs) {
        done += j.state == "done"_L1;
        failed += j.state == "failed"_L1;
        left += kLive.contains(j.state);
    }
    if (all == 0)
        return {};
    if (left > 0)
        return left == 1 ? u"Uploading 1 file"_s : u"Uploading %1 files"_s.arg(left);
    QString text = done == 1 ? u"1 file uploaded"_s : u"%1 files uploaded"_s.arg(done);
    if (failed > 0)
        text += failed == 1 ? u", 1 failed"_s : u", %1 failed"_s.arg(failed);
    return text;
}

QVariantMap UploadsEngine::question() const
{
    for (const Job &j : m_jobs)
        if (j.id == m_asked && j.state == "asking"_L1)
            return {{u"id"_s, j.id}, {u"name"_s, j.name}, {u"place"_s, placeOf(j.folder)},
                    {u"freeName"_s, freeName(j.name, j.taken)}};
    return {};
}

QString UploadsEngine::freeName(const QString &name, const QStringList &taken)
{
    if (!taken.contains(name))
        return name;
    // the number goes before the last ending: "notes (2).txt"
    const QFileInfo info(name);
    QString stem = info.completeBaseName(), ext = info.suffix();
    if (stem.isEmpty()) {   // ".env": no ending
        stem = name;
        ext.clear();
    }
    for (int n = 2;; ++n) {
        const QString candidate = ext.isEmpty() ? u"%1 (%2)"_s.arg(stem).arg(n) : u"%1 (%2).%3"_s.arg(stem).arg(n).arg(ext);
        if (!taken.contains(candidate))
            return candidate;
    }
}

int UploadsEngine::add(const QString &location, const QString &folder, const QVariantList &urls)
{
    if (location.isEmpty())
        return 0;
    QStringList folders, unreadable;
    int added = 0;
    for (const QVariant &v : urls) {
        const QUrl url = v.metaType().id() == QMetaType::QUrl ? v.toUrl() : QUrl(v.toString());
        const QString local = url.isLocalFile() ? url.toLocalFile() : QString();
        const QFileInfo info(local);
        if (!local.isEmpty() && info.isDir()) {
            folders << info.fileName();
            continue;
        }
        if (local.isEmpty() || !info.isFile() || !info.isReadable()) {
            unreadable << (local.isEmpty() ? url.fileName() : info.fileName());
            continue;
        }
        // the same file again into the same folder takes the place of its old finished row
        m_jobs.removeIf([&](const Job &j) {
            return j.local == local && j.location == location && j.folder == folder && (kOver.contains(j.state) || j.state == "failed"_L1);
        });
        Job job;
        job.id = m_next++;
        job.location = location;
        job.placeName = m_placeName;
        job.folder = folder;
        job.local = local;
        job.name = info.fileName();
        job.state = u"waiting"_s;
        job.detail = u"Waiting"_s;
        m_jobs.append(job);
        ++added;
    }
    QStringList said;
    if (folders.size() == 1)
        said << u"%1 is a folder, and folders can't be uploaded. Open it and choose the files inside."_s.arg(folders.first());
    else if (!folders.isEmpty())
        said << u"%1 are folders, and folders can't be uploaded. Open them and choose the files inside."_s.arg(folders.join(u", "_s));
    if (!unreadable.isEmpty())
        said << u"Couldn't read %1 on this computer, so it was not added."_s.arg(unreadable.join(u", "_s));
    if (!said.isEmpty())
        say(said.join(u' '));
    if (added > 0) {
        show();
        startNext();
    }
    return added;
}

void UploadsEngine::startNext()
{
    if (m_running != 0)
        return;
    for (Job &job : m_jobs) {
        if (job.state == "waiting"_L1) {
            check(job);
            return;
        }
    }
}

void UploadsEngine::check(Job &job)
{
    m_running = job.id;
    Taos::Client *c = client();
    if (!c) {
        fail(job, u"Not connected to taOS, so nothing was sent."_s);
        return;
    }
    if (!QFileInfo(job.local).isFile()) {
        fail(job, u"The file is no longer on this computer."_s);
        return;
    }
    job.state = u"checking"_s;
    job.detail = u"Checking %1 for a file with this name"_s.arg(placeOf(job.folder));
    show();
    const int id = job.id;
    m_reply = Taos::Files(c).list(job.location, job.folder);
    m_reply->then(this, [this, id](const Taos::Result &r) { listed(id, r); });
}

void UploadsEngine::listed(int id, const Taos::Result &r)
{
    Job *job = find(id);
    if (!job || job->state != "checking"_L1 || m_running != id)
        return;   // cancelled, forgotten, or an old answer
    m_reply = nullptr;
    if (!r.ok()) {
        // Without the listing a file of the same name would be written over without a word: send nothing.
        const QString why = r.error.kind() == Taos::Error::Forbidden ? u"You can't add files to %1."_s.arg(job->placeName)
                            : r.error.kind() == Taos::Error::NotFound ? u"The folder %1 is gone."_s.arg(placeOf(job->folder))
                                                                      : r.error.userMessage();
        fail(*job, u"Couldn't check the folder. Nothing was sent. %1"_s.arg(why));
        return;
    }
    job->taken.clear();
    for (const QJsonValue &v : r.value.toArray())
        job->taken << v.toObject().value(u"name"_s).toString();
    if (job->taken.contains(job->name)) {
        job->state = u"asking"_s;
        job->detail = u"Already in %1. Waiting for your answer"_s.arg(placeOf(job->folder));
        show();
        setQuestion(id);
        return;
    }
    send(*job, job->name, {});
}

void UploadsEngine::answer(int id, const QString &choice)
{
    Job *job = find(id);
    if (!job || job->state != "asking"_L1)
        return;
    setQuestion(0);
    if (choice == "replace"_L1)
        send(*job, job->name, u"replaced the one that was there"_s);
    else if (choice == "keep"_L1)
        send(*job, freeName(job->name, job->taken), {});
    else
        finish(*job, u"skipped"_s, u"Skipped. The file in %1 was kept"_s.arg(placeOf(job->folder)));
}

void UploadsEngine::send(Job &job, const QString &as, const QString &how)
{
    Taos::Client *c = client();
    if (!c) {
        fail(job, u"Not connected to taOS, so nothing was sent."_s);
        return;
    }
    // The route stores the file under its own name: another name is a link named so, in a private folder.
    QString path = job.local;
    if (as != job.name) {
        if (!m_links)
            m_links = std::make_unique<QTemporaryDir>();
        const QString dir = m_links->path() + u'/' + QString::number(job.id);
        path = dir + u'/' + as;
        QDir(dir).removeRecursively();
        if (!m_links->isValid() || !QDir().mkpath(dir) || !(QFile::link(job.local, path) || QFile::copy(job.local, path))) {
            fail(job, u"Couldn't prepare the name %1, so nothing was sent."_s.arg(as));
            return;
        }
    }
    job.sentAs = as;
    job.how = how;
    job.state = u"sending"_s;
    job.detail = as == job.name ? u"Sending to %1"_s.arg(placeOf(job.folder)) : u"Sending to %1 as %2"_s.arg(placeOf(job.folder), as);
    show();
    const int id = job.id;
    m_reply = Taos::Files(c).upload(job.location, job.folder, path);
    m_reply->then(this, [this, id](const Taos::Result &r) { sent(id, r); });
}

void UploadsEngine::sent(int id, const Taos::Result &r)
{
    Job *job = find(id);
    if (!job || job->state != "sending"_L1 || m_running != id)
        return;
    m_reply = nullptr;
    if (!r.ok()) {
        fail(*job, u"Not sent. %1"_s.arg(r.error.userMessage()));
        return;
    }
    QString detail = u"Done, in %1"_s.arg(placeOf(job->folder));
    if (job->sentAs != job->name)
        detail += u" as %1"_s.arg(job->sentAs);
    else if (!job->how.isEmpty())
        detail += u", "_s + job->how;
    finish(*job, u"done"_s, detail);
}

void UploadsEngine::fail(Job &job, const QString &why) { finish(job, u"failed"_s, u"Failed. "_s + why); }

void UploadsEngine::finish(Job &job, const QString &state, const QString &detail)
{
    job.state = state;
    job.detail = detail;
    if (m_links)
        QDir(m_links->path() + u'/' + QString::number(job.id)).removeRecursively();
    if (m_asked == job.id)
        setQuestion(0);
    if (m_running == job.id) {
        m_running = 0;
        m_reply = nullptr;
    }
    show();
    startNext();
}

void UploadsEngine::cancel(int id)
{
    Job *job = find(id);
    if (!job || !kLive.contains(job->state))
        return;
    QPointer<Taos::Reply> running = m_running == id ? m_reply : nullptr;
    finish(*job, u"cancelled"_s, u"Cancelled"_s);   // the row changes first, so the aborted answer is ignored
    if (running)
        running->abort();
}

void UploadsEngine::retry(int id)
{
    Job *job = find(id);
    if (!job || (job->state != "failed"_L1 && job->state != "cancelled"_L1))
        return;
    job->state = u"waiting"_s;
    job->detail = u"Waiting"_s;
    show();
    startNext();
}

void UploadsEngine::clearFinished()
{
    m_jobs.removeIf([](const Job &j) { return kOver.contains(j.state); });
    show();
}

void UploadsEngine::say(const QString &text)
{
    if (text == m_notice)
        return;
    m_notice = text;
    Q_EMIT noticeChanged();
}

void UploadsEngine::forget()
{
    QPointer<Taos::Reply> running = m_reply;
    m_running = 0;
    m_reply = nullptr;
    m_jobs.clear();
    setQuestion(0);
    if (running)
        running->abort();
    m_links.reset();
    say({});
    show();
}

void UploadsEngine::setQuestion(int id)
{
    if (id == m_asked)
        return;
    m_asked = id;
    Q_EMIT questionChanged();
}

void UploadsEngine::show()
{
    QJsonArray rows;
    for (const Job &j : std::as_const(m_jobs)) {
        const bool live = kLive.contains(j.state);
        rows.append(QJsonObject{{u"id"_s, j.id}, {u"key"_s, QString::number(j.id)}, {u"name"_s, j.name},
                                {u"place"_s, placeOf(j.folder)}, {u"state"_s, j.state}, {u"detail"_s, j.detail},
                                {u"canCancel"_s, live}, {u"canRetry"_s, j.state == "failed"_L1 || j.state == "cancelled"_L1}});
    }
    m_rows.setRows(rows);
    Q_EMIT rowsChanged();
}

} // namespace Taos::FileParts

namespace {
void registerUploadsTypes() { Taos::FileParts::UploadsEngine::registerTypes(); }
}
Q_COREAPP_STARTUP_FUNCTION(registerUploadsTypes)
