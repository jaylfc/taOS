// SPDX-License-Identifier: AGPL-3.0-or-later
#include "statusicons.h"

#include <QDBusConnectionInterface>
#include <QDBusMessage>
#include <QDBusObjectPath>
#include <QDBusServiceWatcher>
#include <QDBusVariant>
#include <algorithm>

#include "appmenu/menurows.h"
#include "dbusmenuclient.h"
#include "sniitem.h"

namespace {
const QString kName = QStringLiteral("org.kde.StatusNotifierWatcher");
const QString kPath = QStringLiteral("/StatusNotifierWatcher");
constexpr int kMaxItems = 32;
constexpr int kMaxPerProgram = 8;
}  // namespace

StatusIcons::StatusIcons(const QDBusConnection &bus, QObject *parent) : QDBusVirtualObject(parent), m_bus(bus) {
    m_watch = new QDBusServiceWatcher(this);
    m_watch->setConnection(bus);
    m_watch->setWatchMode(QDBusServiceWatcher::WatchForUnregistration);
    connect(m_watch, &QDBusServiceWatcher::serviceUnregistered, this, &StatusIcons::drop);
}

StatusIcons::~StatusIcons() { setActive(false); }

void StatusIcons::setActive(bool active) {
    if (active == m_active) return;
    if (active) {
        if (!m_bus.registerVirtualObject(kPath, this)) return;
        m_active = m_bus.registerService(kName);
        if (!m_active) {
            m_bus.unregisterObject(kPath);
            return;
        }
        // Programs register when they see the watcher appear; a host is announced for those that wait for one.
        m_bus.send(QDBusMessage::createSignal(kPath, kName, QStringLiteral("StatusNotifierHostRegistered")));
    } else {
        m_bus.unregisterService(kName);
        m_bus.unregisterObject(kPath);
        m_active = false;
        const QList<Entry> entries = m_entries;
        m_entries.clear();
        for (const Entry &e : entries) {
            m_watch->removeWatchedService(e.item->service());
            delete e.menu;
            delete e.item;
        }
    }
    emit changed();
}

QString StatusIcons::introspect(const QString &) const {
    return QStringLiteral(
        "<interface name=\"org.kde.StatusNotifierWatcher\">"
        "<method name=\"RegisterStatusNotifierItem\"><arg type=\"s\" direction=\"in\"/></method>"
        "<method name=\"RegisterStatusNotifierHost\"><arg type=\"s\" direction=\"in\"/></method>"
        "<property name=\"RegisteredStatusNotifierItems\" type=\"as\" access=\"read\"/>"
        "<property name=\"IsStatusNotifierHostRegistered\" type=\"b\" access=\"read\"/>"
        "<property name=\"ProtocolVersion\" type=\"i\" access=\"read\"/>"
        "<signal name=\"StatusNotifierItemRegistered\"><arg type=\"s\"/></signal>"
        "<signal name=\"StatusNotifierItemUnregistered\"><arg type=\"s\"/></signal>"
        "<signal name=\"StatusNotifierHostRegistered\"/></interface>");
}

QVariantMap StatusIcons::watcherProperties() const {
    QStringList keys;
    for (const Entry &e : m_entries) keys << e.key;
    return {{QStringLiteral("RegisteredStatusNotifierItems"), keys},
            {QStringLiteral("IsStatusNotifierHostRegistered"), true},
            {QStringLiteral("ProtocolVersion"), 0}};
}

bool StatusIcons::handleMessage(const QDBusMessage &m, const QDBusConnection &) {
    const QString member = m.member();
    if (m.interface() == QLatin1String("org.freedesktop.DBus.Properties")) {
        const QVariantMap all = watcherProperties();
        if (member == QLatin1String("GetAll")) m_bus.send(m.createReply(QVariant(all)));
        else if (member == QLatin1String("Get"))
            m_bus.send(m.createReply(QVariant::fromValue(QDBusVariant(all.value(m.arguments().value(1).toString())))));
        else return false;
        return true;
    }
    if (m.interface() != kName) return false;
    if (member == QLatin1String("RegisterStatusNotifierItem")) add(m.service(), m.arguments().value(0).toString());
    else if (member != QLatin1String("RegisterStatusNotifierHost")) return false;
    m_bus.send(m.createReply());
    return true;
}

// The argument is a bus name (the item is at /StatusNotifierItem) or an object path of the sender.
void StatusIcons::add(const QString &sender, const QString &argument) {
    if (sender.isEmpty() || argument.isEmpty() || argument.size() > 255) return;
    QString path = QStringLiteral("/StatusNotifierItem");
    if (argument.startsWith(QLatin1Char('/'))) {
        path = argument;
    } else if (argument != sender) {
        const QDBusReply<QString> owner = m_bus.interface()->serviceOwner(argument);
        if (!owner.isValid() || owner.value() != sender) return;  // nobody registers somebody else
    }
    const QString key = sender + path;
    int mine = 0;
    for (const Entry &e : std::as_const(m_entries)) {
        if (e.key == key) return;
        mine += e.item->service() == sender;
    }
    if (m_entries.size() >= kMaxItems || mine >= kMaxPerProgram) return;
    Entry e;
    e.key = key;
    e.item = new SniItem(m_bus, sender, path, this);
    connect(e.item, &SniItem::changed, this, [this, key] {
        for (Entry &entry : m_entries) {
            if (entry.key != key) continue;
            if (entry.id.isEmpty()) {
                // A stable id of the program's own, made unique.
                const QString base = entry.item->id().isEmpty() ? QStringLiteral("item") : entry.item->id();
                QString id = base;
                id.replace(QLatin1Char(' '), QLatin1Char('_'));
                const QString stem = id;
                for (int i = 2; this->entry(id); ++i) id = QStringLiteral("%1-%2").arg(stem).arg(i);
                entry.id = id;
            }
            ++entry.revision;
            if (entry.menu && entry.menu->path() != entry.item->menuPath()) {
                delete entry.menu;
                entry.menu = nullptr;
            }
        }
        emit changed();
    });
    m_entries.append(e);
    m_watch->addWatchedService(sender);
    QDBusMessage s = QDBusMessage::createSignal(kPath, kName, QStringLiteral("StatusNotifierItemRegistered"));
    s.setArguments({key});
    m_bus.send(s);
}

void StatusIcons::drop(const QString &service) {
    m_watch->removeWatchedService(service);
    for (int i = int(m_entries.size()) - 1; i >= 0; --i) {
        if (m_entries.at(i).item->service() != service) continue;
        const Entry e = m_entries.takeAt(i);
        QDBusMessage s = QDBusMessage::createSignal(kPath, kName, QStringLiteral("StatusNotifierItemUnregistered"));
        s.setArguments({e.key});
        m_bus.send(s);
        e.item->deleteLater();
        if (e.menu) e.menu->deleteLater();
        emit changed();
        emit gone(e.id);
    }
}

const StatusIcons::Entry *StatusIcons::entry(const QString &id) const {
    for (const Entry &e : m_entries)
        if (!id.isEmpty() && e.id == id) return &e;
    return nullptr;
}

void StatusIcons::refresh() {
    emit changed();
    emit rowsChanged();
}

void StatusIcons::setOrder(const QStringList &order) {
    if (order == m_order) return;
    m_order = order;
    emit changed();
}

QVariantList StatusIcons::items() const {
    if (m_locked()) return {};
    QList<const Entry *> shown;
    for (const Entry &e : m_entries)
        if (e.item->loaded() && !e.item->passive()) shown.append(&e);
    // The person's order first; the rest as they arrived.
    const auto rank = [this](const Entry *e) {
        const qsizetype i = m_order.indexOf(e->id);
        return i < 0 ? m_order.size() : i;
    };
    std::stable_sort(shown.begin(), shown.end(), [&rank](const Entry *a, const Entry *b) { return rank(a) < rank(b); });
    QVariantList out;
    for (const Entry *e : std::as_const(shown)) {
        const QString icon = e->item->icon().isNull()
            ? QString() : QStringLiteral("image://statusicons/%1/%2").arg(e->revision).arg(e->id);
        out.append(QVariantMap{{QStringLiteral("id"), e->id},
                               {QStringLiteral("name"), e->item->name()},
                               {QStringLiteral("description"), e->item->description()},
                               {QStringLiteral("icon"), icon},
                               {QStringLiteral("symbolic"), e->item->symbolic()},
                               {QStringLiteral("attention"), e->item->attention()},
                               {QStringLiteral("hasMenu"), !e->item->menuPath().isEmpty()},
                               {QStringLiteral("itemIsMenu"), e->item->itemIsMenu()}});
    }
    return out;
}

QImage StatusIcons::icon(const QString &id) const {
    const Entry *e = entry(id);
    return e ? e->item->icon() : QImage();
}

void StatusIcons::activate(const QString &id, int x, int y) {
    if (const Entry *e = entry(id); e && !m_locked()) e->item->call(QStringLiteral("Activate"), x, y);
}
void StatusIcons::secondaryActivate(const QString &id, int x, int y) {
    if (const Entry *e = entry(id); e && !m_locked()) e->item->call(QStringLiteral("SecondaryActivate"), x, y);
}
void StatusIcons::contextMenu(const QString &id, int x, int y) {
    if (const Entry *e = entry(id); e && !m_locked()) e->item->call(QStringLiteral("ContextMenu"), x, y);
}

void StatusIcons::openMenu(const QString &id) {
    if (m_locked()) return;
    for (Entry &e : m_entries) {
        if (e.id != id || e.item->menuPath().isEmpty()) continue;
        if (!e.menu) {
            e.menu = new DBusMenuClient(m_bus, e.item->service(), e.item->menuPath(), this);
            connect(e.menu, &DBusMenuClient::modelChanged, this, &StatusIcons::rowsChanged);
        }
        e.menu->aboutToShow(0);
        e.menu->getLayout(0, -1);
    }
}

QVariantList StatusIcons::rows(const QString &id) const {
    const Entry *e = entry(id);
    if (!e || !e->menu || m_locked()) return {};
    return menurows::below(*e->menu->model(), 0);
}

bool StatusIcons::press(const QString &id, const QString &row) {
    const Entry *e = entry(id);
    if (!e || !e->menu || !menurows::pressable(rows(id), row)) return false;
    e->menu->sendEvent(row.mid(2).toInt(), QStringLiteral("clicked"));
    return true;
}
