// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// One StatusNotifierItem: what it says about itself, read asynchronously and cut down to size. Nothing from it
// is trusted: text is plain and short, pictures are size checked, icons come by theme name or from a theme
// folder that passes MenuCaps, never from a path the program names.
#include <QDBusConnection>
#include <QImage>
#include <QObject>
#include <QTimer>
#include <QVariantMap>

class SniItem : public QObject {
    Q_OBJECT
public:
    SniItem(const QDBusConnection &bus, const QString &service, const QString &path, QObject *parent = nullptr);
    const QString &service() const { return m_service; }
    const QString &path() const { return m_path; }
    bool loaded() const { return m_loaded; }
    QString id() const { return m_id; }
    QString name() const { return m_name; }
    QString description() const { return m_description; }
    QString menuPath() const { return m_menu; }
    bool itemIsMenu() const { return m_itemIsMenu; }
    bool attention() const { return m_status == QLatin1String("NeedsAttention"); }
    bool passive() const { return m_status == QLatin1String("Passive"); }
    bool symbolic() const { return m_symbolic; }
    QImage icon() const { return m_image; }
    // "Activate", "SecondaryActivate" or "ContextMenu" at a point of the screen.
    void call(const QString &method, int x, int y);
    // The properties as the bus sent them (GetAll).
    void apply(const QVariantMap &properties);
    static QImage pixmap(const QVariant &value);
    static QImage themed(const QString &name, const QString &themePath);

signals:
    void changed();

private slots:
    void later();
    void fetch();

private:
    QDBusConnection m_bus;
    QString m_service, m_path, m_id, m_name, m_description, m_status, m_menu;
    QImage m_image;
    bool m_symbolic = false;
    QTimer m_pause;
    bool m_itemIsMenu = false;
    bool m_loaded = false;
};
