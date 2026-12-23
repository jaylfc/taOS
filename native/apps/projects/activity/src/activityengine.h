// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDateTime>
#include <QObject>
#include <QPointer>
#include <QVariantList>
#include <QMap>
#include <QString>
#include <QTimer>

#include "taosqt/client.h"

namespace Taos::ProjectsApp::Activity {

/// One activity entry after the engine has named the person and the kind.
struct Entry {
    QDateTime day;        ///< Local day this entry belongs to (midnight)
    QDateTime time;       ///< Full timestamp of the event, newest-first within a day
    QString person;       ///< Friendly person name ("Unknown" when the registry cannot resolve it; never an id)
    QString kindWord;     ///< Plain word for the kind (e.g. "Task created")
    QString maybeId;      ///< Plain identifier shown beside the words
    QString cardId;       ///< Card id this event opens on the board, if any
};

/// Fetches a project's activity, groups it by day (newest first), filters by
/// person or kind, and steps the page limit up to 500 on load more.
/// While `active` is false the engine does no work: no fetch, no poll.
class ActivityEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool active READ active WRITE setActive NOTIFY activeChanged)
    Q_PROPERTY(bool loading READ loading NOTIFY loadingChanged)
    Q_PROPERTY(bool empty READ empty NOTIFY emptyChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY errorTextChanged)
    Q_PROPERTY(QVariantList rows READ rows NOTIFY rowsChanged) ///< List<QVariantMap>: day/person/kindWord/maybeId/cardId
    Q_PROPERTY(int limit READ limit WRITE setLimit NOTIFY limitChanged)
    Q_PROPERTY(int maxLimit READ maxLimit CONSTANT)
    Q_PROPERTY(QString filterPerson READ filterPerson WRITE setFilterPerson NOTIFY filterPersonChanged)
    Q_PROPERTY(QString filterKind READ filterKind WRITE setFilterKind NOTIFY filterKindChanged)
    Q_PROPERTY(QVariantList kindModel READ kindModel NOTIFY kindModelChanged)  ///< {kind, word} for the kind filter
    Q_PROPERTY(QVariantList personModel READ personModel NOTIFY personModelChanged) ///< {id, name} for the person filter

public:
    enum { MaxLimit = 500 };

    explicit ActivityEngine(QObject *parent = nullptr);
    ~ActivityEngine() override;

    /// Register ActivityEngine as a QML type (Taos.Projects 1.0) so the Activity
    // tab page can instantiate it. Called once via Q_COREAPP_STARTUP_FUNCTION.
    static void registerTypes();

    bool active() const { return m_active; }
    bool loading() const { return m_inFlight; }
    bool empty() const { return m_rows.isEmpty(); }
    QString errorText() const { return m_errorText; }
    QVariantList rows() const { return m_rows; }
    int limit() const { return m_limit; }
    int maxLimit() const { return MaxLimit; }
    QString filterPerson() const { return m_filterPerson; }
    QString filterKind() const { return m_filterKind; }
    QVariantList kindModel() const { return m_kindModel; }
    QVariantList personModel() const { return m_personModel; }

    void setActive(bool on);
    void setLimit(int limit);
    void setFilterPerson(const QString &id);
    void setFilterKind(const QString &kind);

    /// Fetch the activity for the project. Called initially, on load more, and
    /// on the two-second poll while `active`.
    void fetch();
    /// Raise the limit one step (20 -> 50 -> 100 -> 250 -> 500) and refetch.
    void loadMore();
    /// Set the project whose activity we show; clears and refetches.
    void setProjectId(const QString &id);
    /// Clear all data and reset.
    void clear();
    /// Feed a controller reply directly (used by tests, and by the fetch reply).
    void onReply(const QVariantMap &reply);

signals:
    void activeChanged();
    void loadingChanged();
    void emptyChanged();
    void errorTextChanged();
    void rowsChanged();
    void limitChanged();
    void filterPersonChanged();
    void filterKindChanged();
    void kindModelChanged();
    void personModelChanged();

private Q_SLOTS:
    void onTimeout();

private:
    static QVariantList buildKindModel();
    void buildPersonModel(const QList<Entry> &entries);
    void setErrorText(const QString &text);
    void groupByDay(const QList<Entry> &entries);
    QString kindToWord(QStringView kind) const;
    QString personName(const QVariantMap &entry) const;
    QString plainIdFromPayload(const QVariantMap &payload) const;

    QPointer<Client> m_client;
    bool m_inFlight = false;
    bool m_active = false;
    QString m_errorText;
    int m_limit = 20;           // starts at 20, steps up
    QString m_projectId;
    QString m_filterPerson;
    QString m_filterKind;
    QTimer m_pollTimer;         ///< 2 s poll while active
    QVariantList m_rows;        ///< flattened rows for QML: day separators + entries
    QVariantList m_kindModel;   ///< {kind, word}
    QVariantList m_personModel; ///< {id, name}
    QList<Entry> m_cachedEntries; ///< last fetched entries, for filter re-application
};

} // namespace Taos::ProjectsApp::Activity
