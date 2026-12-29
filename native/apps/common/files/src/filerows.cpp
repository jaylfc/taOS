// SPDX-License-Identifier: AGPL-3.0-or-later
#include "filerows.h"

#include <QCollator>
#include <QDateTime>
#include <QJsonObject>
#include <QLocale>
#include <algorithm>
#include <vector>

using namespace Qt::StringLiterals;

namespace Taos::FileParts::Rows {
namespace {
QString dateText(double secs, const QLocale &locale, const QDate &today)
{
    if (secs <= 0)
        return u"Unknown"_s;
    const QDateTime when = QDateTime::fromSecsSinceEpoch(qint64(secs));
    if (when.date() == today)
        return u"Today, "_s + locale.toString(when.time(), u"HH:mm"_s);
    return locale.toString(when.date(), when.date().year() == today.year() ? u"d MMM"_s : u"d MMM yyyy"_s);
}
QString glyphFor(const QString &name, bool dir)
{
    if (dir)
        return u"folder"_s;
    static const QStringList pictures{u"png"_s, u"jpg"_s, u"jpeg"_s, u"gif"_s, u"webp"_s, u"svg"_s, u"bmp"_s};
    return pictures.contains(name.section(u'.', -1).toLower()) ? u"image"_s : u"file"_s;
}
} // namespace

bool plainName(const QString &n)
{
    return !n.isEmpty() && n != "."_L1 && n != ".."_L1 && !n.contains(u'/') && !n.contains(QChar(0));
}

QString sizeText(double bytes)
{
    return bytes < 0 ? u"Unknown"_s : QLocale().formattedDataSize(qint64(bytes), 1, QLocale::DataSizeSIFormat);
}

QJsonArray build(const QJsonArray &listing, const QString &folder)
{
    const QLocale locale;
    const QDate today = QDate::currentDate();
    QJsonArray out;
    for (const QJsonValue &v : listing) {
        const QJsonObject o = v.toObject();
        const QString name = o.value(u"name"_s).toString();
        if (!plainName(name))
            continue;
        const bool dir = o.value(u"is_dir"_s).toBool();
        const double size = o.value(u"size"_s).toDouble(-1);
        const double modified = o.value(u"modified"_s).toDouble(0);
        out.append(QJsonObject{{u"name"_s, name},
                               {u"path"_s, folder.isEmpty() ? name : folder + u'/' + name},
                               {u"isDir"_s, dir},
                               {u"size"_s, size},
                               {u"modified"_s, modified},
                               {u"sizeText"_s, dir ? QString() : sizeText(size)},
                               {u"dateText"_s, dateText(modified, locale, today)},
                               {u"glyph"_s, glyphFor(name, dir)},
                               {u"isLink"_s, o.value(u"is_link"_s).toBool()},
                               {u"hidden"_s, name.startsWith(u'.')}});
    }
    return out;
}

QJsonArray sorted(const QJsonArray &rows, const QString &key, bool ascending)
{
    QCollator words;
    words.setNumericMode(true);
    words.setCaseSensitivity(Qt::CaseInsensitive);
    // What is compared is taken out of each row once, not on every comparison. Names go through compare():
    // QCollator::sortKey() forgets "capitals do not count" in the C locale.
    struct One {
        bool dir;
        double number;
        QString name;
        qsizetype at;
    };
    const bool byName = key == u"name"_s;
    const QString field = key == u"size"_s ? u"size"_s : u"modified"_s;
    std::vector<One> order;
    order.reserve(size_t(rows.size()));
    for (qsizetype i = 0; i < rows.size(); ++i) {
        const QJsonObject o = rows.at(i).toObject();
        order.push_back({o.value(u"isDir"_s).toBool(), byName ? 0 : o.value(field).toDouble(),
                         o.value(u"name"_s).toString(), i});
    }
    std::stable_sort(order.begin(), order.end(), [&](const One &a, const One &b) {
        if (a.dir != b.dir)
            return a.dir;
        // size and date run largest and newest first while `ascending`: what people look for
        if (a.number != b.number)
            return ascending ? a.number > b.number : a.number < b.number;
        const int c = words.compare(a.name, b.name);
        return byName && !ascending ? c > 0 : c < 0;
    });
    QJsonArray out;
    for (const One &one : order)
        out.append(rows.at(one.at));
    return out;
}

} // namespace Taos::FileParts::Rows
