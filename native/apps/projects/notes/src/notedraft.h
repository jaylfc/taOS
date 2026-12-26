// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The unsaved note being written. It knows what was opened and whether the person has changed it.
// No UI, no network: the editor shows it and the engine decides when to save.
#include <QObject>
#include <QString>
#include <QVariantMap>

namespace Taos::ProjectsApp {

class NoteDraft : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString noteId READ noteId NOTIFY changed)
    Q_PROPERTY(QString title READ title WRITE setTitle NOTIFY changed)
    Q_PROPERTY(QString body READ body WRITE setBody NOTIFY changed)
    Q_PROPERTY(bool dirty READ dirty NOTIFY changed)
    Q_PROPERTY(bool editingExisting READ editingExisting NOTIFY changed)
    Q_PROPERTY(double openedUpdatedAt READ openedUpdatedAt NOTIFY changed)
public:
    explicit NoteDraft(QObject *parent = nullptr);

    QString noteId() const { return m_noteId; }
    QString title() const { return m_title; }
    QString body() const { return m_body; }
    bool dirty() const { return m_title != m_originalTitle || m_body != m_originalBody; }
    bool editingExisting() const { return !m_noteId.isEmpty(); }
    double openedUpdatedAt() const { return m_openedUpdatedAt; }

    void setTitle(const QString &s);
    void setBody(const QString &s);

    // Start a fresh note.
    Q_INVOKABLE void beginNew();
    // Start editing an existing note as it was when opened.
    Q_INVOKABLE void beginEdit(const QVariantMap &note);
    // The draft was saved: it is now clean, based on the saved note.
    Q_INVOKABLE void markSaved(const QVariantMap &note);
    // Drop the draft completely.
    Q_INVOKABLE void clear();

Q_SIGNALS:
    void changed();

private:
    void setAll(const QString &noteId, const QString &title, const QString &body, double openedUpdatedAt);

    QString m_noteId;
    QString m_title;
    QString m_body;
    QString m_originalTitle;
    QString m_originalBody;
    double m_openedUpdatedAt = 0;
};

} // namespace Taos::ProjectsApp
