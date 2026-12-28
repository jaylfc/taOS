// SPDX-License-Identifier: AGPL-3.0-or-later
#include "wallpaper.h"

#include <QFileInfo>
#include <QSize>
#include <QStandardPaths>
#include <QUrl>

#include "theme.h"

Wallpaper::Wallpaper(Theme *theme, QObject *parent) : QObject(parent), m_theme(theme) {
    connect(m_theme, &Theme::changed, this, &Wallpaper::refresh);
    connect(m_theme, &Theme::skinChanged, this, &Wallpaper::refresh);
    connect(&m_proc, &QProcess::finished, this, [this](int code, QProcess::ExitStatus st) {
        const QString p = QString::fromLocal8Bit(m_proc.readAllStandardOutput()).trimmed();
        const QString s = st == QProcess::NormalExit && code == 0 && QFileInfo(p).isFile() ? QUrl::fromLocalFile(p).toString() : QString();
        if (s != m_source) {
            m_source = s;
            emit changed();
        }
        if (m_dirty) {
            m_dirty = false;
            refresh();
        }
    });
    refresh();
}

void Wallpaper::setSize(const QSize &s) {
    if (!s.isValid()) return;
    const QString v = QStringLiteral("%1x%2").arg(s.width()).arg(s.height());
    if (v == m_size) return;
    m_size = v;
    refresh();
}

void Wallpaper::refresh() {
    const QString own = qEnvironmentVariable("TAOS_OVD_WALLPAPER", m_theme->wallpaperPath());
    if (!own.isEmpty()) {
        m_dirty = false;
        const QString s = QFileInfo(own).isFile() ? QUrl::fromLocalFile(own).toString() : QString();
        if (s != m_source) { m_source = s; emit changed(); }
        return;
    }
    if (m_proc.state() != QProcess::NotRunning) {
        m_dirty = true;
        return;
    }
    if (QStandardPaths::findExecutable(QStringLiteral("taos-wallpaper")).isEmpty()) return;
    QStringList args{QStringLiteral("path"), QStringLiteral("--variant"),
                     m_theme->dark() ? QStringLiteral("dark") : QStringLiteral("light"),
                     QStringLiteral("--size"), m_size};
    if (!m_theme->wallpaperId().isEmpty()) args << m_theme->wallpaperId();
    m_proc.start(QStringLiteral("taos-wallpaper"), args);
}
