// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Files going into a place (see Taos::Files), one at a time, with no UI in it. The app holds one (the QML singleton
// Uploads), so leaving the Files tab does not stop a running upload; signing out does, and forgets every row.
// Before each file is sent its folder is listed, because the upload route writes over a file of the same name
// without a word: a name that is there waits for Replace, Keep both or Skip, and a folder that cannot be listed
// sends nothing. Keep both sends the file under a free name (a link to it in a private folder, named so).
#include <QJsonArray>
#include <QPointer>
#include <QStringList>
#include <QVariantList>
#include <QVariantMap>
#include <memory>

#include "taosqt/client.h"
#include "taosqt/jsonmodel.h"
#include "taosqt/session.h"

class QTemporaryDir;

namespace Taos::FileParts {

class UploadsEngine : public QObject
{
    Q_OBJECT
    /// What the person reads for the place of the files queued next, as "this ...".
    Q_PROPERTY(QString placeName MEMBER m_placeName NOTIFY placeNameChanged)
    /// One row per file, in the order they came: {id, key, name, place, state, detail, canCancel, canRetry}.
    /// state: waiting | checking | asking | sending | done | failed | cancelled | skipped
    Q_PROPERTY(Taos::JsonListModel *rows READ rows CONSTANT)
    Q_PROPERTY(int count READ count NOTIFY rowsChanged)
    /// Rows that are over (done, skipped, cancelled): what Clear takes away.
    Q_PROPERTY(int finished READ finished NOTIFY rowsChanged)
    /// One line about the whole queue, for the bar and for screen readers.
    Q_PROPERTY(QString summary READ summary NOTIFY rowsChanged)
    /// The file whose name is already in its folder: {id, name, place, freeName}; empty when nothing is asked.
    Q_PROPERTY(QVariantMap question READ question NOTIFY questionChanged)
    /// Something that needs saying (a dropped folder that was refused); the page shows it and clears it.
    Q_PROPERTY(QString notice READ notice NOTIFY noticeChanged)
public:
    explicit UploadsEngine(QObject *parent = nullptr);
    ~UploadsEngine() override;
    static void registerTypes();
    /// For tests: use this client instead of the default one.
    void setClient(Taos::Client *c) { m_client = c; }
    /// Signing out of this session stops everything.
    void setSession(Taos::Session *session);

    Taos::JsonListModel *rows() { return &m_rows; }
    int count() const { return int(m_jobs.size()); }
    int finished() const;
    QString summary() const;
    QVariantMap question() const;
    QString notice() const { return m_notice; }

    /// Queue local files (urls from the picker or a drop) for folder \a folder of the place \a location. Folders and
    /// anything that is not a readable local file are refused and said in \c notice. Returns how many were queued.
    Q_INVOKABLE int add(const QString &location, const QString &folder, const QVariantList &urls);
    /// The answer to \c question: "replace", "keep" (both) or "skip".
    Q_INVOKABLE void answer(int id, const QString &choice);
    /// Stop that row: a waiting one is not sent, the running one's request is aborted.
    Q_INVOKABLE void cancel(int id);
    /// Queue a failed or cancelled row again.
    Q_INVOKABLE void retry(int id);
    Q_INVOKABLE void clearFinished();
    Q_INVOKABLE void say(const QString &text);
    /// Stop the running one and forget every row (signed out).
    Q_INVOKABLE void forget();

    /// \a name, or "name (2).ext", "name (3).ext" ... : the first that is not in \a taken.
    static QString freeName(const QString &name, const QStringList &taken);

Q_SIGNALS:
    void rowsChanged();
    void questionChanged();
    void noticeChanged();
    void placeNameChanged();

private:
    struct Job
    {
        int id = 0;
        QString location, placeName, folder, local, name, sentAs, how, state, detail;
        QStringList taken;   ///< the names in the folder when it was listed just now
    };
    Taos::Client *client() const;
    Job *find(int id);
    void startNext();
    void check(Job &job);
    void listed(int id, const Taos::Result &r);
    void send(Job &job, const QString &as, const QString &how);
    void sent(int id, const Taos::Result &r);
    void fail(Job &job, const QString &why);
    void finish(Job &job, const QString &state, const QString &detail);
    void show();
    void setQuestion(int id);

    QPointer<Taos::Client> m_client;
    Taos::JsonListModel m_rows;
    QList<Job> m_jobs;
    QPointer<Taos::Reply> m_reply;          ///< the running one's request
    std::unique_ptr<QTemporaryDir> m_links; ///< free names: links to the person's files
    QString m_notice;
    QString m_placeName = QStringLiteral("this folder");
    int m_next = 1;
    int m_running = 0;                      ///< the row being checked, asked about or sent; 0 for none
    int m_asked = 0;
};

} // namespace Taos::FileParts
