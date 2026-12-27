// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDate>
#include <QDateTime>
#include <QHash>
#include <QJsonArray>
#include <QObject>
#include <QPointer>
#include <QSet>
#include <QString>
#include <QTimer>
#include <QVariantList>

#include "taosqt/client.h"

namespace Taos::ProjectsApp::Activity {

/// One activity entry as the controller logged it.
struct Entry {
    QDate day;            ///< Local calendar day of the entry
    QDateTime time;       ///< Full timestamp, newest first within a day
    QString actorId;      ///< actor_id as logged; never shown, the name comes from the members and the registry
    QString kind;         ///< The raw kind ("task.created"): the kind filter and the glyph go by it
    QString cardId;       ///< task_id of the payload: the card this entry opens, if any
};

/// Fetches a project's activity, groups it by day (newest first), filters by person or kind, and steps the page
/// limit from 100 up to 500 on load more. Names come from the project's members and the agent registry.
/// It asks once each time the page comes on screen, then again only when told that something changed, at most once
/// every two seconds. While inactive it asks nothing.
class ActivityEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString projectId READ projectId WRITE setProjectId NOTIFY projectIdChanged)
    Q_PROPERTY(QString personId READ personId WRITE setPersonId NOTIFY personIdChanged) ///< who is signed in: their entries read "You"
    Q_PROPERTY(bool active READ active WRITE setActive NOTIFY activeChanged)
    Q_PROPERTY(bool loading READ loading NOTIFY loadingChanged)
    Q_PROPERTY(bool empty READ empty NOTIFY rowsChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY errorTextChanged)
    Q_PROPERTY(QVariantList rows READ rows NOTIFY rowsChanged) ///< day headings {day} and entries {person, kind, kindWord, cardId, at}
    Q_PROPERTY(int limit READ limit NOTIFY limitChanged)
    Q_PROPERTY(int maxLimit READ maxLimit CONSTANT)
    Q_PROPERTY(bool more READ more NOTIFY rowsChanged)        ///< the controller may hold more than was asked for
    Q_PROPERTY(QString filterPerson READ filterPerson WRITE setFilterPerson NOTIFY filterPersonChanged)
    Q_PROPERTY(QString filterKind READ filterKind WRITE setFilterKind NOTIFY filterKindChanged)
    Q_PROPERTY(QVariantList kindModel READ kindModel CONSTANT)  ///< {kind, word} for the kind filter
    Q_PROPERTY(QVariantList personModel READ personModel NOTIFY personModelChanged) ///< {id, name} for the person filter

public:
    enum { FirstLimit = 100, MaxLimit = 500, GapMs = 2000 };

    explicit ActivityEngine(QObject *parent = nullptr);
    ~ActivityEngine() override;

    /// Register ActivityEngine as a QML type (Taos.Projects 1.0). Called once via Q_COREAPP_STARTUP_FUNCTION.
    static void registerTypes();

    /// For tests: use this client instead of the default one.
    void setClient(Taos::Client *c) { m_client = c; }

    QString projectId() const { return m_projectId; }
    QString personId() const { return m_personId; }
    bool active() const { return m_active; }
    bool loading() const { return m_inFlight || m_namesInFlight; }
    bool empty() const { return m_rows.isEmpty(); }
    QString errorText() const { return m_errorText; }
    QVariantList rows() const { return m_rows; }
    int limit() const { return m_limit; }
    int maxLimit() const { return MaxLimit; }
    bool more() const { return m_limit < MaxLimit && m_entries.size() >= m_limit; }
    QString filterPerson() const { return m_filterPerson; }
    QString filterKind() const { return m_filterKind; }
    QVariantList kindModel() const { return m_kindModel; }
    QVariantList personModel() const { return m_personModel; }

public Q_SLOTS:
    void setProjectId(const QString &id);
    void setPersonId(const QString &id);
    void setActive(bool on);
    void setFilterPerson(const QString &id);
    void setFilterKind(const QString &kind);

    /// Ask now (Try again, load more). A request already running is followed by one more.
    void fetch();
    /// Something changed for this project: ask again, at most once every two seconds. A change that comes while a
    /// request runs leads to one more request.
    void changed();
    /// Raise the limit one step (100, 250, 500) and ask again.
    void loadMore();
    /// Take a controller answer {items: [{id, actor_id, kind, payload, created_at}]} (the request's reply, and tests).
    void onReply(const QVariantMap &reply);

Q_SIGNALS:
    void projectIdChanged();
    void personIdChanged();
    void activeChanged();
    void loadingChanged();
    void errorTextChanged();
    void rowsChanged();
    void limitChanged();
    void filterPersonChanged();
    void filterKindChanged();
    void personModelChanged();

private:
    Taos::Client *client() const;
    void pump();
    void request();
    void fetchNames();
    void applyNames(const QJsonArray &members, const QJsonArray &registry);
    QString personKey(const QString &actorId) const;
    QString personName(const QString &actorId) const;
    void rebuild();
    void setErrorText(const QString &text);

    QPointer<Taos::Client> m_client;
    QString m_projectId;
    bool m_active = false;
    int m_gen = 0;                 ///< bumped on a project change: an answer of an older generation is dropped
    bool m_inFlight = false;
    bool m_wanted = false;         ///< something changed since the last request was sent
    bool m_namesInFlight = false;
    bool m_namesLoaded = false;
    QTimer m_gap;                  ///< single shot: lets one request through every two seconds
    QString m_errorText;
    int m_limit = FirstLimit;
    QString m_filterPerson;
    QString m_filterKind;
    QList<Entry> m_entries;
    QVariantList m_rows;
    bool m_more = false;           ///< more() when rowsChanged was last sent
    QVariantList m_kindModel;
    QVariantList m_personModel;
    QHash<QString, QString> m_names;   ///< person key -> name
    QHash<QString, QString> m_alias;   ///< agent handle -> canonical id, so both spellings are one person
    QSet<QString> m_askedNames;        ///< actors the names were already asked again for
    QString m_personId;                ///< the signed-in person
};

} // namespace Taos::ProjectsApp::Activity
