// SPDX-License-Identifier: AGPL-3.0-or-later
#include "windowtracker.h"

#include <QDBusConnectionInterface>
#include <QDBusMessage>
#include <QDBusPendingCallWatcher>
#include <QDBusPendingReply>
#include <QDBusServiceWatcher>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>

namespace {
const QString kService = QStringLiteral("org.taos.KWinBridge");
const QString kPath = QStringLiteral("/org/taos/KWinBridge");
constexpr int kMaxWindows = 512;
constexpr int kMaxState = 1024 * 1024;
}  // namespace

WindowTracker::WindowTracker(const QDBusConnection &bus, QObject *parent) : QObject(parent), m_bus(bus) {}

void WindowTracker::start() {
    auto *watch = new QDBusServiceWatcher(kService, m_bus, QDBusServiceWatcher::WatchForOwnerChange, this);
    connect(watch, &QDBusServiceWatcher::serviceOwnerChanged, this, &WindowTracker::onOwnerChanged);
    m_bus.connect(kService, kPath, kService, QStringLiteral("Changed"), this, SLOT(refresh()));
    refresh();
}

void WindowTracker::onOwnerChanged(const QString &, const QString &, const QString &newOwner) {
    if (newOwner.isEmpty()) forget();
    else refresh();
}

void WindowTracker::forget() {
    ++m_asked;  // an answer still on its way belongs to the bridge that is gone
    if (!m_known) return;
    m_known = false;
    m_windows.clear();
    m_desktops.clear();
    emit changed();
}

void WindowTracker::refresh() {
    if (!m_bus.isConnected()) return;
    const quint64 asked = ++m_asked;
    const QDBusMessage m = QDBusMessage::createMethodCall(kService, kPath, kService, QStringLiteral("Get"));
    auto *w = new QDBusPendingCallWatcher(m_bus.asyncCall(m, 3000), this);
    connect(w, &QDBusPendingCallWatcher::finished, this, [this, w, asked] {
        w->deleteLater();
        const QDBusPendingReply<QString> r = *w;
        if (asked != m_asked) return;  // a newer question is on its way
        bool ok = false;
        const QList<TrackedWindow> list = r.isError() ? QList<TrackedWindow>() : parse(r.value().toUtf8(), &ok);
        if (!ok) {
            forget();
            return;
        }
        m_windows = list;
        m_desktops = parseDesktops(r.value().toUtf8());
        m_known = true;
        emit changed();
    });
}

QList<TrackedWindow> WindowTracker::parse(const QByteArray &json, bool *ok) {
    QList<TrackedWindow> out;
    const QJsonDocument doc = json.size() <= kMaxState ? QJsonDocument::fromJson(json) : QJsonDocument();
    const bool good = doc.isObject() && doc.object().value(QStringLiteral("windows")).isArray();
    if (ok) *ok = good;
    if (!good) return out;
    const QJsonArray list = doc.object().value(QStringLiteral("windows")).toArray();
    for (const QJsonValue &v : list) {
        const QJsonObject o = v.toObject();
        TrackedWindow w;
        w.uuid = o.value(QStringLiteral("uuid")).toString();
        if (w.uuid.isEmpty()) continue;
        w.appId = o.value(QStringLiteral("app_id")).toString().left(256);
        w.resClass = o.value(QStringLiteral("res_class")).toString().left(256);
        w.location = o.value(QStringLiteral("location")).toString();
        w.output = o.value(QStringLiteral("output")).toString();
        w.pid = o.value(QStringLiteral("pid")).toInteger();
        w.focused = o.value(QStringLiteral("focused")).toBool();
        w.dialog = o.value(QStringLiteral("dialog")).toBool();
        // "no_capture" is the bridge's name for a window that asks not to be captured (KWin's excludeFromCapture).
        w.isPrivate = o.value(QStringLiteral("private")).toBool() || o.value(QStringLiteral("no_capture")).toBool();
        out.append(w);
        if (out.size() >= kMaxWindows) break;
    }
    return out;
}

// The bridge's "spaces": the virtual desktops, in their order. Read only after parse() took the whole answer.
QList<TrackedDesktop> WindowTracker::parseDesktops(const QByteArray &json) {
    QList<TrackedDesktop> out;
    const QJsonArray list = QJsonDocument::fromJson(json).object().value(QStringLiteral("spaces")).toArray();
    for (const QJsonValue &v : list) {
        const QJsonObject o = v.toObject();
        const TrackedDesktop d{o.value(QStringLiteral("id")).toString().left(128),
                               o.value(QStringLiteral("name")).toString().left(128)};
        if (!d.id.isEmpty()) out.append(d);
    }
    return out;
}

std::optional<TrackedWindow> WindowTracker::focused() const {
    for (const TrackedWindow &w : m_windows)
        if (w.focused) return w;
    return std::nullopt;
}

void WindowTracker::verb(const QString &name, const QString &uuid) {
    QDBusMessage m = QDBusMessage::createMethodCall(kService, kPath, kService, QStringLiteral("Verb"));
    m.setArguments({name, uuid, QString()});
    m_bus.asyncCall(m, 3000);
}
