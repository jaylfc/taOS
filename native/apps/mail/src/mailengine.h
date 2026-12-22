// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QJsonArray>
#include <QJsonObject>
#include <QObject>
#include <QPointer>
#include <QTimer>

#include "mailmodels.h"
#include "taosqt/client.h"
#include "taosqt/eventstream.h"

namespace Taos::Mail {

class MailEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool running READ running WRITE setRunning NOTIFY runningChanged)
    Q_PROPERTY(bool windowActive READ windowActive WRITE setWindowActive NOTIFY windowActiveChanged)

    Q_PROPERTY(QObject *accounts READ accountsObject CONSTANT)
    Q_PROPERTY(QObject *folders READ foldersObject CONSTANT)
    Q_PROPERTY(QObject *messages READ messagesObject CONSTANT)

    Q_PROPERTY(QString selectedAccountId READ selectedAccountId NOTIFY selectedAccountChanged)
    Q_PROPERTY(QString selectedAccountEmail READ selectedAccountEmail NOTIFY selectedAccountChanged)
    Q_PROPERTY(QString selectedFolder READ selectedFolder NOTIFY selectedFolderChanged)
    Q_PROPERTY(QString selectedUid READ selectedUid NOTIFY selectedMessageChanged)

    Q_PROPERTY(QString messageSubject READ messageSubject NOTIFY messageBodyChanged)
    Q_PROPERTY(QString messageFrom READ messageFrom NOTIFY messageBodyChanged)
    Q_PROPERTY(QString messageTo READ messageTo NOTIFY messageBodyChanged)
    Q_PROPERTY(QString messageDate READ messageDate NOTIFY messageBodyChanged)
    Q_PROPERTY(QString messageBody READ messageBody NOTIFY messageBodyChanged)
    Q_PROPERTY(bool messageLoading READ messageLoading NOTIFY messageBodyChanged)

    Q_PROPERTY(bool accountsLoading READ accountsLoading NOTIFY accountsChanged)
    Q_PROPERTY(bool foldersLoading READ foldersLoading NOTIFY foldersChanged)
    Q_PROPERTY(bool messagesLoading READ messagesLoading NOTIFY messagesChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY errorChanged)

    Q_PROPERTY(QString filter READ filter WRITE setFilter NOTIFY filterChanged)
    Q_PROPERTY(QString searchText READ searchText WRITE setSearchText NOTIFY searchChanged)
    Q_PROPERTY(int unreadCount READ unreadCount NOTIFY messagesChanged)
    Q_PROPERTY(int totalCount READ totalCount NOTIFY messagesChanged)

    Q_PROPERTY(bool composeOpen READ composeOpen NOTIFY composeChanged)
    Q_PROPERTY(QString composeTo READ composeTo WRITE setComposeTo NOTIFY composeChanged)
    Q_PROPERTY(QString composeSubject READ composeSubject WRITE setComposeSubject NOTIFY composeChanged)
    Q_PROPERTY(QString composeBody READ composeBody WRITE setComposeBody NOTIFY composeChanged)
    Q_PROPERTY(QString composeError READ composeError NOTIFY composeChanged)
    Q_PROPERTY(bool sending READ sending NOTIFY composeChanged)
    Q_PROPERTY(bool replying READ replying NOTIFY composeChanged)

public:
    explicit MailEngine(QObject *parent = nullptr);
    ~MailEngine() override;
    static void registerTypes();
    void setClient(Taos::Client *c) { m_client = c; }

    bool running() const { return m_running; }
    void setRunning(bool on);
    bool windowActive() const { return m_active; }
    void setWindowActive(bool on);

    QObject *accountsObject() { return &m_accounts; }
    QObject *foldersObject() { return &m_folders; }
    QObject *messagesObject() { return &m_messages; }

    AccountModel &accounts() { return m_accounts; }
    MessageModel &messages() { return m_messages; }
    FolderModel &folders() { return m_folders; }

    QString selectedAccountId() const { return m_accountId; }
    QString selectedAccountEmail() const { return m_accountEmail; }
    QString selectedFolder() const { return m_folder; }
    QString selectedUid() const { return m_selectedUid; }

    QString messageSubject() const { return m_msgSubject; }
    QString messageFrom() const { return m_msgFrom; }
    QString messageTo() const { return m_msgTo; }
    QString messageDate() const { return m_msgDate; }
    QString messageBody() const { return m_msgBody; }
    bool messageLoading() const { return m_msgLoading; }

    bool accountsLoading() const { return m_accountsLoading; }
    bool foldersLoading() const { return m_foldersLoading; }
    bool messagesLoading() const { return m_messagesLoading; }
    QString errorText() const { return m_error; }

    QString filter() const { return m_filter; }
    void setFilter(const QString &f);
    QString searchText() const { return m_search; }
    void setSearchText(const QString &s);
    int unreadCount() const;
    int totalCount() const { return int(m_allMessages.size()); }

    bool composeOpen() const { return m_composeOpen; }
    QString composeTo() const { return m_composeTo; }
    void setComposeTo(const QString &v);
    QString composeSubject() const { return m_composeSubject; }
    void setComposeSubject(const QString &v);
    QString composeBody() const { return m_composeBody; }
    void setComposeBody(const QString &v);
    QString composeError() const { return m_composeError; }
    bool sending() const { return m_sending; }
    bool replying() const { return m_replying; }

    Q_INVOKABLE void refresh();
    Q_INVOKABLE void refreshAccounts();
    Q_INVOKABLE void selectAccount(const QString &accountId);
    Q_INVOKABLE void selectFolder(const QString &name);
    Q_INVOKABLE void selectMessage(const QString &uid);
    Q_INVOKABLE void selectNext();
    Q_INVOKABLE void selectPrevious();
    Q_INVOKABLE void openCompose();
    Q_INVOKABLE void openReply();
    Q_INVOKABLE void closeCompose();
    Q_INVOKABLE void send();

Q_SIGNALS:
    void runningChanged();
    void windowActiveChanged();
    void selectedAccountChanged();
    void selectedFolderChanged();
    void selectedMessageChanged();
    void messageBodyChanged();
    void accountsChanged();
    void foldersChanged();
    void messagesChanged();
    void errorChanged();
    void filterChanged();
    void searchChanged();
    void composeChanged();
    void mailSent();
    void messageOpened(const QString &uid);

public:
    static QString normalizeFilter(const QString &f);
    static QString snippetFrom(const QString &body);
    static QString displayDate(const QString &raw);
    static bool looksLikeEmailAddress(const QString &value);

private:
    Taos::Client *client() const;
    void start();
    void stop();
    void fetchAccounts();
    void fetchFolders();
    void fetchMessages();
    void fetchMessage(const QString &uid);
    void openStream();
protected:
    void onOsEvent(const QJsonObject &obj);
    void applyMessageFilter();
    void clearMessage();
    void setError(const QString &e);

    QPointer<Taos::Client> m_client;
    bool m_running = false;
    bool m_active = true;

    AccountModel m_accounts;
    FolderModel m_folders;
    MessageModel m_messages;
    QList<MessageRow> m_allMessages;

    QString m_accountId;
    QString m_accountEmail;
    QString m_folder = QStringLiteral("INBOX");
    QString m_selectedUid;

    QString m_msgSubject;
    QString m_msgFrom;
    QString m_msgTo;
    QString m_msgDate;
    QString m_msgBody;
    bool m_msgLoading = false;

    bool m_accountsLoading = false;
    bool m_foldersLoading = false;
    bool m_messagesLoading = false;
    QString m_error;

    QString m_filter = QStringLiteral("all");
    QString m_search;

    bool m_composeOpen = false;
    QString m_composeTo;
    QString m_composeSubject;
    QString m_composeBody;
    QString m_composeError;
    bool m_sending = false;
    bool m_replying = false;

    QPointer<Taos::EventStream> m_stream;
    QTimer m_poll;
    bool m_osRetained = false;
};

} // namespace Taos::Mail
