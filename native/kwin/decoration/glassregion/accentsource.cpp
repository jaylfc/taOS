// SPDX-License-Identifier: AGPL-3.0-or-later
#include "accentsource.h"

#include <QFileInfo>
#include <QStandardPaths>

#include "appearance.h"
#include "contrast.h"
#include "themecatalog.h"

using namespace Qt::StringLiterals;

namespace {
QString appearancePath() {
    const QString env = qEnvironmentVariable("TAOS_APPEARANCE");
    return !env.isEmpty() ? env
        : QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation) + u"/taos/appearance.json"_s;
}

// The path itself, or the nearest folder above it that exists: that one says when the path appears.
QString nearestExisting(QString path) {
    while (!path.isEmpty() && !QFileInfo::exists(path)) {
        const QString up = QFileInfo(path).absolutePath();
        if (up == path) return {};
        path = up;
    }
    return path;
}
} // namespace

std::shared_ptr<AccentSource> AccentSource::shared() {
    static std::weak_ptr<AccentSource> one;
    std::shared_ptr<AccentSource> s = one.lock();
    if (!s) one = s = std::make_shared<AccentSource>();
    return s;
}

AccentSource::AccentSource() {
    m_settle.setSingleShot(true);
    m_settle.setInterval(25);
    m_minute.setInterval(60 * 1000);
    connect(&m_settle, &QTimer::timeout, this, [this] { read(); refresh(); watch(); });
    connect(&m_minute, &QTimer::timeout, this, &AccentSource::refresh);
    connect(&m_files, &QFileSystemWatcher::fileChanged, &m_settle, qOverload<>(&QTimer::start));
    connect(&m_files, &QFileSystemWatcher::directoryChanged, &m_settle, qOverload<>(&QTimer::start));
    read();
    m_color = colorAt(QDateTime::currentDateTime());
    watch();
}

void AccentSource::read() {
    Appearance app;
    const QString own = appearancePath();
    AppearanceFile::read(QFileInfo::exists(own) ? own : AppearanceFile::systemPath(), &app);
    ThemeCatalog cat;
    cat.scan(ThemeCatalog::standardDirs(true));
    const ThemeDef *theme = cat.resolve(app.theme);
    m_look = theme ? cat.shown(*theme, app) : ThemeDef();
    m_mode = app.mode;
    if (m_mode != u"auto"_s) m_minute.stop();
    else if (!m_minute.isActive()) m_minute.start();
}

QColor AccentSource::colorAt(const QDateTime &now) const {
    QString v = AppearanceFile::resolveVariant(m_mode, now);
    if (!m_look.colors.contains(v)) v = m_look.colors.contains(u"dark"_s) ? u"dark"_s : m_look.variants.value(0);
    if (!m_look.colors.contains(v)) return {};   // no theme at all: the frame draws the line in its own ink
    const TokenSet &t = m_look.colors[v];
    // A pale accent on a light frame would be no border: then the colour of the text.
    return Contrast::ratio(t[ThemeTokens::Accent], t[ThemeTokens::Ground]) < 3.0 ? t[ThemeTokens::Text] : t[ThemeTokens::Accent];
}

void AccentSource::refresh() {
    const QColor next = colorAt(QDateTime::currentDateTime());
    if (next == m_color) return;
    m_color = next;
    emit changed();
}

void AccentSource::watch() {
    QStringList want{appearancePath(), QFileInfo(appearancePath()).absolutePath(),
                     AppearanceFile::systemPath(), QFileInfo(AppearanceFile::systemPath()).absolutePath()};
    want << ThemeCatalog::standardDirs(true);
    QStringList have = m_files.files() + m_files.directories();
    for (const QString &w : std::as_const(want)) {
        const QString p = nearestExisting(w);
        if (p.isEmpty() || p == u"/"_s || have.contains(p)) continue;
        m_files.addPath(p);
        have << p;
    }
}
