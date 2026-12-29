// SPDX-License-Identifier: AGPL-3.0-or-later
#include "menuexporter.h"

#include <QDBusMessage>
#include <QDBusMetaType>
#include <QDBusPendingCallWatcher>
#include <QDBusServiceWatcher>
#include <QKeyEvent>

#include "menumodel.h"

namespace {
const QString kIface = QStringLiteral("com.canonical.dbusmenu");
const QString kRegistrar = QStringLiteral("org.taos.AppMenu.Registrar");  // our own: see MenuRegistrar
const QString kInterface = QStringLiteral("com.canonical.AppMenu.Registrar");
const QString kRegistrarPath = QStringLiteral("/com/canonical/AppMenu/Registrar");

// "Ctrl+Shift+Z" as the dbusmenu "aas": one list of keys per chord.
QList<QStringList> chord(QString text) {
    if (text.isEmpty()) return {};
    text.replace(QStringLiteral("Ctrl+"), QStringLiteral("Control+"));
    return {text.split(QLatin1Char('+'), Qt::SkipEmptyParts)};
}
}  // namespace

MenuExporter::MenuExporter(const QDBusConnection &bus, QObject *parent) : QDBusVirtualObject(parent), m_bus(bus) {
    registerDBusMenuTypes();
    qDBusRegisterMetaType<QList<QStringList>>();
    static int count = 0;
    m_path = QStringLiteral("/org/taos/AppMenu/%1").arg(++count);
    m_bus.registerVirtualObject(m_path, this);
    auto *watch = new QDBusServiceWatcher(kRegistrar, m_bus, QDBusServiceWatcher::WatchForOwnerChange, this);
    connect(watch, &QDBusServiceWatcher::serviceOwnerChanged, this,
            [this](const QString &, const QString &, const QString &owner) {
                m_barOwner = owner;
                if (owner.isEmpty()) { m_announced = false; setShown(false); }
                else announce();
            });
    m_bus.connect(kRegistrar, kRegistrarPath, kInterface, QStringLiteral("Shown"), this,
                  SLOT(barShows(QDBusObjectPath,bool)));
    // Is the bar already there?
    QDBusMessage ask = QDBusMessage::createMethodCall(QStringLiteral("org.freedesktop.DBus"), QStringLiteral("/"),
                                                      QStringLiteral("org.freedesktop.DBus"), QStringLiteral("GetNameOwner"));
    ask.setArguments({kRegistrar});
    auto *w = new QDBusPendingCallWatcher(m_bus.asyncCall(ask, 3000), this);
    connect(w, &QDBusPendingCallWatcher::finished, this, [this, w] {
        w->deleteLater();
        const QDBusMessage r = w->reply();
        if (r.type() != QDBusMessage::ReplyMessage || !m_barOwner.isEmpty()) return;
        m_barOwner = r.arguments().value(0).toString();
        announce();
    });
}

MenuExporter::~MenuExporter() {
    withdraw();
    m_bus.unregisterObject(m_path);
}

void MenuExporter::withdraw() {
    setShown(false);
    if (!m_announced) return;
    m_announced = false;
    QDBusMessage m = QDBusMessage::createMethodCall(kRegistrar, kRegistrarPath, kInterface, QStringLiteral("UnregisterMenu"));
    m.setArguments({QVariant::fromValue(QDBusObjectPath(m_path))});
    m_bus.asyncCall(m);
}

void MenuExporter::announce() {
    if (m_barOwner.isEmpty() || m_menus.isEmpty()) return;
    QDBusMessage m = QDBusMessage::createMethodCall(kRegistrar, kRegistrarPath, kInterface, QStringLiteral("RegisterWindow"));
    m.setArguments({uint(0), QVariant::fromValue(QDBusObjectPath(m_path))});
    m_announced = true;
    m_bus.asyncCall(m, 3000);  // the answer is barShows: taking the menu is not yet drawing it
}

void MenuExporter::barShows(const QDBusObjectPath &path, bool drawn) {
    if (path.path() == m_path) setShown(drawn && !m_barOwner.isEmpty());
}

void MenuExporter::setShown(bool shown) {
    if (shown == m_shown) return;
    m_shown = shown;
    emit shownInBarChanged();
}

void MenuExporter::setMenus(const QVariantList &menus) {
    if (menus == m_menus) return;
    const bool first = m_menus.isEmpty();
    m_menus = menus;
    emit menusChanged();
    QDBusMessage s = QDBusMessage::createSignal(m_path, kIface, QStringLiteral("LayoutUpdated"));
    s.setArguments({++m_revision, 0});
    m_bus.send(s);
    if (first) announce();
}

void MenuExporter::focusBar() {
    if (m_shown) m_bus.asyncCall(QDBusMessage::createMethodCall(kRegistrar, kRegistrarPath, kInterface, QStringLiteral("FocusMenu")));
}

int MenuExporter::numberFor(const QString &id) {
    auto it = m_numbers.find(id);
    if (it == m_numbers.end()) it = m_numbers.insert(id, int(m_numbers.size()) + 1);
    return it.value();
}

QString MenuExporter::introspect(const QString &) const {
    return QStringLiteral("<interface name=\"com.canonical.dbusmenu\"/>");
}

// One row (or menu) and everything below it.
static MenuLayoutItem layout(const QVariantMap &row, const std::function<int(const QString &)> &number) {
    MenuLayoutItem item;
    if (row.value(QStringLiteral("separator")).toBool()) {
        item.id = number(QStringLiteral("separator:%1").arg(row.value(QStringLiteral("at")).toString()));
        item.properties.insert(QStringLiteral("type"), QStringLiteral("separator"));
        return item;
    }
    item.id = number(row.value(QStringLiteral("id")).toString());
    QString label = row.value(QStringLiteral("text")).toString();
    label.replace(QLatin1Char('_'), QStringLiteral("__"));
    item.properties.insert(QStringLiteral("label"), label);
    if (!row.value(QStringLiteral("enabled"), true).toBool()) {
        item.properties.insert(QStringLiteral("enabled"), false);
        item.properties.insert(QStringLiteral("accessible-desc"), row.value(QStringLiteral("reason")).toString());
    }
    if (row.contains(QStringLiteral("check"))) {
        item.properties.insert(QStringLiteral("toggle-type"), QStringLiteral("checkmark"));
        item.properties.insert(QStringLiteral("toggle-state"), row.value(QStringLiteral("checked")).toBool() ? 1 : 0);
    }
    const QList<QStringList> keys = chord(row.value(QStringLiteral("shortcut")).toString());
    if (!keys.isEmpty()) item.properties.insert(QStringLiteral("shortcut"), QVariant::fromValue(keys));
    const QVariantList items = row.value(QStringLiteral("items")).toList();
    if (!items.isEmpty()) item.properties.insert(QStringLiteral("children-display"), QStringLiteral("submenu"));
    int at = 0;
    for (const QVariant &v : items) {
        QVariantMap child = v.toMap();
        child.insert(QStringLiteral("at"), QStringLiteral("%1.%2").arg(item.id).arg(++at));
        item.children << layout(child, number);
    }
    return item;
}

static const MenuLayoutItem *find(const MenuLayoutItem &in, int id) {
    if (in.id == id) return &in;
    for (const MenuLayoutItem &c : in.children)
        if (const MenuLayoutItem *f = find(c, id)) return f;
    return nullptr;
}

bool MenuExporter::handleMessage(const QDBusMessage &m, const QDBusConnection &) {
    if (m.interface() != kIface) return false;
    const auto number = [this](const QString &id) { return numberFor(id); };
    MenuLayoutItem root;
    for (const QVariant &v : std::as_const(m_menus)) root.children << layout(v.toMap(), number);
    root.properties.insert(QStringLiteral("children-display"), QStringLiteral("submenu"));
    const QString member = m.member();
    if (member == QLatin1String("GetLayout")) {
        const MenuLayoutItem *at = find(root, m.arguments().value(0).toInt());
        m_bus.send(m.createReply({m_revision, QVariant::fromValue(at ? *at : MenuLayoutItem())}));
    } else if (member == QLatin1String("AboutToShow")) {
        m_bus.send(m.createReply(false));
    } else if (member == QLatin1String("Event")) {
        const int id = m.arguments().value(0).toInt();
        const MenuLayoutItem *at = find(root, id);
        // Only the bar presses, only "clicked", only a row that is there and enabled.
        if (at && m.service() == m_barOwner && m.arguments().value(1).toString() == QLatin1String("clicked")
            && at->children.isEmpty() && at->properties.value(QStringLiteral("enabled"), true).toBool()) {
            const QString name = m_numbers.key(id);
            QMetaObject::invokeMethod(this, [this, name] { emit triggered(name); }, Qt::QueuedConnection);
        }
        m_bus.send(m.createReply());
    } else {
        return false;
    }
    return true;
}

void MenuExporter::watchKeys(QObject *window) {
    if (window) window->installEventFilter(this);
}

// F10 alone, or Alt pressed and released with nothing in between. Nothing is ever eaten.
bool MenuExporter::eventFilter(QObject *, QEvent *event) {
    const QEvent::Type type = event->type();
    if (type == QEvent::Hide) withdraw();
    else if (type == QEvent::Show && !m_announced) announce();
    if (type == QEvent::MouseButtonPress || type == QEvent::Wheel || type == QEvent::FocusOut) m_altAlone = false;
    if (type != QEvent::KeyPress && type != QEvent::KeyRelease) return false;
    const auto *key = static_cast<QKeyEvent *>(event);
    if (key->key() == Qt::Key_Alt) {
        if (type == QEvent::KeyPress) {
            m_altAlone = !(key->modifiers() & (Qt::ControlModifier | Qt::ShiftModifier | Qt::MetaModifier));
        } else if (m_altAlone) {
            m_altAlone = false;
            emit menuKey();
        }
        return false;
    }
    m_altAlone = false;
    if (type == QEvent::KeyPress && key->key() == Qt::Key_F10 && !key->isAutoRepeat() && key->modifiers() == Qt::NoModifier)
        emit menuKey();
    return false;
}
