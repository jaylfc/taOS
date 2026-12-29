// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QObject>
#include <QProcess>

class Theme;

// The wallpaper picture the desktop layer shows, so the cards can frost a blurred copy of it (the compositor
// does not blur behind layer surfaces for us). The theme's own wallpaper when it has one, else the picture
// `taos-wallpaper path` names for the variant and output size (what the wallpaper launcher shows). Empty when
// unknown: the cards then use the theme's solid glass tint.
class Wallpaper : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString source READ source NOTIFY changed)
public:
    Wallpaper(Theme *theme, QObject *parent = nullptr);
    QString source() const { return m_source; }
    Q_INVOKABLE void setSize(const QSize &s);
public slots:
    void refresh();
signals:
    void changed();
private:
    Theme *m_theme;
    QProcess m_proc;
    QString m_source;
    QString m_size = QStringLiteral("3840x2160");
    bool m_dirty = false;
};
