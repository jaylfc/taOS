// SPDX-License-Identifier: AGPL-3.0-or-later
#include "sniitem.h"

#include <QDBusArgument>
#include <QDBusMessage>
#include <QDBusObjectPath>
#include <QDBusPendingCallWatcher>
#include <QDBusPendingReply>
#include <QFileInfo>
#include <QIcon>
#include <QtEndian>

#include "appmenu/appinfo.h"
#include "menucaps.h"

namespace {
const QString kIface = QStringLiteral("org.kde.StatusNotifierItem");
constexpr int kIconSide = 32;

QString text(const QVariant &v, int max) { return appinfo::plain(MenuCaps::stripControlAndMarkup(v.toString().left(4096)), max); }
}  // namespace

SniItem::SniItem(const QDBusConnection &bus, const QString &service, const QString &path, QObject *parent)
    : QObject(parent), m_bus(bus), m_service(service), m_path(path) {
    m_pause.setSingleShot(true);
    m_pause.setInterval(250);  // at most four reads a second, however often the program signals
    connect(&m_pause, &QTimer::timeout, this, &SniItem::fetch);
    for (const char *name : {"NewIcon", "NewAttentionIcon", "NewOverlayIcon", "NewStatus", "NewTitle", "NewToolTip", "NewMenu"})
        m_bus.connect(service, path, kIface, QLatin1String(name), this, SLOT(later()));
    fetch();
}

void SniItem::later() {
    if (!m_pause.isActive()) m_pause.start();
}

void SniItem::fetch() {
    QDBusMessage m = QDBusMessage::createMethodCall(m_service, m_path, QStringLiteral("org.freedesktop.DBus.Properties"),
                                                    QStringLiteral("GetAll"));
    m.setArguments({kIface});
    auto *w = new QDBusPendingCallWatcher(m_bus.asyncCall(m, 2000), this);
    connect(w, &QDBusPendingCallWatcher::finished, this, [this, w] {
        w->deleteLater();
        const QDBusPendingReply<QVariantMap> r = *w;
        if (!r.isError()) apply(r.value());
    });
}

void SniItem::apply(const QVariantMap &p) {
    m_id = text(p.value(QStringLiteral("Id")), 64);
    m_status = p.value(QStringLiteral("Status")).toString().left(32);
    m_itemIsMenu = p.value(QStringLiteral("ItemIsMenu")).toBool();
    const QString menu = p.value(QStringLiteral("Menu")).value<QDBusObjectPath>().path();
    m_menu = menu.size() <= 256 && menu != QLatin1String("/") && menu != QLatin1String("/NO_DBUSMENU") ? menu : QString();

    // ToolTip is (icon name, pictures, title, text); only the two strings are used.
    QString tipTitle, tipText;
    const QDBusArgument tip = p.value(QStringLiteral("ToolTip")).value<QDBusArgument>();
    if (tip.currentSignature() == QLatin1String("(sa(iiay)ss)")) {
        QString iconName, title, body;
        tip.beginStructure();
        tip >> iconName;
        tip.beginArray();
        while (!tip.atEnd()) {
            int width = 0, height = 0;
            QByteArray data;
            tip.beginStructure();
            tip >> width >> height >> data;
            tip.endStructure();
        }
        tip.endArray();
        tip >> title >> body;
        tip.endStructure();
        tipTitle = text(title, 64);
        tipText = text(body, 256);
    }
    const QString title = text(p.value(QStringLiteral("Title")), 64);
    m_name = !tipTitle.isEmpty() ? tipTitle : !title.isEmpty() ? title : m_id;
    m_description = tipText;

    const QString prefix = attention() ? QStringLiteral("Attention") : QString();
    const QString theme = p.value(QStringLiteral("IconThemePath")).toString();
    // The named icon, else the pictures sent; only a named one can be a "-symbolic" shape.
    const auto load = [&](const QString &which) {
        const QString name = p.value(which + QStringLiteral("IconName")).toString();
        m_image = themed(name, theme);
        m_symbolic = !m_image.isNull() && name.endsWith(QLatin1String("-symbolic"));
        if (m_image.isNull()) m_image = pixmap(p.value(which + QStringLiteral("IconPixmap")));
    };
    load(prefix);
    if (m_image.isNull() && attention()) load(QString());
    m_loaded = true;
    emit changed();
}

// a(iiay): ARGB in network byte order. The largest picture inside the limits wins.
QImage SniItem::pixmap(const QVariant &value) {
    const QDBusArgument a = value.value<QDBusArgument>();
    if (a.currentSignature() != QLatin1String("a(iiay)")) return {};
    QImage best;
    int sizes = 0, total = 0;
    a.beginArray();
    while (!a.atEnd() && sizes < MenuCaps::IconMaxSizes) {
        int width = 0, height = 0;
        QByteArray data;
        a.beginStructure();
        a >> width >> height >> data;
        a.endStructure();
        ++sizes;
        if (!MenuCaps::validIconPixmap(width, height, data)) continue;
        total += int(data.size());
        if (total > MenuCaps::IconMaxTotalBytes) break;
        if (width <= best.width()) continue;
        QImage image(width, height, QImage::Format_ARGB32);
        for (int y = 0; y < height; ++y) {
            auto *out = reinterpret_cast<quint32 *>(image.scanLine(y));
            for (int x = 0; x < width; ++x) out[x] = qFromBigEndian<quint32>(data.constData() + 4 * (y * width + x));
        }
        best = image;
    }
    a.endArray();
    return best;
}

QImage SniItem::themed(const QString &name, const QString &themePath) {
    if (name.isEmpty() || name.size() > 128 || name.contains(QLatin1Char('/')) || name.startsWith(QLatin1Char('.')))
        return {};
    const QString folder = MenuCaps::validateIconThemePath(themePath);
    if (!folder.isEmpty()) {
        for (const char *ext : {".png", ".svg"}) {
            const QFileInfo file(folder + QLatin1Char('/') + name + QLatin1String(ext));
            if (file.isFile() && !file.isSymLink()) return QIcon(file.filePath()).pixmap(kIconSide, kIconSide).toImage();
        }
    }
    const QIcon icon = QIcon::fromTheme(name);
    return icon.isNull() ? QImage() : icon.pixmap(kIconSide, kIconSide).toImage();
}

void SniItem::call(const QString &method, int x, int y) {
    QDBusMessage m = QDBusMessage::createMethodCall(m_service, m_path, kIface, method);
    m.setArguments({x, y});
    m_bus.asyncCall(m, 2000);
}
