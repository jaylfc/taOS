// SPDX-License-Identifier: AGPL-3.0-or-later
#include "indexer.h"

#include <QDir>
#include <QFileInfo>

#include <yaml.h>

using namespace Qt::StringLiterals;

namespace Taos::Store::Indexer {

namespace {

struct YEvent {
    yaml_event_type_t type = YAML_NO_EVENT;
    QString scalar;
    QString anchor;
    QString tag;
    bool isMap = false;
    bool isSeq = false;
    YEvent() = default;
    explicit YEvent(yaml_event_t &e) : type(e.type)
    {
        if (type == YAML_SCALAR_EVENT) {
            scalar = QString::fromUtf8(reinterpret_cast<const char *>(e.data.scalar.value), int(e.data.scalar.length));
            if (e.data.scalar.anchor) anchor = QString::fromUtf8(reinterpret_cast<const char *>(e.data.scalar.anchor));
            if (e.data.scalar.tag) tag = QString::fromUtf8(reinterpret_cast<const char *>(e.data.scalar.tag));
        } else if (type == YAML_ALIAS_EVENT) {
            if (e.data.alias.anchor) anchor = QString::fromUtf8(reinterpret_cast<const char *>(e.data.alias.anchor));
        } else if (type == YAML_SEQUENCE_START_EVENT) {
            isSeq = true;
        } else if (type == YAML_MAPPING_START_EVENT) {
            isMap = true;
        }
    }
};

class Parser
{
public:
    explicit Parser(const QByteArray &data)
    {
        yaml_parser_initialize(&m_parser);
        yaml_parser_set_input_string(&m_parser, reinterpret_cast<const unsigned char *>(data.constData()), size_t(data.size()));
        next();
    }
    ~Parser()
    {
        if (m_has) yaml_event_delete(&m_event);
        yaml_parser_delete(&m_parser);
    }
    bool ok() const { return !m_error; }
    const YEvent &cur() const { return m_cur; }
    bool next()
    {
        if (m_has) { yaml_event_delete(&m_event); m_has = false; }
        if (!yaml_parser_parse(&m_parser, &m_event)) {
            m_error = true;
            m_cur = YEvent();
            m_cur.type = YAML_STREAM_END_EVENT;
            return false;
        }
        m_has = true;
        m_cur = YEvent(m_event);
        return true;
    }
    bool accept(yaml_event_type_t t)
    {
        if (m_cur.type != t) return false;
        next();
        return true;
    }
    QString scalar()
    {
        QString v = m_cur.scalar;
        next();
        return v;
    }
    void skip()
    {
        if (m_cur.type == YAML_SCALAR_EVENT || m_cur.type == YAML_ALIAS_EVENT) { next(); return; }
        if (m_cur.type == YAML_SEQUENCE_START_EVENT) {
            next();
            while (ok() && m_cur.type != YAML_SEQUENCE_END_EVENT && m_cur.type != YAML_STREAM_END_EVENT) skip();
            accept(YAML_SEQUENCE_END_EVENT);
            return;
        }
        if (m_cur.type == YAML_MAPPING_START_EVENT) {
            next();
            while (ok() && m_cur.type != YAML_MAPPING_END_EVENT && m_cur.type != YAML_STREAM_END_EVENT) { skip(); skip(); }
            accept(YAML_MAPPING_END_EVENT);
            return;
        }
        next();
    }

    QString readLocalizedC()
    {
        // mapping like {C: foo, de: ...} or scalar
        if (m_cur.type == YAML_SCALAR_EVENT) return scalar();
        if (m_cur.type != YAML_MAPPING_START_EVENT) { skip(); return {}; }
        next();
        QString c;
        QString en;
        while (ok() && m_cur.type != YAML_MAPPING_END_EVENT && m_cur.type != YAML_STREAM_END_EVENT) {
            const QString key = (m_cur.type == YAML_SCALAR_EVENT) ? m_cur.scalar : QString();
            if (m_cur.type != YAML_SCALAR_EVENT) { skip(); skip(); continue; }
            next();
            const QString val = (m_cur.type == YAML_SCALAR_EVENT) ? scalar() : (skip(), QString());
            if (key == "C"_L1 && c.isEmpty()) c = val;
            else if (key.startsWith("en"_L1) && en.isEmpty()) en = val;
        }
        accept(YAML_MAPPING_END_EVENT);
        return !c.isEmpty() ? c : en;
    }

    QStringList readStringListC()
    {
        QStringList out;
        if (m_cur.type == YAML_SEQUENCE_START_EVENT) {
            next();
            while (ok() && m_cur.type != YAML_SEQUENCE_END_EVENT && m_cur.type != YAML_STREAM_END_EVENT) {
                if (m_cur.type == YAML_SCALAR_EVENT) out << scalar();
                else skip();
            }
            accept(YAML_SEQUENCE_END_EVENT);
            return out;
        }
        if (m_cur.type == YAML_MAPPING_START_EVENT) {
            next();
            QStringList en;
            while (ok() && m_cur.type != YAML_MAPPING_END_EVENT && m_cur.type != YAML_STREAM_END_EVENT) {
                const QString key = (m_cur.type == YAML_SCALAR_EVENT) ? m_cur.scalar : QString();
                if (m_cur.type != YAML_SCALAR_EVENT) { skip(); skip(); continue; }
                next();
                QStringList items;
                if (m_cur.type == YAML_SEQUENCE_START_EVENT) {
                    next();
                    while (ok() && m_cur.type != YAML_SEQUENCE_END_EVENT && m_cur.type != YAML_STREAM_END_EVENT) {
                        if (m_cur.type == YAML_SCALAR_EVENT) items << scalar();
                        else skip();
                    }
                    accept(YAML_SEQUENCE_END_EVENT);
                } else {
                    skip();
                }
                if (key == "C"_L1 && out.isEmpty()) out = items;
                else if (key.startsWith("en"_L1) && en.isEmpty()) en = items;
            }
            accept(YAML_MAPPING_END_EVENT);
            return !out.isEmpty() ? out : en;
        }
        skip();
        return out;
    }

    QString readIconName()
    {
        // Icon: {cached: [{name, width, height}, ...], stock: ...}
        QString bestName;
        int best = -1;
        if (m_cur.type != YAML_MAPPING_START_EVENT) { skip(); return {}; }
        next();
        while (ok() && m_cur.type != YAML_MAPPING_END_EVENT && m_cur.type != YAML_STREAM_END_EVENT) {
            const QString key = (m_cur.type == YAML_SCALAR_EVENT) ? m_cur.scalar : QString();
            if (m_cur.type != YAML_SCALAR_EVENT) { skip(); skip(); continue; }
            next();
            if (key == "cached"_L1) {
                if (m_cur.type == YAML_SEQUENCE_START_EVENT) {
                    next();
                    while (ok() && m_cur.type != YAML_SEQUENCE_END_EVENT && m_cur.type != YAML_STREAM_END_EVENT) {
                        if (m_cur.type == YAML_MAPPING_START_EVENT) {
                            next();
                            QString name;
                            int w = 0; int h = 0;
                            while (ok() && m_cur.type != YAML_MAPPING_END_EVENT && m_cur.type != YAML_STREAM_END_EVENT) {
                                const QString k = (m_cur.type == YAML_SCALAR_EVENT) ? m_cur.scalar : QString();
                                if (m_cur.type != YAML_SCALAR_EVENT) { skip(); skip(); continue; }
                                next();
                                if (k == "name"_L1 && m_cur.type == YAML_SCALAR_EVENT) name = scalar();
                                else if (k == "width"_L1 && m_cur.type == YAML_SCALAR_EVENT) w = scalar().toInt();
                                else if (k == "height"_L1 && m_cur.type == YAML_SCALAR_EVENT) h = scalar().toInt();
                                else skip();
                            }
                            accept(YAML_MAPPING_END_EVENT);
                            const int sz = std::max(w, h);
                            if (!name.isEmpty() && (bestName.isEmpty() || sz > best)) { bestName = name; best = sz; }
                        } else {
                            skip();
                        }
                    }
                    accept(YAML_SEQUENCE_END_EVENT);
                } else {
                    skip();
                }
            } else {
                skip();
            }
        }
        accept(YAML_MAPPING_END_EVENT);
        return bestName;
    }

private:
    yaml_parser_t m_parser;
    yaml_event_t m_event;
    bool m_has = false;
    bool m_error = false;
    YEvent m_cur;
};

QString debianIconPath(const QString &origin, const QString &iconName)
{
    if (iconName.isEmpty()) return {};
    if (iconName.contains(QStringLiteral("..")) || iconName.contains(QLatin1Char('/'))) return {};
    if (origin.isEmpty()) return {};
    const QString base = QStringLiteral("/var/lib/swcatalog/icons/") + origin;
    const QString cleanBase = QDir::cleanPath(base);
    const QString clean = QDir::cleanPath(base + QStringLiteral("/64x64/") + iconName);
    if (!clean.startsWith(cleanBase + QLatin1Char('/'))) return {};
    return clean;
}

} // namespace

ParseResult parseDebianYaml(const QByteArray &data)
{
    QString origin;   // from the head of the file
    ParseResult r;
    Parser p(data);
    if (!p.ok()) { r.fatal = true; return r; }
    // stream start
    if (p.cur().type == YAML_STREAM_START_EVENT) p.next();
    while (p.ok() && p.cur().type != YAML_STREAM_END_EVENT) {
        if (p.cur().type != YAML_DOCUMENT_START_EVENT) { p.next(); continue; }
        p.next();
        if (p.cur().type == YAML_MAPPING_START_EVENT) {
            p.next();
            Entry e;
            e.origin = QStringLiteral("debian");
            Ver ver;
            ver.source = QStringLiteral("debian");
            QString type;
            QString docOrigin = origin;
            QStringList cats;
            QStringList kw;
            while (p.ok() && p.cur().type != YAML_MAPPING_END_EVENT && p.cur().type != YAML_STREAM_END_EVENT) {
                if (p.cur().type != YAML_SCALAR_EVENT) { p.skip(); p.skip(); continue; }
                const QString key = p.scalar();
                if (key == "Type"_L1 && p.cur().type == YAML_SCALAR_EVENT) type = p.scalar();
                else if (key == "ID"_L1 && p.cur().type == YAML_SCALAR_EVENT) e.id = canonicalId(p.scalar());
                else if (key == "Package"_L1 && p.cur().type == YAML_SCALAR_EVENT) ver.package = p.scalar();
                else if (key == "Name"_L1) e.name = p.readLocalizedC();
                else if (key == "Summary"_L1) e.summary = p.readLocalizedC().simplified();
                else if (key == "Description"_L1) e.description = stripMarkup(p.readLocalizedC());
                else if (key == "ProjectLicense"_L1 && p.cur().type == YAML_SCALAR_EVENT) ver.licence = p.scalar();
                else if (key == "Categories"_L1) {
                    if (p.cur().type == YAML_SEQUENCE_START_EVENT) {
                        p.next();
                        while (p.ok() && p.cur().type != YAML_SEQUENCE_END_EVENT && p.cur().type != YAML_STREAM_END_EVENT) {
                            if (p.cur().type == YAML_SCALAR_EVENT) cats << p.scalar(); else p.skip();
                        }
                        p.accept(YAML_SEQUENCE_END_EVENT);
                    } else { p.skip(); }
                } else if (key == "Keywords"_L1) {
                    kw = p.readStringListC();
                } else if (key == "Url"_L1) {
                    if (p.cur().type == YAML_MAPPING_START_EVENT) {
                        p.next();
                        while (p.ok() && p.cur().type != YAML_MAPPING_END_EVENT && p.cur().type != YAML_STREAM_END_EVENT) {
                            const QString k = (p.cur().type == YAML_SCALAR_EVENT) ? p.scalar() : (p.skip(), QString());
                            if (k == "homepage"_L1 && p.cur().type == YAML_SCALAR_EVENT && e.homepage.isEmpty()) e.homepage = sanitizeHttpUrl(p.scalar());
                            else p.skip();
                        }
                        p.accept(YAML_MAPPING_END_EVENT);
                    } else { p.skip(); }
                } else if (key == "Icon"_L1) {
                    const QString name = p.readIconName();
                    if (!name.isEmpty() && e.icon.isEmpty()) {
                        const QString fromOrigin = debianIconPath(docOrigin, name);
                        if (!fromOrigin.isEmpty()) e.icon = fromOrigin;
                    }
                } else if (key == "Origin"_L1 && p.cur().type == YAML_SCALAR_EVENT) {
                    docOrigin = p.scalar();
                } else {
                    p.skip();
                }
            }
            p.accept(YAML_MAPPING_END_EVENT);
            if (type.isEmpty() && e.id.isEmpty()) origin = docOrigin;
            if (type == QStringLiteral("desktop-application") || type == QStringLiteral("desktop")) {
                if (e.id.isEmpty() || e.name.isEmpty()) { r.broken++; }
                else {
                    e.name = limitStr(e.name, 120);
                    e.summary = limitStr(e.summary, 300);
                    e.description = limitStr(e.description, 8000);
                    e.category = mapCategory(cats);
                    e.keywords = kw.join(QLatin1Char(' '));
                    ver.proprietary = isProprietaryLicence(ver.licence);
                    e.versions.append(ver);
                    r.entries.append(e);
                }
            }
        } else {
            p.skip();
        }
        if (p.cur().type == YAML_DOCUMENT_END_EVENT) p.next();
    }
    if (!p.ok()) r.fatal = true;
    return r;
}

} // namespace Taos::Store::Indexer
