// SPDX-License-Identifier: AGPL-3.0-or-later
#include "themecatalog.h"

#include <QDir>
#include <QFileInfo>
#include <algorithm>

// The shipped themes, in the order the picker shows them.
static const char *const kShippedOrder[] = {"graphite"};

static PaletteDef paletteOf(const ThemeDef &d, const QString &name) {
    return {d.id, name, d.description, d.source, d.builtin, d.variants, d.colors, d.swatches};
}

static void initThemeResources() { Q_INIT_RESOURCE(taos_themes); }

QString ThemeCatalog::userDir() {
    const QString xdg = qEnvironmentVariable("XDG_DATA_HOME");
    return (xdg.isEmpty() ? QDir::homePath() + QStringLiteral("/.local/share") : xdg) + QStringLiteral("/taos/themes");
}

QString ThemeCatalog::systemDir() {
    const QString e = qEnvironmentVariable("TAOS_SYSTEM_THEME_DIR");
    return e.isEmpty() ? QStringLiteral("/usr/share/taos/themes") : e;
}

QStringList ThemeCatalog::standardDirs(bool includeUser) {
    QStringList d;
    if (!qEnvironmentVariableIsEmpty("TAOS_THEME_DIR")) d << qEnvironmentVariable("TAOS_THEME_DIR");
    if (includeUser) d << userDir();
    d << systemDir();
    return d;
}

void ThemeCatalog::scan(const QStringList &dirs, const QString &builtin) {
    initThemeResources();
    m_themes.clear();
    m_palettes.clear();
    m_refused.clear();
    QStringList order;
    order << builtin << dirs;
    for (const QString &dir : std::as_const(order)) {
        const bool isBuiltin = dir == builtin;
        const QStringList subs = QDir(dir).entryList(QDir::Dirs | QDir::NoDotAndDotDot, QDir::Name);
        for (const QString &sub : subs) {
            const QString path = dir + QLatin1Char('/') + sub + QStringLiteral("/theme.json");
            if (!QFileInfo::exists(path)) continue;
            if (find(sub) || findPalette(sub)) continue;  // an earlier source already provides this id
            ThemeParse p = parseThemeFile(path, sub);
            if (!p.ok) {
                m_refused.append({sub, path, p.message()});
                continue;
            }
            p.def.builtin = isBuiltin;
            if (isLegacyPaletteId(p.def.id)) {
                m_palettes.append(paletteOf(p.def, p.def.name));
                continue;
            }
            // The colours of the taOS theme can be laid over every other theme too.
            if (p.def.id == QLatin1String(kDefaultId)) m_palettes.append(paletteOf(p.def, QStringLiteral("Graphite")));
            m_themes.append(p.def);
        }
    }
    auto rank = [](const ThemeDef &d) {
        for (size_t i = 0; i < sizeof(kShippedOrder) / sizeof(*kShippedOrder); ++i)
            if (d.id == QLatin1String(kShippedOrder[i])) return int(i);
        return 1000;
    };
    std::stable_sort(m_themes.begin(), m_themes.end(), [&](const ThemeDef &a, const ThemeDef &b) {
        const int ra = rank(a), rb = rank(b);
        if (ra != rb) return ra < rb;
        return a.name.compare(b.name, Qt::CaseInsensitive) < 0;
    });
    // graphite, -ice, -mono, -warm
    std::sort(m_palettes.begin(), m_palettes.end(), [](const PaletteDef &a, const PaletteDef &b) { return a.id < b.id; });
}

const ThemeDef *ThemeCatalog::find(const QString &id) const {
    for (const ThemeDef &d : m_themes)
        if (d.id == id) return &d;
    return nullptr;
}

const PaletteDef *ThemeCatalog::findPalette(const QString &id) const {
    for (const PaletteDef &d : m_palettes)
        if (d.id == id) return &d;
    return nullptr;
}

ThemeDef ThemeCatalog::shown(const ThemeDef &theme, const Appearance &a, QStringList *notes) const {
    const ThemeDef d = applyOptions(theme, a.options.value(theme.id), notes);
    if (a.palette.isEmpty()) return d;
    if (const PaletteDef *p = findPalette(a.palette)) return applyPalette(d, *p);
    if (notes) *notes << QStringLiteral("Palette '%1' is not installed; the theme's own colours show.").arg(a.palette);
    return d;
}

const ThemeDef *ThemeCatalog::resolve(const QString &id) const {
    if (const ThemeDef *d = find(id)) return d;
    if (const ThemeDef *d = find(QString::fromLatin1(kDefaultId))) return d;
    return m_themes.isEmpty() ? nullptr : &m_themes.first();
}
