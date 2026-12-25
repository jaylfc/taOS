// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The Elements engine: manages project elements (code, website, docs, etc.)
// Routes: GET/POST/PATCH/DELETE /api/projects/{id}/elements
// Follows the MembersEngine pattern: projectId, state, generation counter,
// setClient for tests, errorWords
#include <QJsonArray>
#include <QPointer>
#include <QVariantList>
#include <QVariantMap>
#include <functional>

#include "taosqt/client.h"

namespace Taos::ProjectsApp {

class ElementsEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString projectId READ projectId WRITE setProjectId NOTIFY projectIdChanged)
    /// loading | ready | refused | error
    Q_PROPERTY(QString state READ state NOTIFY stateChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY stateChanged)
    Q_PROPERTY(bool canManage READ canManage NOTIFY stateChanged)
    Q_PROPERTY(QVariantList elements READ elements NOTIFY elementsChanged)
    Q_PROPERTY(QVariantList openTasks READ openTasks NOTIFY countsChanged)
    Q_PROPERTY(QVariantList totalTasks READ totalTasks NOTIFY countsChanged)
    Q_PROPERTY(QString countsError READ countsError NOTIFY countsChanged)
public:
    explicit ElementsEngine(QObject *parent = nullptr);
    static void registerTypes();
    /// For tests: use this client instead of the default one.
    void setClient(Taos::Client *c) { m_client = c; }

    QString projectId() const { return m_projectId; }
    void setProjectId(const QString &id);
    QString state() const { return m_state; }
    QString errorText() const { return m_error; }
    bool canManage() const { return m_canManage; }
    QVariantList elements() const { return m_elements; }
    QVariantList openTasks() const { return m_openTasks; }
    QVariantList totalTasks() const { return m_totalTasks; }
    QString countsError() const { return m_countsError; }

    Q_INVOKABLE void refresh();
    Q_INVOKABLE void createElement(const QString &projectId, const QString &name,
                                   const QString &slug, const QString &type,
                                   const QString &description, const QString &assigneeId);
    Q_INVOKABLE void updateElement(const QString &elementId, const QString &name,
                                   const QString &type, const QString &description,
                                   const QString &assigneeId);
    Q_INVOKABLE void archiveElement(const QString &elementId);
    Q_INVOKABLE void deleteElement(const QString &elementId);

Q_SIGNALS:
    void projectIdChanged();
    void stateChanged();
    void elementsChanged();
    void countsChanged();
    void countsErrorChanged();

private:
    Taos::Client *client() const;
    void setState(const QString &s, const QString &err = {});
    void fetchElements(int gen);
    void applyElements(const QJsonArray &rows);
    QString kindLabel(const QString &kind);

    QPointer<Taos::Client> m_client;
    QString m_projectId;
    QString m_state = QStringLiteral("loading");
    QString m_error;
    bool m_canManage = false;
    QVariantList m_elements;
    QVariantList m_openTasks;
    QVariantList m_totalTasks;
    QString m_countsError;
    int m_gen = 0;
};

} // namespace Taos::ProjectsApp