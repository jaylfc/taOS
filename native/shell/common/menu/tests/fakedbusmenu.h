// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDBusConnection>
#include <QDBusMessage>
#include <QTimer>
#include <QVariant>
#include <QVariantMap>

#include "fakebus.h"
#include "menumodel.h"

class FakeDBusMenuServer : public FakeTree {
public:
    struct EventRecord {
        int id = 0;
        QString eventId;
        QVariant data;
        uint timestamp = 0;
    };

    explicit FakeDBusMenuServer(const QDBusConnection &bus,
                               const QString &service = QStringLiteral("com.example.dbusmenu"),
                               const QString &path = QStringLiteral("/com/example/dbusmenu"))
        : FakeTree(bus) {
        registerDBusMenuTypes();
        m_service = service;
        m_path = path;
        methods[IFACE + QStringLiteral(".GetLayout")] = [this](const QDBusMessage &m) { handleGetLayout(m); };
        methods[IFACE + QStringLiteral(".GetGroupProperties")] = [this](const QDBusMessage &m) { handleGetGroupProperties(m); };
        methods[IFACE + QStringLiteral(".AboutToShow")] = [this](const QDBusMessage &m) { handleAboutToShow(m); };
        methods[IFACE + QStringLiteral(".Event")] = [this](const QDBusMessage &m) { handleEvent(m); };
    }

    void setRevision(uint r) { m_revision = r; }
    uint revision() const { return m_revision; }

    void setChildren(int parentId, const QList<QVariantMap> &items) {
        // remove existing
        m_children.remove(parentId);
        for (QVariantMap m : items) {
            int id = m.contains(QStringLiteral("id")) ? m.value(QStringLiteral("id")).toInt() : ++m_idCounter;
            QVariant ch = m.take(QStringLiteral("children"));
            QVariantMap item = m;
            item.remove(QStringLiteral("id"));
            item.insert(QStringLiteral("id"), id);
            m_children[parentId].append(item);
            if (ch.isValid() && ch.canConvert<QVariantList>()) {
                QList<QVariantMap> kids;
                for (const QVariant &v : ch.toList()) {
                    if (v.canConvert<QVariantMap>()) kids.append(v.toMap());
                }
                if (!kids.isEmpty()) setChildren(id, kids);
            }
        }
    }

    void addItem(int parentId, int id, const QVariantMap &props) {
        QVariantMap m = props;
        m.insert(QStringLiteral("id"), id);
        m_children[parentId].append(m);
    }

    void setAboutToShowDelay(int ms) { m_aboutDelay = ms; }
    void setHangAboutToShow(bool h) { m_hang = h; }

    int aboutToShowCalls() const { return m_aboutCalls; }
    int getLayoutCalls() const { return m_getLayoutCalls; }
    QList<EventRecord> events() const { return m_events; }
    int eventCount() const { return m_events.size(); }

    void emitLayoutUpdated(int parent = 0) {
        ++m_revision;
        emitSignal(m_path, IFACE, QStringLiteral("LayoutUpdated"), {m_revision, parent});
    }

    void emitStorm(int count, int intervalMs = 0) {
        for (int i = 0; i < count; ++i) {
            ++m_revision;
            emitSignal(m_path, IFACE, QStringLiteral("LayoutUpdated"), {m_revision, 0});
            if (intervalMs > 0) {
                // busy-wait not ideal; tests use 0
            }
        }
    }

    QString service() const { return m_service; }
    QString path() const { return m_path; }

private:
    static constexpr const char *IFACE = "com.canonical.dbusmenu";

    void handleGetLayout(const QDBusMessage &m) {
        ++m_getLayoutCalls;
        const QList<QVariant> a = m.arguments();
        int parentId = a.value(0).toInt();
        int depth = a.value(1).toInt();
        // propertyNames ignored
        MenuLayoutItem item = build(parentId, depth);
        QDBusMessage reply = m.createReply();
        reply.setArguments({m_revision, QVariant::fromValue(item)});
        send(reply);
    }

    MenuLayoutItem build(int parentId, int depth) {
        MenuLayoutItem item;
        item.id = parentId;
        // -1 is "all of it" (counted down, so that a menu that contains itself ends).
        if (depth == 0 || depth < -8) return item;
        for (const QVariantMap &pm : m_children.value(parentId)) {
            MenuLayoutItem child;
            child.id = pm.value(QStringLiteral("id")).toInt();
            QVariantMap props = pm;
            props.remove(QStringLiteral("id"));
            props.remove(QStringLiteral("children"));
            child.properties = props;
            if (depth != 1) {
                // recurse for children if available
                if (m_children.contains(child.id)) {
                    MenuLayoutItem sub = build(child.id, depth - 1);
                    child.children = sub.children;
                }
            }
            item.children.append(child);
        }
        return item;
    }

    void handleGetGroupProperties(const QDBusMessage &m) {
        const QList<QVariant> a = m.arguments();
        QList<int> ids;
        if (a.value(0).canConvert<QVariantList>()) {
            for (const QVariant &v : a.value(0).toList()) ids.append(v.toInt());
        }
        // propertyNames ignored
        QDBusArgument arr;
        arr.beginArray(0);
        for (int id : ids) {
            QVariantMap props = findProps(id);
            arr.beginStructure();
            arr << id;
            arr << props;
            arr.endStructure();
        }
        arr.endArray();
        QDBusMessage reply = m.createReply();
        reply.setArguments({QVariant::fromValue(arr)});
        send(reply);
    }

    void handleAboutToShow(const QDBusMessage &m) {
        ++m_aboutCalls;
        int parentId = m.arguments().value(0).toInt();
        if (m_hang) return; // no reply
        if (m_aboutDelay > 0) {
            QDBusMessage msg = m;
            QTimer::singleShot(m_aboutDelay, this, [this, msg]() {
                QDBusMessage r = msg.createReply();
                r.setArguments({true});
                send(r);
            });
        } else {
            QDBusMessage r = m.createReply();
            r.setArguments({true});
            send(r);
        }
    }

    void handleEvent(const QDBusMessage &m) {
        // As a real toolkit does: a call with other argument types finds no method at all.
        if (m.signature() != QLatin1String("isvu")) {
            send(m.createErrorReply(QDBusError::UnknownMethod, QStringLiteral("Event takes isvu, not ") + m.signature()));
            return;
        }
        const QList<QVariant> a = m.arguments();
        EventRecord rec;
        rec.id = a.value(0).toInt();
        rec.eventId = a.value(1).toString();
        rec.data = a.value(2);
        rec.timestamp = a.value(3).toUInt();
        m_events.append(rec);
        QDBusMessage r = m.createReply();
        send(r);
    }

    QVariantMap findProps(int id) const {
        for (auto it = m_children.cbegin(); it != m_children.cend(); ++it) {
            for (const QVariantMap &pm : it.value()) {
                if (pm.value(QStringLiteral("id")).toInt() == id) {
                    QVariantMap props = pm;
                    props.remove(QStringLiteral("id"));
                    props.remove(QStringLiteral("children"));
                    return props;
                }
            }
        }
        return {};
    }

    QString m_service;
    QString m_path;
    uint m_revision = 1;
    QHash<int, QList<QVariantMap>> m_children;
    int m_aboutDelay = 0;
    bool m_hang = false;
    int m_aboutCalls = 0;
    int m_getLayoutCalls = 0;
    int m_idCounter = 0;
    QList<EventRecord> m_events;
};
