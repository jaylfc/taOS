// SPDX-License-Identifier: AGPL-3.0-or-later
#include "indexer.h"

#include <QDir>
#include <QFileInfo>
#include <QXmlStreamReader>

using namespace Qt::StringLiterals;

namespace Taos::Store::Indexer {

namespace {
const QString kLang = QStringLiteral("xml:lang");

int ageScore(const QString &v)
{
    const QString s = v.trimmed().toLower();
    if (s == "none"_L1) return 0;
    if (s == "mild"_L1) return 7;
    if (s == "moderate"_L1) return 12;
    if (s == "intense"_L1) return 18;
    return -1;
}

QString ageFromRating(QXmlStreamReader &rd)
{
    int best = -1;
    while (!rd.atEnd()) {
        rd.readNext();
        if (rd.isEndElement() && rd.name() == u"content_rating") break;
        if (rd.isStartElement() && rd.name() == u"content_attribute") {
            const QString v = rd.readElementText().trimmed().toLower();
            best = std::max(best, ageScore(v));
        } else if (rd.isStartElement()) {
            rd.skipCurrentElement();
        }
    }
    if (best < 0) return {};
    return QString::number(best);
}

QString readDescription(QXmlStreamReader &rd)
{
    QString desc;
    int depth = 0;
    while (!rd.atEnd()) {
        rd.readNext();
        if (rd.isStartElement()) {
            const QString n = rd.name().toString();
            if (depth > 0 && (n == "p"_L1 || n == "li"_L1)) desc += QLatin1Char(' ');
            depth++;
        }
        if (rd.isEndElement()) {
            if (depth == 0) break;
            depth--;
            const QString n = rd.name().toString();
            if (n == "p"_L1 || n == "li"_L1) desc += QLatin1Char(' ');
            continue;
        }
        if (rd.isCharacters()) desc += rd.text().toString();
    }
    return desc.simplified();   // the XML reader has decoded it: what looks like a tag here is text
}
} // namespace

QString stripMarkup(QString s)
{
    s.replace(QRegularExpression(QStringLiteral("<[^>]+>")), QStringLiteral(" "));
    s.replace(QStringLiteral("&lt;"), QStringLiteral("<"));
    s.replace(QStringLiteral("&gt;"), QStringLiteral(">"));
    s.replace(QStringLiteral("&quot;"), QStringLiteral("\""));
    s.replace(QStringLiteral("&apos;"), QStringLiteral("'"));
    s.replace(QStringLiteral("&#39;"), QStringLiteral("'"));
    s.replace(QStringLiteral("&amp;"), QStringLiteral("&"));   // last, or "&amp;lt;" would be decoded twice
    s = s.simplified();
    return s;
}

QString limitStr(const QString &s, int max)
{
    if (s.size() <= max) return s;
    return s.left(max);
}

bool isProprietaryLicence(const QString &lic)
{
    const QString l = lic.toLower();
    if (l.isEmpty()) return false;
    return l.contains(QStringLiteral("proprietary")) || l.contains(QStringLiteral("nonfree")) || l.contains(QStringLiteral("non-free"))
        || l.contains(QStringLiteral("licenseref-proprietary"));
}

QString canonicalId(QString id)
{
    if (id.endsWith(QStringLiteral(".desktop"))) id.chop(8);
    return id.trimmed();
}

QString mapCategory(const QStringList &cats)
{
    static const QHash<QString, QString> map = {
        {QStringLiteral("graphics"), QStringLiteral("graphics")},
        {QStringLiteral("2dgraphics"), QStringLiteral("graphics")},
        {QStringLiteral("vectorgraphics"), QStringLiteral("graphics")},
        {QStringLiteral("rastergraphics"), QStringLiteral("graphics")},
        {QStringLiteral("photography"), QStringLiteral("graphics")},
        {QStringLiteral("office"), QStringLiteral("office")},
        {QStringLiteral("wordprocessor"), QStringLiteral("office")},
        {QStringLiteral("spreadsheet"), QStringLiteral("office")},
        {QStringLiteral("presentation"), QStringLiteral("office")},
        {QStringLiteral("game"), QStringLiteral("games")},
        {QStringLiteral("games"), QStringLiteral("games")},
        {QStringLiteral("network"), QStringLiteral("internet")},
        {QStringLiteral("webbrowser"), QStringLiteral("internet")},
        {QStringLiteral("email"), QStringLiteral("internet")},
        {QStringLiteral("instantmessaging"), QStringLiteral("internet")},
        {QStringLiteral("audiovideo"), QStringLiteral("sound-video")},
        {QStringLiteral("audio"), QStringLiteral("sound-video")},
        {QStringLiteral("video"), QStringLiteral("sound-video")},
        {QStringLiteral("player"), QStringLiteral("sound-video")},
        {QStringLiteral("recorder"), QStringLiteral("sound-video")},
        {QStringLiteral("music"), QStringLiteral("sound-video")},
        {QStringLiteral("education"), QStringLiteral("education")},
        {QStringLiteral("science"), QStringLiteral("education")},
        {QStringLiteral("home"), QStringLiteral("home")},
        {QStringLiteral("development"), QStringLiteral("tools")},
        {QStringLiteral("utility"), QStringLiteral("tools")},
        {QStringLiteral("system"), QStringLiteral("tools")},
        {QStringLiteral("settings"), QStringLiteral("tools")},
        {QStringLiteral("accessories"), QStringLiteral("tools")},
        {QStringLiteral("consoleonly"), QStringLiteral("tools")},
    };
    QString fallback;
    for (const QString &c : cats) {
        const QString mapped = map.value(c.toLower());
        if (mapped.isEmpty()) continue;
        if (mapped != QStringLiteral("tools")) return mapped;
        if (fallback.isEmpty()) fallback = mapped;
    }
    return fallback.isEmpty() ? QStringLiteral("tools") : fallback;
}

QString sanitizeHttpUrl(const QString &url)
{
    const QUrl u(url.trimmed());
    if (u.scheme() == QStringLiteral("http") || u.scheme() == QStringLiteral("https")) return u.toString(QUrl::FullyEncoded);
    return {};
}

ParseResult parseFlathubXml(const QByteArray &xml, const QString &iconRoot)
{
    ParseResult r;
    QXmlStreamReader rd(xml);
    while (!rd.atEnd()) {
        rd.readNext();
        if (!rd.isStartElement() || rd.name() != u"component") continue;
        const QString type = rd.attributes().value(QStringLiteral("type")).toString();
        if (type != QStringLiteral("desktop-application") && type != QStringLiteral("desktop")) {
            rd.skipCurrentElement();
            continue;
        }
        Entry e;
        e.origin = QStringLiteral("flathub");
        QStringList cats;
        QStringList kwC;
        QStringList kwEn;
        Ver ver;
        ver.source = QStringLiteral("flathub");
        QString iconName;
        int iconSize = -1;
        bool nameHasC = false;
        bool nameSet = false;
        bool summaryHasC = false;
        bool summarySet = false;
        bool descHasC = false;
        bool descSet = false;
        bool touchFound = false;
        bool displayFound = false;
        bool displayOk = false;
        while (!rd.atEnd()) {
            rd.readNext();
            if (rd.isEndElement() && rd.name() == u"component") break;
            if (!rd.isStartElement()) continue;
            const QStringView name = rd.name();
            if (name == u"id") {
                e.id = canonicalId(rd.readElementText().trimmed());
            } else if (name == u"name") {
                const QString lang = rd.attributes().value(kLang).toString().trimmed();
                const bool c = lang.isEmpty() || lang == QStringLiteral("C");
                const bool en = lang.startsWith(QStringLiteral("en"));
                const QString v = rd.readElementText().trimmed();
                if (c && !nameHasC) { e.name = v; nameHasC = true; nameSet = true; }
                else if (en && !nameHasC && !nameSet) { e.name = v; nameSet = true; }
            } else if (name == u"summary") {
                const QString lang = rd.attributes().value(kLang).toString().trimmed();
                const bool c = lang.isEmpty() || lang == QStringLiteral("C");
                const bool en = lang.startsWith(QStringLiteral("en"));
                const QString v = rd.readElementText().trimmed();
                if (c && !summaryHasC) { e.summary = v; summaryHasC = true; summarySet = true; }
                else if (en && !summaryHasC && !summarySet) { e.summary = v; summarySet = true; }
            } else if (name == u"description") {
                const QString lang = rd.attributes().value(kLang).toString().trimmed();
                const bool c = lang.isEmpty() || lang == QStringLiteral("C");
                const bool en = lang.startsWith(QStringLiteral("en"));
                const QString v = readDescription(rd);
                if (c && !descHasC) { e.description = v; descHasC = true; descSet = true; }
                else if (en && !descHasC && !descSet) { e.description = v; descSet = true; }
            } else if (name == u"project_license") {
                ver.licence = rd.readElementText().trimmed();
            } else if (name == u"url") {
                const QString t = rd.attributes().value(QStringLiteral("type")).toString();
                const QString v = rd.readElementText().trimmed();
                if (t == QStringLiteral("homepage") && e.homepage.isEmpty()) e.homepage = sanitizeHttpUrl(v);
            } else if (name == u"icon") {
                const auto a = rd.attributes();
                const QString t = a.value(QStringLiteral("type")).toString();
                const QString v = rd.readElementText().trimmed();
                const int w = a.value(QStringLiteral("width")).toInt();
                const int h = a.value(QStringLiteral("height")).toInt();
                const int sz = std::max(w, h);
                if (t == QStringLiteral("cached") && !v.isEmpty()) {
                    if (iconName.isEmpty() || sz > iconSize) { iconName = v; iconSize = sz; }
                }
            } else if (name == u"categories") {
                while (!rd.atEnd()) {
                    rd.readNext();
                    if (rd.isEndElement() && rd.name() == u"categories") break;
                    if (rd.isStartElement() && rd.name() == u"category") cats << rd.readElementText().trimmed();
                }
            } else if (name == u"keywords") {
                while (!rd.atEnd()) {
                    rd.readNext();
                    if (rd.isEndElement() && rd.name() == u"keywords") break;
                    if (rd.isStartElement() && rd.name() == u"keyword") {
                        const QString kLang2 = rd.attributes().value(kLang).toString().trimmed();
                        const bool c = kLang2.isEmpty() || kLang2 == QStringLiteral("C");
                        const bool en = kLang2.startsWith(QStringLiteral("en"));
                        const QString v = rd.readElementText().trimmed();
                        if (v.isEmpty()) continue;
                        if (c) kwC << v;
                        else if (en) kwEn << v;
                    }
                }
            } else if (name == u"releases") {
                while (!rd.atEnd()) {
                    rd.readNext();
                    if (rd.isEndElement() && rd.name() == u"releases") break;
                    if (rd.isStartElement() && rd.name() == u"release") {
                        if (ver.version.isEmpty()) ver.version = rd.attributes().value(QStringLiteral("version")).toString().trimmed();
                        rd.skipCurrentElement();
                    }
                }
            } else if (name == u"content_rating") {
                if (e.ageRating.isEmpty()) e.ageRating = ageFromRating(rd);
                else rd.skipCurrentElement();
            } else if (name == u"custom") {
                while (!rd.atEnd()) {
                    rd.readNext();
                    if (rd.isEndElement() && rd.name() == u"custom") break;
                    if (rd.isStartElement() && rd.name() == u"value") {
                        const QString key = rd.attributes().value(QStringLiteral("key")).toString();
                        const QString val = rd.readElementText().trimmed();
                        if (key == QStringLiteral("flathub::verification::verified") && val.toLower() == "true"_L1)
                            ver.verified = true;
                    } else if (rd.isStartElement()) {
                        rd.skipCurrentElement();
                    }
                }
            } else if (name == u"bundle") {
                const auto a = rd.attributes();
                if (a.value(QStringLiteral("type")).toString() == QStringLiteral("flatpak") && ver.package.isEmpty())
                    ver.package = rd.readElementText().trimmed();
                else
                    rd.skipCurrentElement();
            } else if (name == u"recommends" || name == u"supports" || name == u"requires") {
                while (!rd.atEnd()) {
                    rd.readNext();
                    if (rd.isEndElement() && (rd.name() == u"recommends" || rd.name() == u"supports" || rd.name() == u"requires"))
                        break;
                    if (!rd.isStartElement()) continue;
                    if (rd.name() == u"control") {
                        if (rd.readElementText().trimmed().toLower() == QStringLiteral("touch"))
                            touchFound = true;
                    } else if (rd.name() == u"display_length") {
                        displayFound = true;
                        const auto a = rd.attributes();
                        const QString cmp = a.value(QStringLiteral("compare")).toString().trimmed();
                        const QString val = rd.readElementText().trimmed();
                        bool ok = false;
                        const int n = val.toInt(&ok);
                        if (ok) {
                            bool small = false;
                            if (cmp == QStringLiteral("le") || cmp == QStringLiteral("eq")) small = (n <= 360);
                            else if (cmp == QStringLiteral("lt")) small = (n <= 361);
                            else if (cmp == QStringLiteral("ge")) small = (n <= 360);
                            else small = (n <= 360);
                            if (small) displayOk = true;
                        }
                    } else {
                        rd.skipCurrentElement();
                    }
                }
            } else {
                rd.skipCurrentElement();
            }
        }
        if (rd.hasError()) { r.broken++; continue; }
        if (e.id.isEmpty() || e.name.isEmpty()) { r.broken++; continue; }
        e.name = limitStr(e.name, 120);
        e.summary = limitStr(e.summary.simplified(), 300);
        e.description = limitStr(e.description, 8000);
        e.category = mapCategory(cats);
        e.fitsPhone = touchFound && displayFound && displayOk;
        e.keywords = (kwC.isEmpty() ? kwEn : kwC).join(QLatin1Char(' '));
        ver.proprietary = isProprietaryLicence(ver.licence);
        if (e.ageRating == QStringLiteral("oars-1.1") || e.ageRating == QStringLiteral("oars-1.0")) e.ageRating.clear();
        if (!iconName.isEmpty() && !iconRoot.isEmpty()) {
            const QString p = pickBestIcon(iconRoot, iconName);
            if (!p.isEmpty()) e.icon = p;
        }
        e.versions.append(ver);
        r.entries.append(e);
    }
    if (rd.hasError()) r.fatal = true;
    return r;
}

} // namespace Taos::Store::Indexer
