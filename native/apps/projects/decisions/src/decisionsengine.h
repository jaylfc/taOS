// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// DecisionsEngine: the service behind the Projects Decisions tab. It reads
// /api/decisions?project_id=&limit=200 (no status filter; this tab owns that
// route shape) and exposes the rows ordered for the tab: pending, then
// answered, then expired, then superseded, then withdrawn. It holds no state
// the controller would not also hold. "Answer in Decisions" is launched through
// an injected launcher so tests never start a real program.
#include <QJsonObject>
#include <QObject>
#include <QPointer>
#include <QHash>
#include <QJsonArray>
#include <QStringList>
#include <QVariantList>
#include <functional>

#include "taosqt/client.h"
#include "taosqt/eventstream.h"
#include "taosqt/jsonmodel.h"

namespace Taos::ProjectsApp {

class DecisionsEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(Taos::Client *client READ client WRITE setClient NOTIFY clientChanged)
    Q_PROPERTY(QString projectId READ projectId WRITE setProjectId NOTIFY projectIdChanged)
    Q_PROPERTY(bool active READ active WRITE setActive NOTIFY activeChanged)
    Q_PROPERTY(bool loading READ loading NOTIFY loadingChanged)
    // none | loading | ready | empty | refused | error
    Q_PROPERTY(QString state READ state NOTIFY stateChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY stateChanged)
    Q_PROPERTY(QString actionError READ actionError NOTIFY actionErrorChanged)
    // set when a refresh failed while rows are shown; the rows stay, and the tab shows this one line
    Q_PROPERTY(QString refreshError READ refreshError NOTIFY refreshErrorChanged)
    Q_PROPERTY(bool limitReached READ limitReached NOTIFY limitReachedChanged)
    Q_PROPERTY(int revision READ revision NOTIFY revisionChanged)
    Q_PROPERTY(Taos::JsonListModel *model READ model CONSTANT)
public:
    enum Roles { RowRole = Qt::UserRole + 300 };
    Q_ENUM(Roles)

    using Launcher = std::function<bool(const QString &program, const QStringList &args, QString *error)>;

    explicit DecisionsEngine(QObject *parent = nullptr);
    static void registerTypes();

    Taos::Client *client() const;
    void setClient(Taos::Client *c);
    QString projectId() const { return m_projectId; }
    void setProjectId(const QString &id);
    bool active() const { return m_active; }
    void setActive(bool on);
    bool loading() const { return m_loading; }
    QString state() const { return m_state; }
    QString errorText() const { return m_error; }
    QString actionError() const { return m_actionError; }
    QString refreshError() const { return m_refreshError; }
    bool limitReached() const { return m_limitReached; }
    int revision() const { return m_revision; }
    Taos::JsonListModel *model() const { return m_model; }

    void setLauncher(Launcher fn) { m_launcher = std::move(fn); }

public Q_SLOTS:
    void refresh();
    /// Start the Decisions app on the pending tab. Returns false and sets
    /// actionError when it cannot be started.
    bool openInDecisions();
    void clearActionError() { setActionError({}); }

Q_SIGNALS:
    void clientChanged();
    void projectIdChanged();
    void activeChanged();
    void loadingChanged();
    void stateChanged();
    void actionErrorChanged();
    void refreshErrorChanged();
    void limitReachedChanged();
    void revisionChanged();

private:
    void attachStream();
    void detachStream();
    void applyRows(const QJsonArray &rows);
    void setLoading(bool on);
    void setState(const QString &s, const QString &err = {});
    void setActionError(const QString &e);
    void setRefreshError(const QString &e);
    static QString plainError(const Taos::Error &e);
    static QString answerText(const QJsonObject &d);
    static int statusRank(const QString &status);
    QString displayHandle(const QString &fromAgent) const;
    QString personName(const QString &who) const;
    QString personWord(const QString &who) const;
    static bool looksLikeId(const QString &who);
    void fetchNames();
    static double stampOf(const QJsonObject &d);

    QPointer<Taos::Client> m_client;
    QString m_projectId;
    bool m_active = false;
    bool m_loading = false;
    QString m_state = QStringLiteral("none");
    QString m_error;
    QString m_actionError;
    QString m_refreshError;
    bool m_limitReached = false;
    int m_gen = 0;
    int m_revision = 0;
    Taos::JsonListModel *m_model = nullptr;
    QJsonArray m_rawRows;
    // canonical id or handle (without @) to the name the registry gives
    QHash<QString, QString> m_names;
    QPointer<Taos::EventStream> m_stream;
    QPointer<Taos::Client> m_attachedClient;
    Launcher m_launcher;
    
public:
    ~DecisionsEngine();
};

} // namespace Taos::ProjectsApp
