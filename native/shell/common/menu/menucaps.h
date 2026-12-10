// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Worst-case memory of one oversize D-Bus reply before truncation: a single
// LayoutUpdated reply can carry up to 2000 rows x (256-char label + 1024-char
// tooltip + 64 KiB icon-data + 1 MiB pixmap) ~= 2 GB of variant data, which is
// why every field is truncated/validated before it reaches the model.
#include <QByteArray>
#include <QDir>
#include <QFileInfo>
#include <QString>
#include <sys/stat.h>
#include <unistd.h>

class MenuCaps {
public:
    // string limits (chars after stripping control chars + markup)
    static constexpr int MaxLabelChars = 256;
    static constexpr int MaxTitleChars = 256;
    static constexpr int MaxIdChars = 256;
    static constexpr int MaxShortcutTextChars = 256;
    static constexpr int MaxTooltipChars = 1024;
    static constexpr int MaxAccessibleDescChars = 1024;
    // depth / rows
    static constexpr int MaxMenuDepth = 5;
    static constexpr int MaxRowsPerMenu = 200;
    static constexpr int MaxTotalRows = 2000;
    // timeouts (ms)
    static constexpr int GetLayoutTimeoutMs = 1000;
    static constexpr int AboutToShowTimeoutMs = 300;
    static constexpr int EventTimeoutMs = 2000;
    // signal rate
    static constexpr int MaxRefreshesPerSecond = 4;
    // icon pixmap
    static constexpr int IconMaxWidth = 256;
    static constexpr int IconMaxHeight = 256;
    static constexpr int IconMaxSizes = 8;
    static constexpr int IconMaxTotalBytes = 1024 * 1024;
    // icon-data
    static constexpr int IconDataMaxBytes = 64 * 1024;
    // icon theme path
    static constexpr int IconThemePathMaxBytes = 4096;
    static constexpr int IconThemeFileMaxBytes = 1024 * 1024;

    // aliases for the same limits under other common spellings
    static constexpr int MaxLabel = MaxLabelChars;
    static constexpr int MaxLabelLength = MaxLabelChars;
    static constexpr int LabelMax = MaxLabelChars;
    static constexpr int MaxTitle = MaxTitleChars;
    static constexpr int TitleMax = MaxTitleChars;
    static constexpr int MaxId = MaxIdChars;
    static constexpr int IdMax = MaxIdChars;
    static constexpr int MaxShortcut = MaxShortcutTextChars;
    static constexpr int ShortcutMax = MaxShortcutTextChars;
    static constexpr int MaxTooltip = MaxTooltipChars;
    static constexpr int TooltipMax = MaxTooltipChars;
    static constexpr int MaxAccessibleDescription = MaxAccessibleDescChars;
    static constexpr int AccessibleDescMax = MaxAccessibleDescChars;
    static constexpr int AccessibleDescriptionMax = MaxAccessibleDescChars;
    static constexpr int MaxDepth = MaxMenuDepth;
    static constexpr int MenuMaxDepth = MaxMenuDepth;
    static constexpr int MaxRows = MaxRowsPerMenu;
    static constexpr int MaxMenuRows = MaxRowsPerMenu;
    static constexpr int RowsPerMenuMax = MaxRowsPerMenu;
    static constexpr int MaxTotalRowsPerSource = MaxTotalRows;
    static constexpr int TotalRowsMax = MaxTotalRows;
    static constexpr int GetLayoutTimeout = GetLayoutTimeoutMs;
    static constexpr int AboutToShowTimeout = AboutToShowTimeoutMs;
    static constexpr int EventTimeout = EventTimeoutMs;
    static constexpr int MaxRefreshRate = MaxRefreshesPerSecond;
    static constexpr int RefreshesPerSec = MaxRefreshesPerSecond;
    static constexpr int MaxIconWidth = IconMaxWidth;
    static constexpr int MaxIconHeight = IconMaxHeight;
    static constexpr int MaxIconSizes = IconMaxSizes;
    static constexpr int MaxIconTotalBytes = IconMaxTotalBytes;
    static constexpr int MaxIconDataBytes = IconDataMaxBytes;
    static constexpr int IconDataMax = IconDataMaxBytes;
    static constexpr int MaxIconThemePathBytes = IconThemePathMaxBytes;
    static constexpr int IconThemePathMax = IconThemePathMaxBytes;

    static QString stripControlAndMarkup(const QString &input) {
        QString s = input;
        // remove HTML/XML tags
        int i = 0;
        QString out;
        while (i < s.size()) {
            if (s.at(i) == QLatin1Char('<')) {
                int j = s.indexOf(QLatin1Char('>'), i);
                if (j >= 0) { i = j + 1; continue; }
            }
            QChar c = s.at(i);
            if (c.unicode() >= 0x20 && c.unicode() != 0x7f) out.append(c);
            ++i;
        }
        return out;
    }

    static QString sanitize(const QString &input, int maxLen) {
        QString s = stripControlAndMarkup(input);
        if (s.size() > maxLen) s = s.left(maxLen);
        return s;
    }

    static QString sanitizeLabel(const QString &input) { return sanitize(input, MaxLabelChars); }
    static QString cleanLabel(const QString &input) { return sanitizeLabel(input); }
    static QString stripLabel(const QString &input) { return sanitizeLabel(input); }
    static QString sanitizeTitle(const QString &input) { return sanitize(input, MaxTitleChars); }
    static QString sanitizeId(const QString &input) { return sanitize(input, MaxIdChars); }
    static QString sanitizeShortcut(const QString &input) { return sanitize(input, MaxShortcutTextChars); }
    static QString sanitizeTooltip(const QString &input) { return sanitize(input, MaxTooltipChars); }
    static QString sanitizeAccessibleDesc(const QString &input) { return sanitize(input, MaxAccessibleDescChars); }
    static QString sanitizeAccessibleDescription(const QString &input) { return sanitizeAccessibleDesc(input); }

    static bool validIconPixmapSize(int w, int h) {
        return w > 0 && h > 0 && w <= IconMaxWidth && h <= IconMaxHeight;
    }
    static bool validIconPixmapBytes(int w, int h, const QByteArray &bytes) {
        if (!validIconPixmapSize(w, h)) return false;
        return bytes.size() == w * h * 4;
    }
    static bool validIconPixmap(int w, int h, const QByteArray &bytes) {
        return validIconPixmapBytes(w, h, bytes);
    }
    static bool isIconPixmapValid(int w, int h, const QByteArray &bytes) { return validIconPixmap(w, h, bytes); }
    static bool checkIconPixmap(int w, int h, const QByteArray &bytes) { return validIconPixmap(w, h, bytes); }
    static bool validateIconPixmap(int w, int h, const QByteArray &bytes) { return validIconPixmap(w, h, bytes); }

    static bool validIconData(const QByteArray &data) {
        if (data.isEmpty()) return false;
        if (data.size() > IconDataMaxBytes) return false;
        static const unsigned char png[8] = {0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a};
        if (data.size() < 8) return false;
        return memcmp(data.constData(), png, 8) == 0;
    }
    static bool isIconDataValid(const QByteArray &data) { return validIconData(data); }
    static bool checkIconData(const QByteArray &data) { return validIconData(data); }
    static bool validateIconData(const QByteArray &data) { return validIconData(data); }

    static QString validateIconThemePath(const QString &path) {
        if (path.isEmpty()) return QString();
        if (path.toUtf8().size() > IconThemePathMaxBytes) return QString();
        QFileInfo fi(path);
        if (!fi.isAbsolute()) return QString();
        if (!fi.exists() || !fi.isDir()) return QString();
        struct stat st;
        if (::stat(path.toLocal8Bit().constData(), &st) != 0) return QString();
        uid_t me = ::getuid();
        if (st.st_uid != me && st.st_uid != 0) return QString();
        // ensure entries are png/svg < 1 MiB (best effort)
        QDir d(path);
        for (const QFileInfo &f : d.entryInfoList(QDir::Files)) {
            QString ext = f.suffix().toLower();
            if (ext != QLatin1String("png") && ext != QLatin1String("svg")) return QString();
            if (f.size() >= IconThemeFileMaxBytes) return QString();
        }
        return path;
    }
    static QString validIconThemePath(const QString &path) { return validateIconThemePath(path); }
    static bool isIconThemePathValid(const QString &path) { return !validateIconThemePath(path).isEmpty(); }
};

// Namespace aliases for callers that prefer free functions.
namespace Caps {
    using MenuCapsAlias = MenuCaps;
    static constexpr int MaxLabelChars = MenuCaps::MaxLabelChars;
    static constexpr int MaxLabel = MenuCaps::MaxLabel;
    static constexpr int MaxLabelLength = MenuCaps::MaxLabelLength;
    static constexpr int MaxTitleChars = MenuCaps::MaxTitleChars;
    static constexpr int MaxIdChars = MenuCaps::MaxIdChars;
    static constexpr int MaxShortcutTextChars = MenuCaps::MaxShortcutTextChars;
    static constexpr int MaxTooltipChars = MenuCaps::MaxTooltipChars;
    static constexpr int MaxAccessibleDescChars = MenuCaps::MaxAccessibleDescChars;
    static constexpr int MaxMenuDepth = MenuCaps::MaxMenuDepth;
    static constexpr int MaxRowsPerMenu = MenuCaps::MaxRowsPerMenu;
    static constexpr int MaxTotalRows = MenuCaps::MaxTotalRows;
    static constexpr int GetLayoutTimeoutMs = MenuCaps::GetLayoutTimeoutMs;
    static constexpr int AboutToShowTimeoutMs = MenuCaps::AboutToShowTimeoutMs;
    static constexpr int EventTimeoutMs = MenuCaps::EventTimeoutMs;
    static constexpr int MaxRefreshesPerSecond = MenuCaps::MaxRefreshesPerSecond;
    static constexpr int IconMaxWidth = MenuCaps::IconMaxWidth;
    static constexpr int IconMaxHeight = MenuCaps::IconMaxHeight;
    static constexpr int IconMaxSizes = MenuCaps::IconMaxSizes;
    static constexpr int IconMaxTotalBytes = MenuCaps::IconMaxTotalBytes;
    static constexpr int IconDataMaxBytes = MenuCaps::IconDataMaxBytes;
    static constexpr int IconThemePathMaxBytes = MenuCaps::IconThemePathMaxBytes;
    inline QString stripControlAndMarkup(const QString &s) { return MenuCaps::stripControlAndMarkup(s); }
    inline QString sanitize(const QString &s, int m) { return MenuCaps::sanitize(s, m); }
    inline QString sanitizeLabel(const QString &s) { return MenuCaps::sanitizeLabel(s); }
    inline QString sanitizeTooltip(const QString &s) { return MenuCaps::sanitizeTooltip(s); }
    inline QString sanitizeAccessibleDesc(const QString &s) { return MenuCaps::sanitizeAccessibleDesc(s); }
    inline bool validIconPixmap(int w, int h, const QByteArray &b) { return MenuCaps::validIconPixmap(w, h, b); }
    inline bool validIconData(const QByteArray &b) { return MenuCaps::validIconData(b); }
    inline QString validateIconThemePath(const QString &p) { return MenuCaps::validateIconThemePath(p); }
}

namespace menucaps {
    using MenuCapsAlias = MenuCaps;
}
