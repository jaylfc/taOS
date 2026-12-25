// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Settings for one project: name, description, archive, delete, and the archived list. No UI in it.
// Every call goes through the app's client, so it follows the active controller. Routes mirror
// tinyagentos/routes/projects.py (PATCH /api/projects/{id}, POST .../archive, POST .../unarchive,
// DELETE .../projects/{id}) and the active/archived list.
#include <QJsonObject>
#include <QPointer>
#include <QStringList>
#include <QVariantList>
#include <QVariantMap>

#include "taosqt/client.h"

namespace Taos::ProjectsApp {

class SettingsEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString projectId READ projectId WRITE setProjectId NOTIFY projectIdChanged)
    Q_PROPERTY(bool active READ active WRITE setActive NOTIFY activeChanged)
    // loading | ready | error
    Q_PROPERTY(QString state READ state NOTIFY stateChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY stateChanged)
    Q_PROPERTY(QString name READ name WRITE setName NOTIFY fieldsChanged)
    Q_PROPERTY(QString savedName READ savedName NOTIFY fieldsChanged) // the name the controller has
    Q_PROPERTY(QString description READ description WRITE setDescription NOTIFY fieldsChanged)
    Q_PROPERTY(QString slug READ slug NOTIFY projectChanged)
    Q_PROPERTY(QString projectCode READ projectCode NOTIFY projectChanged)
    Q_PROPERTY(bool dirty READ dirty NOTIFY fieldsChanged)
    Q_PROPERTY(bool nameDirty READ nameDirty NOTIFY fieldsChanged)
    Q_PROPERTY(bool descriptionDirty READ descriptionDirty NOTIFY fieldsChanged)
    Q_PROPERTY(bool busy READ busy NOTIFY busyChanged)
    Q_PROPERTY(QString nameError READ nameError NOTIFY errorsChanged)
    Q_PROPERTY(QStringList nameSuggestions READ nameSuggestions NOTIFY errorsChanged)
    Q_PROPERTY(QString descriptionError READ descriptionError NOTIFY errorsChanged)
    Q_PROPERTY(QString actionError READ actionError NOTIFY errorsChanged)
    Q_PROPERTY(QString archivedState READ archivedState NOTIFY archivedChanged)
    Q_PROPERTY(QString archivedError READ archivedError NOTIFY archivedChanged)
    Q_PROPERTY(QVariantList archivedProjects READ archivedProjects NOTIFY archivedChanged)
    Q_PROPERTY(bool archivedBusy READ archivedBusy NOTIFY archivedChanged)
public:
    explicit SettingsEngine(QObject *parent = nullptr);
    static void registerTypes();
    void setClient(Taos::Client *c) { m_client = c; }

    QString projectId() const { return m_projectId; }
    void setProjectId(const QString &id);
    bool active() const { return m_active; }
    void setActive(bool a);
    QString state() const { return m_state; }
    QString errorText() const { return m_error; }
    QString name() const { return m_name; }
    void setName(const QString &name);
    QString savedName() const { return m_savedName; }
    QString description() const { return m_description; }
    void setDescription(const QString &description);
    QString slug() const { return m_slug; }
    QString projectCode() const { return m_projectCode; }
    bool dirty() const { return nameDirty() || descriptionDirty(); }
    bool nameDirty() const { return m_name != m_savedName; }
    bool descriptionDirty() const { return m_description != m_savedDescription; }
    bool busy() const { return m_busy; }
    QString nameError() const { return m_nameError; }
    QStringList nameSuggestions() const { return m_nameSuggestions; }
    QString descriptionError() const { return m_descriptionError; }
    QString actionError() const { return m_actionError; }
    QString archivedState() const { return m_archivedState; }
    QString archivedError() const { return m_archivedError; }
    QVariantList archivedProjects() const { return m_archived; }
    bool archivedBusy() const { return m_archivedBusy; }

    Q_INVOKABLE void refresh();
    Q_INVOKABLE void save();
    Q_INVOKABLE void undo();
    Q_INVOKABLE void archiveProject();
    Q_INVOKABLE void deleteProject(const QString &typedName);
    Q_INVOKABLE void loadArchived();
    Q_INVOKABLE void unarchiveProject(const QString &id);
    Q_INVOKABLE void clearActionError();

Q_SIGNALS:
    void projectIdChanged();
    void activeChanged();
    void stateChanged();
    void projectChanged();
    void fieldsChanged();
    void busyChanged();
    void errorsChanged();
    void archivedChanged();
    void projectSaved();
    // Also sent when the person has opened another project meanwhile: the list must follow.
    void projectArchived(const QString &id);
    void projectDeleted(const QString &id);
    void projectUnarchived(const QString &id);

private:
    Taos::Client *client() const;
    void setState(const QString &s, const QString &err = {});
    void setBusy(bool b);
    void clearErrors();
    void applyProject(const QJsonObject &o);
    void applyArchived(const QJsonArray &items);

    QPointer<Taos::Client> m_client;
    QString m_projectId;
    bool m_active = false;
    QString m_state = QStringLiteral("loading");
    QString m_error;
    QString m_name;
    QString m_description;
    QString m_savedName;
    QString m_savedDescription;
    QString m_slug;
    QString m_projectCode;
    bool m_busy = false;
    QString m_nameError;
    QStringList m_nameSuggestions;
    QString m_descriptionError;
    QString m_actionError;
    QString m_archivedState = QStringLiteral("loading");
    QString m_archivedError;
    QVariantList m_archived;
    bool m_archivedBusy = false;
    int m_gen = 0;
    int m_saveGen = 0;
    int m_archivedGen = 0;
};

} // namespace Taos::ProjectsApp
