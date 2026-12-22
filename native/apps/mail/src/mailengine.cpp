// SPDX-License-Identifier: AGPL-3.0-or-later
#include "mailengine.h"

#include <QGuiApplication>
#include <QJsonDocument>
#include <QRegularExpression>
#include <QtQml/qqml.h>

using namespace Qt::StringLiterals;

namespace Taos::Mail {

MailEngine::MailEngine(QObject *parent) : QObject(parent)
{
    m_poll.setInterval(30000);
    connect(&m_poll, &QTimer::timeout, this, [this] {
        if (m_running && m_active)
            refresh();
    });
}

MailEngine::~MailEngine()
{
    stop();
}

void MailEngine::registerTypes()
{
    qmlRegisterType<MailEngine>("Taos.Mail", 1, 0, "MailEngine");
    qmlRegisterUncreatableType<FolderModel>("Taos.Mail", 1, 0, "FolderModel", u"owned by MailEngine"_s);
    qmlRegisterUncreatableType<MessageModel>("Taos.Mail", 1, 0, "MessageModel", u"owned by MailEngine"_s);
    qmlRegisterUncreatableType<AccountModel>("Taos.Mail", 1, 0, "AccountModel", u"owned by MailEngine"_s);
}

Taos::Client *MailEngine::client() const
{
    return m_client ? m_client.data() : Taos::defaultClient();
}

void MailEngine::setRunning(bool on)
{
    if (on == m_running)
        return;
    m_running = on;
    Q_EMIT runningChanged();
    on ? start() : stop();
}

void MailEngine::setWindowActive(bool on)
{
    if (on == m_active)
        return;
    m_active = on;
    Q_EMIT windowActiveChanged();
    if (on && m_running)
        refresh();
}

void MailEngine::start()
{
    m_poll.start();
    fetchAccounts();
    openStream();
}

void MailEngine::stop()
{
    m_poll.stop();
    if (m_osRetained && client()) {
        client()->releaseOsEvents();
        m_osRetained = false;
    }
    m_stream.clear();
}

void MailEngine::refresh()
{
    fetchAccounts();
    if (!m_accountId.isEmpty()) {
        fetchFolders();
        fetchMessages();
    }
}

void MailEngine::refreshAccounts() { fetchAccounts(); }

QString MailEngine::normalizeFilter(const QString &f)
{
    const QString v = f.trimmed().toLower();
    if (v == u"unread"_s || v == u"flagged"_s)
        return v;
    return u"all"_s;
}

void MailEngine::setFilter(const QString &f)
{
    const QString n = normalizeFilter(f);
    if (n == m_filter)
        return;
    m_filter = n;
    applyMessageFilter();
    Q_EMIT filterChanged();
}

void MailEngine::setSearchText(const QString &s)
{
    if (s == m_search)
        return;
    m_search = s;
    applyMessageFilter();
    Q_EMIT searchChanged();
}

int MailEngine::unreadCount() const
{
    int n = 0;
    for (const MessageRow &r : m_allMessages)
        if (!r.seen)
            ++n;
    return n;
}

void MailEngine::setError(const QString &e)
{
    if (e == m_error)
        return;
    m_error = e;
    Q_EMIT errorChanged();
}

QString MailEngine::snippetFrom(const QString &body)
{
    QString t = body;
    t.replace(QRegularExpression(u"<[^>]+>"_s), u" "_s);
    t = t.simplified();
    if (t.size() > 140)
        t = t.left(137) + u"..."_s;
    return t;
}

QString MailEngine::displayDate(const QString &raw)
{
    const QString t = raw.trimmed();
    if (t.isEmpty())
        return t;
    const QStringList fmts = {
        u"ddd, dd MMM yyyy HH:mm:ss t"_s,
        u"dd MMM yyyy HH:mm:ss t"_s,
        u"ddd, d MMM yyyy HH:mm:ss t"_s,
        u"yyyy-MM-dd HH:mm:ss"_s,
        u"yyyy-MM-ddTHH:mm:ss"_s,
    };
    for (const QString &fmt : fmts) {
        QDateTime dt = QDateTime::fromString(t, fmt);
        if (dt.isValid())
            return dt.toLocalTime().toString(u"MMM d, h:mm AP"_s);
    }
    QDateTime dt = QDateTime::fromString(t, Qt::RFC2822Date);
    if (dt.isValid())
        return dt.toLocalTime().toString(u"MMM d, h:mm AP"_s);
    if (t.size() > 24)
        return t.left(24);
    return t;
}

bool MailEngine::looksLikeEmailAddress(const QString &value)
{
    static const QRegularExpression re(u"^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$"_s);
    return re.match(value.trimmed()).hasMatch();
}

void MailEngine::fetchAccounts()
{
    if (m_accountsLoading)
        return;
    m_accountsLoading = true;
    Q_EMIT accountsChanged();
    client()->call(u"mail.accounts.list"_s)->then(this, [this](const Taos::Result &r) {
        m_accountsLoading = false;
        if (!r.ok()) {
            setError(r.error.userMessage());
            Q_EMIT accountsChanged();
            return;
        }
        setError(QString());
        m_accounts.setRows(r.value.toArray());
        Q_EMIT accountsChanged();
        if (m_accountId.isEmpty() && m_accounts.rowCount() > 0) {
            selectAccount(m_accounts.idAt(0));
        } else if (!m_accountId.isEmpty() && m_accounts.indexOfId(m_accountId) < 0) {
            m_accountId.clear();
            m_accountEmail.clear();
            m_folders.setRows({});
            m_allMessages.clear();
            applyMessageFilter();
            clearMessage();
            Q_EMIT selectedAccountChanged();
            Q_EMIT foldersChanged();
            if (m_accounts.rowCount() > 0)
                selectAccount(m_accounts.idAt(0));
        } else if (m_accounts.rowCount() == 0) {
            m_accountId.clear();
            m_accountEmail.clear();
            m_folders.setRows({});
            m_allMessages.clear();
            applyMessageFilter();
            clearMessage();
            Q_EMIT selectedAccountChanged();
            Q_EMIT foldersChanged();
            Q_EMIT messagesChanged();
        }
    });
}

void MailEngine::selectAccount(const QString &accountId)
{
    if (accountId.isEmpty() || accountId == m_accountId)
        return;
    m_accountId = accountId;
    m_accountEmail = m_accounts.emailAt(m_accounts.indexOfId(accountId));
    m_selectedUid.clear();
    clearMessage();
    m_folder = u"INBOX"_s;
    Q_EMIT selectedAccountChanged();
    Q_EMIT selectedFolderChanged();
    fetchFolders();
    fetchMessages();
}

void MailEngine::fetchFolders()
{
    if (m_accountId.isEmpty())
        return;
    m_foldersLoading = true;
    Q_EMIT foldersChanged();
    client()->call(u"mail.folders.list"_s, {{u"account_id"_s, m_accountId}})->then(this, [this](const Taos::Result &r) {
        m_foldersLoading = false;
        if (!r.ok()) {
            setError(r.error.userMessage());
            Q_EMIT foldersChanged();
            return;
        }
        setError(QString());
        QList<FolderRow> rows;
        const QJsonObject obj = r.value.toObject();
        const QJsonArray arr = obj.value(u"folders"_s).toArray();
        for (const QJsonValue &v : arr) {
            if (v.isString()) {
                FolderRow row;
                row.name = v.toString();
                rows.append(row);
            } else if (v.isObject()) {
                const QJsonObject o = v.toObject();
                FolderRow row;
                row.name = o.value(u"name"_s).toString();
                row.total = o.value(u"messages"_s).toInt();
                row.unread = o.value(u"unseen"_s).toInt();
                if (!row.name.isEmpty())
                    rows.append(row);
            }
        }
        if (rows.isEmpty())
            rows.append({u"INBOX"_s, 0, 0});
        m_folders.setRows(rows);
        Q_EMIT foldersChanged();
        if (m_folders.indexOfName(m_folder) < 0 && !rows.isEmpty()) {
            m_folder = rows.first().name;
            Q_EMIT selectedFolderChanged();
            fetchMessages();
        }
    });
}

void MailEngine::selectFolder(const QString &name)
{
    if (name.isEmpty() || name == m_folder)
        return;
    m_folder = name;
    m_selectedUid.clear();
    clearMessage();
    Q_EMIT selectedFolderChanged();
    fetchMessages();
}

void MailEngine::fetchMessages()
{
    if (m_accountId.isEmpty())
        return;
    m_messagesLoading = true;
    Q_EMIT messagesChanged();
    client()->call(u"mail.messages.list"_s,
                   {{u"account_id"_s, m_accountId}, {u"folder"_s, m_folder}, {u"limit"_s, 100}})
        ->then(this, [this](const Taos::Result &r) {
            m_messagesLoading = false;
            if (!r.ok()) {
                setError(r.error.userMessage());
                Q_EMIT messagesChanged();
                return;
            }
            setError(QString());
            const QJsonObject obj = r.value.toObject();
            const QJsonArray arr = obj.value(u"messages"_s).toArray();
            QList<MessageRow> rows;
            rows.reserve(arr.size());
            for (const QJsonValue &v : arr) {
                const QJsonObject o = v.toObject();
                MessageRow row;
                row.uid = o.value(u"uid"_s).toString();
                row.from = o.value(u"from"_s).toString();
                row.subject = o.value(u"subject"_s).toString();
                row.date = displayDate(o.value(u"date"_s).toString());
                row.snippet = o.value(u"snippet"_s).toString();
                row.seen = o.value(u"seen"_s).toBool();
                row.flagged = o.value(u"flagged"_s).toBool();
                row.answered = o.value(u"answered"_s).toBool();
                if (row.subject.isEmpty())
                    row.subject = u"(No subject)"_s;
                if (!row.uid.isEmpty())
                    rows.append(row);
            }
            m_allMessages = rows;
            applyMessageFilter();
        });
}

void MailEngine::applyMessageFilter()
{
    const QString q = m_search.trimmed().toLower();
    QList<MessageRow> rows;
    rows.reserve(m_allMessages.size());
    for (const MessageRow &r : m_allMessages) {
        if (m_filter == u"unread"_s && r.seen)
            continue;
        if (m_filter == u"flagged"_s && !r.flagged)
            continue;
        if (!q.isEmpty()) {
            const QString hay = (r.from + u" "_s + r.subject + u" "_s + r.snippet).toLower();
            if (!hay.contains(q))
                continue;
        }
        rows.append(r);
    }
    m_messages.setRows(rows);
    Q_EMIT messagesChanged();
}

void MailEngine::clearMessage()
{
    m_msgSubject.clear();
    m_msgFrom.clear();
    m_msgTo.clear();
    m_msgDate.clear();
    m_msgBody.clear();
    m_msgLoading = false;
    Q_EMIT messageBodyChanged();
}

void MailEngine::selectMessage(const QString &uid)
{
    if (uid.isEmpty())
        return;
    if (uid == m_selectedUid && !m_msgBody.isEmpty())
        return;
    m_selectedUid = uid;
    Q_EMIT selectedMessageChanged();
    fetchMessage(uid);
}

void MailEngine::fetchMessage(const QString &uid)
{
    if (m_accountId.isEmpty() || uid.isEmpty())
        return;
    m_msgLoading = true;
    m_msgBody.clear();
    Q_EMIT messageBodyChanged();
    client()->call(u"mail.messages.get"_s,
                   {{u"account_id"_s, m_accountId}, {u"folder"_s, m_folder}, {u"uid"_s, uid}})
        ->then(this, [this, uid](const Taos::Result &r) {
            if (m_selectedUid != uid)
                return;
            m_msgLoading = false;
            if (!r.ok()) {
                setError(r.error.userMessage());
                m_msgBody = r.error.userMessage();
                Q_EMIT messageBodyChanged();
                return;
            }
            setError(QString());
            const QJsonObject o = r.value.toObject();
            m_msgSubject = o.value(u"subject"_s).toString();
            if (m_msgSubject.isEmpty())
                m_msgSubject = u"(No subject)"_s;
            m_msgFrom = o.value(u"from"_s).toString();
            m_msgTo = o.value(u"to"_s).toString();
            m_msgDate = displayDate(o.value(u"date"_s).toString());
            QString body = o.value(u"body_text"_s).toString();
            if (body.isEmpty())
                body = snippetFrom(o.value(u"body_html"_s).toString());
            m_msgBody = body;
            Q_EMIT messageBodyChanged();
            Q_EMIT messageOpened(uid);
            m_messages.markSeen(uid, true);
            for (MessageRow &row : m_allMessages) {
                if (row.uid == uid) { row.seen = true; break; }
            }
        });
}

void MailEngine::selectNext()
{
    const int n = m_messages.rowCount();
    if (n <= 0)
        return;
    int i = m_messages.indexOfUid(m_selectedUid);
    if (i < 0) i = -1;
    i = qMin(n - 1, i + 1);
    const auto &rows = m_messages.rows();
    if (i >= 0 && i < rows.size())
        selectMessage(rows[i].uid);
}

void MailEngine::selectPrevious()
{
    const int n = m_messages.rowCount();
    if (n <= 0)
        return;
    int i = m_messages.indexOfUid(m_selectedUid);
    if (i < 0) i = 0;
    i = qMax(0, i - 1);
    const auto &rows = m_messages.rows();
    if (i >= 0 && i < rows.size())
        selectMessage(rows[i].uid);
}

void MailEngine::setComposeTo(const QString &v) { if (v == m_composeTo) return; m_composeTo = v; Q_EMIT composeChanged(); }
void MailEngine::setComposeSubject(const QString &v) { if (v == m_composeSubject) return; m_composeSubject = v; Q_EMIT composeChanged(); }
void MailEngine::setComposeBody(const QString &v) { if (v == m_composeBody) return; m_composeBody = v; Q_EMIT composeChanged(); }

void MailEngine::openCompose()
{
    m_composeOpen = true;
    m_replying = false;
    m_composeTo.clear();
    m_composeSubject.clear();
    m_composeBody.clear();
    m_composeError.clear();
    Q_EMIT composeChanged();
}

void MailEngine::openReply()
{
    m_composeOpen = true;
    m_replying = true;
    m_composeTo = m_msgFrom;
    if (m_msgSubject.startsWith(u"Re:"_s, Qt::CaseInsensitive))
        m_composeSubject = m_msgSubject;
    else if (!m_msgSubject.isEmpty())
        m_composeSubject = u"Re: "_s + m_msgSubject;
    else
        m_composeSubject.clear();
    m_composeBody.clear();
    m_composeError.clear();
    Q_EMIT composeChanged();
}

void MailEngine::closeCompose()
{
    if (!m_composeOpen)
        return;
    m_composeOpen = false;
    m_replying = false;
    m_composeError.clear();
    m_sending = false;
    Q_EMIT composeChanged();
}

void MailEngine::send()
{
    if (m_sending)
        return;
    if (m_accountId.isEmpty()) {
        m_composeError = u"No account selected."_s;
        Q_EMIT composeChanged();
        return;
    }
    const QString to = m_composeTo.trimmed();
    if (to.isEmpty() || !looksLikeEmailAddress(to)) {
        m_composeError = u"Enter a valid recipient address."_s;
        Q_EMIT composeChanged();
        return;
    }
    if (m_composeSubject.trimmed().isEmpty()) {
        m_composeError = u"Subject is required."_s;
        Q_EMIT composeChanged();
        return;
    }
    if (m_composeBody.trimmed().isEmpty()) {
        m_composeError = u"Message body is required."_s;
        Q_EMIT composeChanged();
        return;
    }
    m_sending = true;
    m_composeError.clear();
    Q_EMIT composeChanged();
    client()->call(u"mail.send"_s,
                   {{u"account_id"_s, m_accountId}, {u"to"_s, to}, {u"subject"_s, m_composeSubject.trimmed()},
                    {u"body"_s, m_composeBody}})
        ->then(this, [this](const Taos::Result &r) {
            m_sending = false;
            if (!r.ok()) {
                m_composeError = r.error.userMessage();
                Q_EMIT composeChanged();
                return;
            }
            m_composeOpen = false;
            m_replying = false;
            m_composeTo.clear();
            m_composeSubject.clear();
            m_composeBody.clear();
            m_composeError.clear();
            Q_EMIT composeChanged();
            Q_EMIT mailSent();
            refresh();
        });
}

void MailEngine::openStream()
{
    if (m_stream)
        return;
    auto *c = client();
    if (!c)
        return;
    c->retainOsEvents();
    m_osRetained = true;
    m_stream = c->sharedOsEvents();
    connect(m_stream, &Taos::EventStream::eventReceived, this,
            [this](const QString &event, const QString &, const QJsonValue &data) {
                if (event == u"os"_s && data.isObject())
                    onOsEvent(data.toObject());
            });
}

void MailEngine::onOsEvent(const QJsonObject &obj)
{
    const QString kind = obj.value(u"kind"_s).toString();
    if (kind.startsWith(u"mail."_s) || kind == u"mail"_s)
        refresh();
}

} // namespace Taos::Mail
