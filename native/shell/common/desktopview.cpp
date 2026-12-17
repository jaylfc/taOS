// SPDX-License-Identifier: AGPL-3.0-or-later
#include "desktopview.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSaveFile>
#include <cstdio>

namespace DesktopViewFile {

static const QString kIcons = QStringLiteral("icons");
static const QString kOverview = QStringLiteral("overview");

QString path() {
    const QString o = qEnvironmentVariable("TAOS_DESKTOP_CONFIG");
    if (!o.isEmpty()) return o;
    QString base = qEnvironmentVariable("XDG_CONFIG_HOME");
    if (base.isEmpty()) base = QDir::homePath() + QStringLiteral("/.config");
    return base + QStringLiteral("/taos/desktop.json");
}

bool valid(const QString &m) { return m == kIcons || m == kOverview; }

QString other(const QString &m) { return m == kOverview ? kIcons : kOverview; }

static bool readObject(const QString &p, QJsonObject *out, bool *broken) {
    *broken = false;
    QFile f(p);
    if (!f.open(QIODevice::ReadOnly)) return false;
    const QJsonDocument d = QJsonDocument::fromJson(f.readAll());
    if (!d.isObject()) { *broken = true; return false; }
    *out = d.object();
    return true;
}

QString read(const QString &p) {
    QJsonObject o;
    bool broken = false;
    if (!readObject(p, &o, &broken)) return kIcons;
    const QString m = o.value(QStringLiteral("mode")).toString();
    return valid(m) ? m : kIcons;
}

bool write(const QString &p, const QString &mode, QString *error) {
    if (!valid(mode)) {
        if (error) *error = QStringLiteral("mode must be icons or overview, got '%1'").arg(mode);
        return false;
    }
    QJsonObject o;
    bool broken = false;
    if (!readObject(p, &o, &broken) && broken) {
        // Never replace a file we cannot read: it may hold another owner's settings.
        if (error) *error = QStringLiteral("%1 is not a JSON object; not changing it").arg(p);
        return false;
    }
    o.insert(QStringLiteral("mode"), mode);
    if (!QDir().mkpath(QFileInfo(p).absolutePath())) {
        if (error) *error = QStringLiteral("cannot create the folder for %1").arg(p);
        return false;
    }
    QSaveFile f(p);
    f.setDirectWriteFallback(false);
    if (!f.open(QIODevice::WriteOnly)) {
        if (error) *error = QStringLiteral("cannot write %1").arg(p);
        return false;
    }
    f.write(QJsonDocument(o).toJson(QJsonDocument::Indented));
    if (!f.commit()) {
        if (error) *error = QStringLiteral("cannot save %1").arg(p);
        return false;
    }
    return true;
}

}  // namespace DesktopViewFile

DesktopView::DesktopView(const QString &path, bool watch, QObject *parent)
    : QObject(parent), m_path(path.isEmpty() ? DesktopViewFile::path() : path), m_watching(watch) {
    m_mode = DesktopViewFile::read(m_path);
    m_debounce.setSingleShot(true);
    m_debounce.setInterval(50);
    connect(&m_debounce, &QTimer::timeout, this, &DesktopView::reload);
    if (watch) {
        connect(&m_watch, &QFileSystemWatcher::fileChanged, this, [this] { m_debounce.start(); });
        connect(&m_watch, &QFileSystemWatcher::directoryChanged, this, [this] { m_debounce.start(); });
        rewatch();
    }
}

void DesktopView::rewatch() {
    if (!m_watching) return;
    const QString dir = QFileInfo(m_path).absolutePath();
    QDir().mkpath(dir);
    if (!m_watch.directories().contains(dir)) m_watch.addPath(dir);
    if (QFileInfo::exists(m_path) && !m_watch.files().contains(m_path)) m_watch.addPath(m_path);
}

void DesktopView::reload() {
    const QString m = DesktopViewFile::read(m_path);
    rewatch();
    if (m == m_mode) return;
    m_mode = m;
    emit modeChanged();
}

bool DesktopView::setMode(const QString &mode) {
    QString err;
    if (!DesktopViewFile::write(m_path, mode, &err)) {
        fprintf(stderr, "desktop view: %s\n", qPrintable(err));
        emit writeFailed(err);
        return false;
    }
    if (m_mode != mode) {
        m_mode = mode;
        emit modeChanged();
    }
    return true;
}
