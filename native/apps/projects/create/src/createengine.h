// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The new project form, with no UI in it: the short name made from the name, the one POST /api/projects, and
// each refusal put where it belongs (routes/projects.py create_project). The call goes through the app's
// client, so it follows the active controller.
#include <QJsonObject>
#include <QPointer>
#include <QStringList>
#include <QVariantMap>

#include "taosqt/client.h"

namespace Taos::ProjectsApp {

class CreateEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString name READ name WRITE setName NOTIFY nameChanged)
    /// The short name: follows the name until the person types one of their own.
    Q_PROPERTY(QString slug READ slug WRITE setSlug NOTIFY slugChanged)
    Q_PROPERTY(QString description READ description WRITE setDescription NOTIFY descriptionChanged)
    Q_PROPERTY(bool busy READ busy NOTIFY stateChanged)
    Q_PROPERTY(bool canSubmit READ canSubmit NOTIFY stateChanged)
    Q_PROPERTY(QString nameError READ nameError NOTIFY stateChanged)
    Q_PROPERTY(QString slugError READ slugError NOTIFY stateChanged)
    /// A refusal that belongs to no one field.
    Q_PROPERTY(QString formError READ formError NOTIFY stateChanged)
    Q_PROPERTY(QStringList nameSuggestions READ nameSuggestions NOTIFY stateChanged)
    Q_PROPERTY(QStringList slugSuggestions READ slugSuggestions NOTIFY stateChanged)
public:
    explicit CreateEngine(QObject *parent = nullptr);
    static void registerTypes();
    /// For tests: use this client instead of the default one.
    void setClient(Taos::Client *c) { m_client = c; }

    QString name() const { return m_name; }
    void setName(const QString &name);
    QString slug() const { return m_slug; }
    void setSlug(const QString &slug);
    QString description() const { return m_description; }
    void setDescription(const QString &text);
    bool busy() const { return m_busy; }
    bool canSubmit() const { return !m_busy && !m_name.trimmed().isEmpty(); }
    QString nameError() const { return m_nameError; }
    QString slugError() const { return m_slugError; }
    QString formError() const { return m_formError; }
    QStringList nameSuggestions() const { return m_nameSuggestions; }
    QStringList slugSuggestions() const { return m_slugSuggestions; }

    /// Lowercase Latin letters and numbers, one dash between words, at most 63 characters. Empty when the name
    /// has no Latin letter or number.
    static QString slugFor(const QString &name);

    Q_INVOKABLE void submit();
    /// An empty form. An answer still on its way is dropped.
    Q_INVOKABLE void reset();

Q_SIGNALS:
    void nameChanged();
    void slugChanged();
    void descriptionChanged();
    void stateChanged();
    /// The project exists: `project` is the controller's row.
    void created(const QVariantMap &project);

private:
    Taos::Client *client() const;
    void refused(const Taos::Error &e);
    void clearNameRefusal();
    void clearSlugRefusal();

    QPointer<Taos::Client> m_client;
    QString m_name, m_slug, m_description, m_nameError, m_slugError, m_formError;
    QStringList m_nameSuggestions, m_slugSuggestions;
    bool m_slugTyped = false;
    bool m_busy = false;
    int m_gen = 0;
};

} // namespace Taos::ProjectsApp
