// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// The project's canvas elements: what the list route returns, kept in z order,
// plus the live stream that adds, changes and removes them. No UI in it --
// every call goes through the app's client, so it follows the active controller.
// The routes are tinyagentos/routes/project_canvas.py (list_canvas_elements,
// create/update/delete element, canvas/stream); only the project's owner or an
// administrator may read, and an agent needs canvas_read and the member right.
// Unknown kinds are kept and shown as unknown, never as zero.

#include <QJsonArray>
#include <QJsonObject>
#include <QPointer>
#include <QVariantList>
#include <QVariantMap>
#include <functional>

#include "taosqt/client.h"

namespace Taos::ProjectsApp {

/// One element, ready for the outline: plain words only, no raw ids as labels.
struct CanvasRow {
    QString id;
    QString kind;       // the stored kind, unknown kinds included
    QString label;      // the short label from the payload, or the kind itself
    QString author;     // who drew it, or "Unknown"
    qreal x = 0, y = 0, w = 0, h = 0, rotation = 0;
    int zIndex = 0;
    QVariantMap payload;
};

class CanvasEngine : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString projectId READ projectId WRITE setProjectId NOTIFY projectIdChanged)
    /// The element the tabs are scoped to; empty means every element of the project.
    Q_PROPERTY(QString elementId READ elementId WRITE setElementId NOTIFY elementIdChanged)
    /// loading | ready | refused | error
    Q_PROPERTY(QString state READ state NOTIFY stateChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY stateChanged)
    Q_PROPERTY(QVariantList elements READ elements NOTIFY elementsChanged)   // in z order
    Q_PROPERTY(bool live READ live NOTIFY liveChanged)                       // the stream is live
    Q_PROPERTY(bool reconnecting READ reconnecting NOTIFY liveChanged)       // the stream is retrying
    Q_PROPERTY(bool active READ active WRITE setActive NOTIFY activeChanged)                 // the page is on screen: fetch and stream
public:
    explicit CanvasEngine(QObject *parent = nullptr);
    static void registerTypes();
    /// For tests: use this client instead of the default one.
    void setClient(Taos::Client *c) { m_client = c; }

    QString projectId() const { return m_projectId; }
    void setProjectId(const QString &id);
    QString elementId() const { return m_elementId; }
    void setElementId(const QString &id);
    QString state() const { return m_state; }
    QString errorText() const { return m_error; }
    QVariantList elements() const { return m_elements; }
    bool live() const { return m_live; }
    bool reconnecting() const { return m_reconnecting; }
    bool active() const { return m_active; }
    void setActive(bool active);

    Q_INVOKABLE void refresh();       // fetch the list again
    Q_INVOKABLE void openStream();    // open the reconnecting event stream

Q_SIGNALS:
    void projectIdChanged();
    void elementIdChanged();
    void stateChanged();
    void elementsChanged();
    void liveChanged();
    void activeChanged();

private:
    Taos::Client *client() const;
    void setState(const QString &s, const QString &err = {});
    void applyElements(const QJsonArray &rows, int gen);
    void onCanvasEvent(const QString &event, const QString &, const QJsonValue &data);

    QPointer<Taos::Client> m_client;
    QString m_projectId;
    QString m_elementId;
    QString m_state = QStringLiteral("loading");
    QString m_error;
    QVariantList m_elements;
    Taos::EventStream *m_stream = nullptr;
    int m_gen = 0;      ///< bumped on every project or scope switch: late answers are dropped
    bool m_live = false;
    bool m_reconnecting = false;
    bool m_active = false;   ///< the page is on screen: fetch and stream, nothing otherwise
};

} // namespace Taos::ProjectsApp
