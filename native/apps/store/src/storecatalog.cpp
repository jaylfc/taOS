// SPDX-License-Identifier: AGPL-3.0-or-later
#include "storecatalog.h"

#include <QRegularExpression>
#include <QUrl>
#include <algorithm>

using namespace Qt::StringLiterals;

namespace Taos::Store {

QStringList sectionIds()
{
    return {u"discover"_s, u"apps"_s, u"agents"_s, u"models"_s, u"mcp"_s, u"studios"_s, u"plugins"_s, u"themes"_s, u"installed"_s, u"updates"_s};
}

QString sizeText(double mb)
{
    if (mb <= 0)
        return {};
    if (mb < 1024)
        return u"%1 MB"_s.arg(qRound(mb));
    const double gb = mb / 1024.0;
    return u"%1 GB"_s.arg(gb, 0, 'f', gb < 10 ? 1 : 0);
}

QString kindOf(const QString &type, const QString &category)
{
    if (type == u"model"_s)
        return u"model"_s;
    if (type == u"agent-framework"_s)
        return u"agent"_s;
    if (type == u"plugin"_s)
        return category == u"mcp"_s ? u"mcp"_s : u"plugin"_s;
    if (type == u"mcp"_s)
        return u"mcp"_s;
    if (type == u"webapp"_s)
        return u"webapp"_s;
    if (type == u"studio"_s)
        return u"studio"_s;
    return u"app"_s;
}

QString sectionOfKind(const QString &kind)
{
    if (kind == u"model"_s)
        return u"models"_s;
    if (kind == u"plugin"_s)
        return u"plugins"_s;
    if (kind == u"mcp"_s)
        return u"mcp"_s;
    if (kind == u"agent"_s)
        return u"agents"_s;
    if (kind == u"studio"_s)
        return u"studios"_s;
    return u"apps"_s;
}

QString fitFromTiers(const QJsonObject &tiers, const QString &profileId)
{
    if (tiers.isEmpty() || profileId.isEmpty())
        return {};
    if (!tiers.contains(profileId))
        return u"red"_s;
    const QJsonValue t = tiers.value(profileId);
    if (t.isString()) {
        const QString s = t.toString();
        if (s == u"unsupported"_s)
            return u"red"_s;
        if (s == u"full"_s || s == u"optimal"_s)
            return u"green"_s;
        return u"yellow"_s;
    }
    if (t.isObject())
        return u"green"_s;
    return u"yellow"_s;
}

QString fitText(const QString &fit)
{
    if (fit == u"green"_s)
        return QObject::tr("Runs well on this device");
    if (fit == u"yellow"_s)
        return QObject::tr("May run slowly on this device");
    if (fit == u"red"_s)
        return QObject::tr("Does not fit this device");
    return {};
}

QString starsText(int stars)
{
    if (stars <= 0)
        return {};
    if (stars < 1000)
        return QString::number(stars);
    return u"%1k"_s.arg(stars / 1000.0, 0, 'f', 1);
}

namespace {

QString letterOf(const QString &name)
{
    for (QChar c : name)
        if (c.isLetterOrNumber())
            return QString(c.toUpper());
    return u"?"_s;
}

QString runtimeText(const QString &runtime, const QString &method, bool needsDocker)
{
    if (runtime == u"either"_s)
        return QObject::tr("Docker or LXC container");
    if (needsDocker)
        return QObject::tr("Needs Docker");
    if (runtime == u"lxc"_s || method == u"lxc"_s)
        return QObject::tr("LXC container");
    if (method == u"pip"_s)
        return QObject::tr("Python package");
    if (method == u"script"_s)
        return QObject::tr("Install script");
    if (method == u"download"_s)
        return QObject::tr("Model download");
    return {};
}

} // namespace

QVariantMap normalizeServerEntry(const QJsonObject &o)
{
    QVariantMap e;
    const QString id = o.value(u"id"_s).toString();
    const QString type = o.value(u"type"_s).toString(u"plugin"_s);
    const QString category = o.value(u"category"_s).toString();
    const QString kind = kindOf(type, category);
    const QString name = o.value(u"name"_s).toString(id);
    e[u"id"_s] = id;
    e[u"name"_s] = name;
    e[u"type"_s] = type;
    e[u"kind"_s] = kind;
    e[u"section"_s] = sectionOfKind(kind);
    e[u"category"_s] = category;
    e[u"version"_s] = o.value(u"version"_s).toString();
    e[u"description"_s] = o.value(u"description"_s).toString();
    e[u"tagline"_s] = o.value(u"tagline"_s).toString();
    e[u"summary"_s] = o.value(u"summary"_s).toString().simplified();   // one plain line, when the catalogue has one
    e[u"icon"_s] = o.value(u"icon"_s).toString();
    e[u"letter"_s] = letterOf(name);
    const QString state = o.value(u"state"_s).toString();
    const bool installed = o.value(u"installed"_s).toBool() || state == u"installed"_s || state == u"running"_s;
    e[u"installed"_s] = installed;
    e[u"state"_s] = state;
    e[u"updateAvailable"_s] = o.value(u"update_available"_s).toBool() || o.value(u"upstream_update_available"_s).toBool();
    e[u"upstreamVersion"_s] = o.value(u"upstream_version"_s).toString();
    e[u"pinnedVersion"_s] = o.value(u"upstream_pinned_version"_s).toString();
    const QString method = o.value(u"install_method"_s).toString();
    const QString runtime = o.value(u"runtime"_s).toString();   // lxc | docker | either, when the manifest has it
    e[u"installMethod"_s] = method;
    e[u"runtime"_s] = runtime;
    // Docker is needed when the manifest says so, or says nothing and installs through docker.
    const bool needsDocker = runtime == u"docker"_s || (runtime.isEmpty() && method == u"docker"_s);
    e[u"needsDocker"_s] = needsDocker;
    e[u"runtimeText"_s] = runtimeText(runtime, method, needsDocker);
    const QJsonObject req = o.value(u"requires"_s).toObject();
    e[u"ramMb"_s] = req.value(u"ram_mb"_s).toInt();
    e[u"diskMb"_s] = req.value(u"disk_mb"_s).toInt();
    e[u"ramText"_s] = sizeText(req.value(u"ram_mb"_s).toInt());
    double sizeMb = req.value(u"disk_mb"_s).toDouble();
    QVariantList variants;
    for (const QJsonValue &v : o.value(u"variants"_s).toArray()) {
        const QJsonObject vo = v.toObject();
        QVariantMap vm;
        vm[u"id"_s] = vo.value(u"id"_s).toString();
        vm[u"name"_s] = vo.value(u"name"_s).toString(vo.value(u"id"_s).toString());
        vm[u"sizeMb"_s] = vo.value(u"size_mb"_s).toDouble();
        vm[u"sizeText"_s] = sizeText(vo.value(u"size_mb"_s).toDouble());
        vm[u"backends"_s] = vo.value(u"backend"_s).toVariant();
        variants << vm;
    }
    if (kind == u"model"_s && !variants.isEmpty()) {
        double smallest = 0;
        for (const QVariant &v : variants) {
            const double s = v.toMap().value(u"sizeMb"_s).toDouble();
            if (s > 0 && (smallest == 0 || s < smallest))
                smallest = s;
        }
        if (smallest > 0)
            sizeMb = smallest;
    }
    e[u"variants"_s] = variants;
    e[u"sizeText"_s] = sizeText(sizeMb);
    e[u"license"_s] = o.value(u"license"_s).toString();
    e[u"weightsLicense"_s] = o.value(u"weights_license"_s).toString();
    e[u"licenseClass"_s] = o.value(u"license_class"_s).toString();
    e[u"repo"_s] = o.value(u"repo"_s).toString();
    e[u"stars"_s] = o.value(u"stars"_s).toInt();
    e[u"webapp"_s] = kind == u"webapp"_s;
    if (kind == u"webapp"_s) {
        const QString url = o.value(u"url"_s).toString(o.value(u"homepage"_s).toString());
        e[u"url"_s] = url;
        e[u"host"_s] = QUrl(url).host();
    }
    e[u"fit"_s] = QString();
    e[u"fitText"_s] = QString();
    e[u"tiers"_s] = o.value(u"hardware_tiers"_s).toObject().toVariantMap();
    e[u"source"_s] = u"controller"_s;
    return e;
}

QVariantMap normalizeWebappEntry(const QJsonObject &o)
{
    QJsonObject s = o;
    s[u"type"_s] = u"webapp"_s;
    if (!s.contains(u"category"_s) && o.value(u"categories"_s).isArray() && !o.value(u"categories"_s).toArray().isEmpty())
        s[u"category"_s] = o.value(u"categories"_s).toArray().first().toString();
    QVariantMap e = normalizeServerEntry(s);
    e[u"source"_s] = u"builtin"_s;
    e[u"categories"_s] = o.value(u"categories"_s).toVariant();
    e[u"runtimeText"_s] = QObject::tr("Opens in its own browser window");
    return e;
}

namespace {
// A manifest's default_group as the engine's manifest check accepts it (native/shell/appgroups/src/manifest.cpp):
// a group name that is not "default" and a display name of 1 to 40 characters with no control characters. Anything
// else is left out, so the picker never offers a group the install would refuse.
QVariantMap suggestedGroup(const QJsonValue &v)
{
    const QJsonObject dg = v.toObject();
    const QString name = dg.value(u"name"_s).toString();
    const QString display = dg.value(u"display_name"_s).toString().trimmed();
    static const QRegularExpression nameRe(u"^[a-z][a-z0-9-]{1,30}$"_s), control(u"[\\x00-\\x1f\\x7f]"_s);
    if (!nameRe.match(name).hasMatch() || name == u"default"_s || display.isEmpty() || display.size() > 40 || display.contains(control))
        return {};
    return {{u"name"_s, name}, {u"display_name"_s, display}};
}
} // namespace

QVariantMap normalizeContainerAppEntry(const QJsonObject &o)
{
    QJsonObject s = o;
    s[u"type"_s] = u"app"_s;
    if (!s.contains(u"category"_s))
        s[u"category"_s] = u"apps"_s;
    QVariantMap e = normalizeServerEntry(s);
    e[u"kind"_s] = u"containerapp"_s;
    e[u"source"_s] = u"builtin"_s;
    e[u"license"_s] = o.value(u"licence"_s).toString();
    e[u"termsNote"_s] = o.value(u"terms_note"_s).toString();
    e[u"licenceUrl"_s] = o.value(u"licence_url"_s).toString();
    e[u"licenceRequired"_s] = o.value(u"licence_required"_s).toBool();
    e[u"publisher"_s] = o.value(u"publisher"_s).toString();
    e[u"canUpdate"_s] = o.value(u"can_update"_s).toBool();
    // "apt" and "debian" name where it comes from, not which version it is
    const QString ver = e.value(u"version"_s).toString();
    e[u"sourceVersion"_s] = ver;
    if (!ver.isEmpty() && !ver.at(0).isDigit())
        e[u"version"_s] = QString();
    e[u"windowAppId"_s] = o.value(u"window_app_id"_s).toString();
    // the group this app suggests ({name, display_name}); the install picker offers it, and the engine makes it on first use
    e[u"defaultGroup"_s] = suggestedGroup(o.value(u"default_group"_s));
    e[u"grants"_s] = o.value(u"grants"_s).toVariant();
    e[u"runtimeText"_s] = QObject::tr("Runs in an app group, apart from your files");
    return e;
}

QVariantMap normalizeDesktopPluginEntry(const QJsonObject &o)
{
    QJsonObject s;
    s[u"id"_s] = o.value(u"id"_s);
    s[u"type"_s] = u"plugin"_s;
    s[u"name"_s] = o.value(u"name"_s);
    s[u"version"_s] = o.value(u"version"_s);
    s[u"description"_s] = o.value(u"description"_s);
    s[u"license"_s] = o.value(u"license"_s);
    s[u"category"_s] = u"Devices"_s;
    if (!o.value(u"icon"_s).toString().isEmpty() && !o.value(u"package"_s).toString().isEmpty())
        s[u"icon"_s] = QUrl::fromLocalFile(o.value(u"package"_s).toString() + u'/' + o.value(u"icon"_s).toString()).toString();
    s[u"installed"_s] = o.value(u"installed"_s);
    QVariantMap e = normalizeServerEntry(s);
    e[u"kind"_s] = u"desktopplugin"_s;
    e[u"section"_s] = u"plugins"_s;
    e[u"source"_s] = u"builtin"_s;
    e[u"publisher"_s] = o.value(u"author"_s).toString();
    e[u"tagline"_s] = QObject::tr("A taOS plugin, installed for you only");
    e[u"runtimeText"_s] = QObject::tr("Installed for you only, beside taOS (never inside it). Switch it off or remove it in Settings > Apps.");
    e[u"package"_s] = o.value(u"package"_s).toString();
    e[u"notice"_s] = o.value(u"notice"_s).toString();
    // What it adds to, in words, and what it asks for (shown before Get and on the page).
    QVariantList points;
    for (const QJsonValue &p : o.value(u"extends"_s).toArray()) {
        const QString id = p.toString();
        points << QVariantMap{{u"id"_s, id},
                              {u"label"_s, id == u"audio.device"_s ? QObject::tr("The sound menu: a section under the matching Bluetooth device")
                                         : id == u"settings.panel"_s ? QObject::tr("Settings: its own panel")
                                         : QObject::tr("%1 (not drawn by this taOS)").arg(id)}};
    }
    e[u"extensionPoints"_s] = points;
    QVariantList grants;
    for (const QJsonValue &g : o.value(u"grants"_s).toArray()) {
        const QJsonObject go = g.toObject();
        const QString id = go.value(u"id"_s).toString();
        const QString label = id == u"bluetooth.device"_s ? QObject::tr("Bluetooth devices") : id == u"media.control"_s ? QObject::tr("Play and pause media")
                            : id == u"audio.state"_s ? QObject::tr("Which sound output is in use") : id == u"notifications"_s ? QObject::tr("Notifications") : id;
        grants << QVariantMap{{u"id"_s, id}, {u"label"_s, label}, {u"why"_s, go.value(u"why"_s).toString()}};
    }
    e[u"grants"_s] = grants;
    // Nothing is verified yet: never "signed". A package from the system folder is one that comes with taOS.
    e[u"signatureText"_s] = o.value(u"firstParty"_s).toBool() ? QObject::tr("Comes with taOS. Not signed: plugin signing comes later.")
                                                              : QObject::tr("Not signed. Only plugins that come with taOS can be installed for now.");
    return e;
}

// ---------------------------------------------------------------- Catalog

void Catalog::setServer(const QJsonArray &entries)
{
    m_serverArr = entries;
    rebuild();
}

void Catalog::setBuiltinWebapps(const QJsonArray &apps)
{
    m_webArr = apps;
    rebuild();
}

void Catalog::setSnapshot(const QJsonArray &entries)
{
    m_snapArr = entries;
    m_snapById.clear();
    for (const QJsonValue &v : entries)
        m_snapById.insert(v.toObject().value(u"id"_s).toString(), v.toObject());
    rebuild();
}

void Catalog::setArt(const QJsonObject &index, const QString &base)
{
    m_assetBase = base;
    m_iconOf.clear();
    m_iconExt.clear();
    m_families.clear();
    m_covers.clear();
    m_coverAlias.clear();
    const QJsonObject icons = index.value(u"icons"_s).toObject();
    for (auto it = icons.begin(); it != icons.end(); ++it)
        m_iconOf.insert(it.key(), it.value().toString());
    const QJsonObject ext = index.value(u"iconExt"_s).toObject();
    for (auto it = ext.begin(); it != ext.end(); ++it)
        m_iconExt.insert(it.key(), it.value().toString());
    for (const QJsonValue &v : index.value(u"families"_s).toArray())
        m_families.append({v.toObject().value(u"prefix"_s).toString(), v.toObject().value(u"icon"_s).toString()});
    for (const QJsonValue &v : index.value(u"covers"_s).toArray())
        m_covers.insert(v.toString());
    const QJsonObject al = index.value(u"coverAlias"_s).toObject();
    for (auto it = al.begin(); it != al.end(); ++it)
        m_coverAlias.insert(it.key(), it.value().toString());
    rebuild();
}

void Catalog::setCurated(const QJsonObject &curated)
{
    m_curated = curated;
}

QString Catalog::iconUrl(const QString &id, const QString &serverIcon) const
{
    auto url = [&](const QString &stem) {
        const QString ext = m_iconExt.value(stem);
        return ext.isEmpty() ? QString() : u"%1/icons/%2.%3"_s.arg(m_assetBase, stem, ext);
    };
    QString u = url(m_iconOf.value(id));
    if (!u.isEmpty())
        return u;
    for (const auto &f : m_families) {
        if (!f.first.isEmpty() && id.startsWith(f.first)) {
            u = url(f.second);
            if (!u.isEmpty())
                return u;
        }
    }
    if (serverIcon.startsWith(u"http://"_s) || serverIcon.startsWith(u"https://"_s) || serverIcon.startsWith(u"file:"_s)
        || serverIcon.startsWith(u"qrc:"_s))
        return serverIcon;
    return {};
}

QString Catalog::coverUrl(const QString &id) const
{
    const QString name = m_coverAlias.value(id, id);
    return m_covers.contains(name) ? u"%1/covers/%2.jpg"_s.arg(m_assetBase, name) : QString();
}

void Catalog::setContainerApps(const QJsonArray &apps)
{
    m_capArr = apps;
    rebuild();
}

void Catalog::setDesktopPlugins(const QJsonArray &plugins)
{
    m_plugArr = plugins;
    rebuild();
}

void Catalog::setProfile(const QString &profileId)
{
    m_profile = profileId;
    rebuild();
}

void Catalog::setModelFit(const QJsonArray &models)
{
    m_modelFit.clear();
    for (const QJsonValue &v : models) {
        const QJsonObject m = v.toObject();
        QString fit = m.value(u"compatibility"_s).toString();
        if (!fit.isEmpty())
            m_modelFit.insert(m.value(u"id"_s).toString(), fit);
    }
    rebuild();
}

void Catalog::setInstalled(const QSet<QString> &ids)
{
    m_installed = ids;
    m_forceInstalled.clear();
    m_forceRemoved.clear();
    rebuild();
}

void Catalog::setInstanceCounts(const QHash<QString, int> &counts)
{
    m_instances = counts;
    rebuild();
}

void Catalog::markInstalled(const QString &id, bool installed)
{
    if (installed) {
        m_forceInstalled.insert(id);
        m_forceRemoved.remove(id);
    } else {
        m_forceRemoved.insert(id);
        m_forceInstalled.remove(id);
    }
    rebuild();
}

void Catalog::rebuild()
{
    m_entries.clear();
    m_index.clear();
    auto add = [&](QVariantMap e) {
        const QString id = e.value(u"id"_s).toString();
        if (id.isEmpty())
            return;
        const int at = m_index.value(id, -1);
        if (at >= 0) {
            // a controller entry of kind webapp replaces the built-in one; otherwise the first wins
            if (e.value(u"source"_s).toString() == u"controller"_s && m_entries[at].value(u"source"_s).toString() == u"builtin"_s)
                m_entries[at] = e;
            return;
        }
        m_index.insert(id, m_entries.size());
        m_entries << e;
    };
    for (const QJsonValue &v : std::as_const(m_serverArr)) {
        const QJsonObject o = v.toObject();
        QVariantMap e = o.value(u"type"_s).toString() == u"webapp"_s ? normalizeWebappEntry(o) : normalizeServerEntry(o);
        if (o.value(u"type"_s).toString() == u"webapp"_s)
            e[u"source"_s] = u"controller"_s;
        if (e.value(u"kind"_s).toString() == u"plugin"_s && e.value(u"category"_s).toString().isEmpty()) {
            const QJsonObject s = m_snapById.value(e.value(u"id"_s).toString());
            if (s.value(u"type"_s).toString() == u"plugin"_s && s.value(u"category"_s).toString() == u"mcp"_s) {
                e[u"kind"_s] = u"mcp"_s;
                e[u"section"_s] = sectionOfKind(u"mcp"_s);
            }
        }
        add(e);
    }
    if (usingSnapshot()) {
        for (const QJsonValue &v : std::as_const(m_snapArr)) {
            QVariantMap e = normalizeServerEntry(v.toObject());
            e[u"source"_s] = u"snapshot"_s;
            add(e);
        }
    }
    for (const QJsonValue &v : std::as_const(m_webArr))
        add(normalizeWebappEntry(v.toObject()));
    for (const QJsonValue &v : std::as_const(m_capArr))
        add(normalizeContainerAppEntry(v.toObject()));
    for (const QJsonValue &v : std::as_const(m_plugArr))
        add(normalizeDesktopPluginEntry(v.toObject()));
    for (QVariantMap &e : m_entries) {
        const QString id = e.value(u"id"_s).toString();
        const QString kind = e.value(u"kind"_s).toString();
        // what a live entry lacks comes from the saved one; art is looked up for every entry
        if (m_snapById.contains(id) && e.value(u"source"_s).toString() == u"controller"_s) {
            const QJsonObject s = m_snapById.value(id);
            if (e.value(u"stars"_s).toInt() == 0)
                e[u"stars"_s] = s.value(u"stars"_s).toInt();
            if (e.value(u"tagline"_s).toString().isEmpty())
                e[u"tagline"_s] = s.value(u"tagline"_s).toString();
        }
        e[u"iconUrl"_s] = iconUrl(id, e.value(u"icon"_s).toString());
        e[u"coverUrl"_s] = coverUrl(id);
        e[u"starsText"_s] = starsText(e.value(u"stars"_s).toInt());
        QString cat = e.value(u"category"_s).toString();
        if (cat.isEmpty())
            cat = kind == u"agent"_s ? u"agent-framework"_s : e.value(u"type"_s).toString();
        e[u"categoryLabel"_s] = cat.replace(u'-', u' ');
        if (kind == u"webapp"_s) {
            const int n = m_instances.value(id);
            e[u"instances"_s] = n;
            e[u"installed"_s] = n > 0;
        } else {
            bool inst = e.value(u"installed"_s).toBool() || m_installed.contains(id);
            if (m_forceInstalled.contains(id))
                inst = true;
            if (m_forceRemoved.contains(id))
                inst = false;
            e[u"installed"_s] = inst;
            e[u"updateAvailable"_s] = inst && e.value(u"updateAvailable"_s).toBool();
        }
        QString fit = m_modelFit.value(id);
        if (fit.isEmpty() && kind != u"webapp"_s) {
            QJsonObject tiers = QJsonObject::fromVariantMap(e.value(u"tiers"_s).toMap());
            fit = fitFromTiers(tiers, m_profile);
        }
        e[u"fit"_s] = fit;
        e[u"fitText"_s] = fitText(fit);
    }
}

QVariantList Catalog::all() const
{
    QVariantList out;
    for (const QVariantMap &e : m_entries)
        out << e;
    return out;
}

QVariantMap Catalog::entry(const QString &id) const
{
    const int at = m_index.value(id, -1);
    return at < 0 ? QVariantMap() : m_entries.at(at);
}

int Catalog::score(const QVariantMap &e, const QStringList &words)
{
    if (words.isEmpty())
        return 1;
    const QString name = e.value(u"name"_s).toString().toLower();
    const QString id = e.value(u"id"_s).toString().toLower();
    const QString cat = (e.value(u"category"_s).toString() + u' ' + e.value(u"type"_s).toString()).toLower();
    const QString desc = (e.value(u"description"_s).toString() + u' ' + e.value(u"tagline"_s).toString()).toLower();
    int total = 0;
    for (const QString &w : words) {
        if (name.startsWith(w))
            total += 100;
        else if (name.contains(u' ' + w))
            total += 80;
        else if (name.contains(w))
            total += 60;
        else if (id.contains(w))
            total += 40;
        else if (cat.contains(w))
            total += 30;
        else if (desc.contains(w))
            total += 15;
        else
            return 0;   // every word must be found somewhere
    }
    return total;
}

// The chips of Apps and the category words that belong to each, the same as in the web Store (sections.ts, APP_CHIPS)
// plus the words of the desktop programs and web apps. A word nobody knows counts as a tool.
struct AppChip { const char *id; const char *label; QStringList words; };
static const QList<AppChip> &appChips()
{
    static const QList<AppChip> chips = {
        {"graphics", QT_TRANSLATE_NOOP("QObject", "Graphics"), {u"graphics"_s, u"image-gen"_s, u"video-gen"_s, u"image-runtime"_s}},
        {"office", QT_TRANSLATE_NOOP("QObject", "Office"), {u"office"_s, u"productivity"_s}},
        {"games", QT_TRANSLATE_NOOP("QObject", "Games"), {u"game"_s, u"games"_s}},
        {"internet", QT_TRANSLATE_NOOP("QObject", "Internet"),
         {u"internet"_s, u"network"_s, u"search"_s, u"infrastructure"_s, u"ai-app"_s, u"webbrowser"_s, u"communication"_s, u"social"_s, u"maps"_s}},
        {"sound-and-video", QT_TRANSLATE_NOOP("QObject", "Sound and video"),
         {u"audio"_s, u"video"_s, u"audiovideo"_s, u"media"_s, u"music"_s, u"voice"_s, u"asr-runtime"_s, u"tts-runtime"_s}},
        {"home", QT_TRANSLATE_NOOP("QObject", "Home"), {u"home"_s}},
        {"education", QT_TRANSLATE_NOOP("QObject", "Education"), {u"education"_s}},
        {"tools", QT_TRANSLATE_NOOP("QObject", "Tools"), {}},
    };
    return chips;
}

static QString chipKey(const QVariantMap &e, const QString &sec)
{
    const QString category = e.value(u"category"_s).toString();
    const QString type = e.value(u"type"_s).toString();
    if (sec == u"apps"_s) {
        for (const QString &word : {category.toLower(), type.toLower()})
            for (const AppChip &chip : appChips())
                if (chip.words.contains(word))
                    return QString::fromLatin1(chip.id);
        return u"tools"_s;
    }
    if (e.value(u"kind"_s).toString() == u"agent"_s)
        return u"agent-framework"_s;
    return category.isEmpty() ? type : category;
}

// "agents" and "mcp" are lenses over the kinds; every other section is the entry's own.
static bool inSection(const QVariantMap &e, const QString &sec)
{
    if (sec == u"agents"_s)
        return e.value(u"kind"_s).toString() == u"agent"_s;
    if (sec == u"mcp"_s)
        return e.value(u"kind"_s).toString() == u"mcp"_s;
    if (sec == u"webapps"_s)
        return e.value(u"kind"_s).toString() == u"webapp"_s;
    if (sec == u"studios"_s)
        return e.value(u"kind"_s).toString() == u"studio"_s;
    return e.value(u"section"_s).toString() == sec;
}

QVariantList Catalog::section(const QString &sec, const QString &query, const QString &chip) const
{
    const QStringList words = query.toLower().simplified().split(u' ', Qt::SkipEmptyParts);
    struct Hit { int score; int order; QVariantMap e; };
    QList<Hit> hits;
    int order = 0;
    for (const QVariantMap &e : m_entries) {
        ++order;
        if (sec == u"installed"_s) {
            if (!e.value(u"installed"_s).toBool())
                continue;
        } else if (sec == u"updates"_s) {
            if (!e.value(u"updateAvailable"_s).toBool())
                continue;
        } else if (!inSection(e, sec)) {
            continue;
        }
        if (!chip.isEmpty() && chip != u"all"_s && chipKey(e, sec) != chip)
            continue;
        const int sc = score(e, words);
        if (sc <= 0)
            continue;
        hits.append({sc, order, e});
    }
    const bool searching = !words.isEmpty();
    std::stable_sort(hits.begin(), hits.end(), [&](const Hit &a, const Hit &b) {
        if (searching && a.score != b.score)
            return a.score > b.score;
        return QString::localeAwareCompare(a.e.value(u"name"_s).toString(), b.e.value(u"name"_s).toString()) < 0;
    });
    QVariantList out;
    for (const Hit &h : hits)
        out << h.e;
    return out;
}

QVariantList Catalog::search(const QString &query) const
{
    const QStringList words = query.toLower().simplified().split(u' ', Qt::SkipEmptyParts);
    QList<QPair<int, QVariantMap>> hits;
    for (const QVariantMap &e : m_entries) {
        const int sc = score(e, words);
        if (sc > 0)
            hits.append({sc, e});
    }
    std::stable_sort(hits.begin(), hits.end(), [](const auto &a, const auto &b) {
        if (a.first != b.first)
            return a.first > b.first;
        return QString::localeAwareCompare(a.second.value(u"name"_s).toString(), b.second.value(u"name"_s).toString()) < 0;
    });
    QVariantList out;
    for (const auto &h : hits)
        out << h.second;
    return out;
}

QVariantList Catalog::chips(const QString &sec) const
{
    QHash<QString, int> counts;
    int total = 0;
    for (const QVariantMap &e : m_entries) {
        if (!inSection(e, sec))
            continue;
        ++total;
        const QString k = chipKey(e, sec);
        if (!k.isEmpty())
            counts[k]++;
    }
    if (sec == u"apps"_s) {
        QVariantList out;
        out << QVariantMap{{u"id"_s, u"all"_s}, {u"label"_s, QObject::tr("All")}, {u"count"_s, total}};
        for (const AppChip &chip : appChips())
            if (const int n = counts.value(QString::fromLatin1(chip.id)); n > 0)
                out << QVariantMap{{u"id"_s, QString::fromLatin1(chip.id)}, {u"label"_s, QObject::tr(chip.label)}, {u"count"_s, n}};
        return out;
    }
    QList<QPair<QString, int>> sorted;
    for (auto it = counts.cbegin(); it != counts.cend(); ++it)
        sorted.append({it.key(), it.value()});
    std::sort(sorted.begin(), sorted.end(), [](const auto &a, const auto &b) { return a.second != b.second ? a.second > b.second : a.first < b.first; });
    QVariantList out;
    out << QVariantMap{{u"id"_s, u"all"_s}, {u"label"_s, QObject::tr("All")}, {u"count"_s, total}};
    for (const auto &p : sorted) {
        if (out.size() > 9)
            break;
        QString label = p.first;
        label.replace(u'-', u' ');
        if (!label.isEmpty())
            label[0] = label[0].toUpper();
        out << QVariantMap{{u"id"_s, p.first}, {u"label"_s, label}, {u"count"_s, p.second}};
    }
    return out;
}

QVariantList Catalog::allAppChips()
{
    QVariantList out{QVariantMap{{u"id"_s, u"all"_s}, {u"label"_s, QObject::tr("All")}}};
    for (const AppChip &chip : appChips())
        if (QLatin1StringView(chip.id) != "home"_L1)   // no category of Flathub or Debian
            out << QVariantMap{{u"id"_s, QString::fromLatin1(chip.id)}, {u"label"_s, QObject::tr(chip.label)}};
    return out;
}

int Catalog::count(const QString &sec) const
{
    return section(sec).size();
}

QVariantList Catalog::discover() const
{
    QVariantList groups;
    auto group = [&](const QString &id, const QString &title, const QVariantList &items, int max) {
        if (items.isEmpty())
            return;
        QVariantList cut = items.mid(0, max);
        groups << QVariantMap{{u"id"_s, id}, {u"title"_s, title}, {u"items"_s, cut}, {u"total"_s, items.size()}};
    };
    QVariantList web = section(u"webapps"_s);
    // YouTube first: the entry most people reach for
    std::stable_partition(web.begin(), web.end(), [](const QVariant &v) { return v.toMap().value(u"id"_s).toString() == u"youtube"_s; });
    group(u"webapps"_s, QObject::tr("Web apps"), web, 8);
    QVariantList apps = section(u"apps"_s);
    std::stable_sort(apps.begin(), apps.end(), [](const QVariant &a, const QVariant &b) {
        return a.toMap().value(u"stars"_s).toInt() > b.toMap().value(u"stars"_s).toInt();
    });
    group(u"apps"_s, QObject::tr("Popular apps"), apps, 8);
    QVariantList models;
    for (const QVariant &v : section(u"models"_s))
        if (v.toMap().value(u"fit"_s).toString() == u"green"_s)
            models << v;
    group(u"models"_s, QObject::tr("Models that run well here"), models, 6);
    QVariantList plugs = section(u"plugins"_s);
    plugs.append(section(u"mcp"_s));
    group(u"plugins"_s, QObject::tr("Plugins and tools"), plugs, 6);
    return groups;
}

QVariantMap Catalog::discoverPage() const
{
    auto byIds = [&](const QJsonArray &ids) {
        QVariantList out;
        for (const QJsonValue &v : ids)
            if (m_index.contains(v.toString()))
                out << m_entries.at(m_index.value(v.toString()));
        return out;
    };
    auto byStars = [](QVariantList l) {
        std::stable_sort(l.begin(), l.end(), [](const QVariant &a, const QVariant &b) {
            return a.toMap().value(u"stars"_s).toInt() > b.toMap().value(u"stars"_s).toInt();
        });
        return l;
    };
    const QJsonObject picks = m_curated.value(u"shelves"_s).toObject();
    QVariantMap page;
    QVariantMap hero = entry(m_curated.value(u"featured"_s).toString());
    if (hero.isEmpty() || hero.value(u"coverUrl"_s).toString().isEmpty()) {
        hero = {};
        for (const QVariantMap &e : m_entries)
            if (e.value(u"kind"_s).toString() != u"webapp"_s && !e.value(u"coverUrl"_s).toString().isEmpty()) {
                hero = e;
                break;
            }
    }
    page[u"hero"_s] = hero;
    const QString heroId = hero.value(u"id"_s).toString();
    QVariantList shelves;
    auto shelf = [&](const QString &id, const QString &title, const QString &style, const QString &sec, QVariantList items, int max, int minCount = 1) {
        QVariantList kept;
        for (const QVariant &v : std::as_const(items))
            if (v.toMap().value(u"id"_s).toString() != heroId || id != u"popular"_s)
                kept << v;
        if (kept.size() < minCount)
            return;      // a shelf of one or two looks like a mistake
        shelves << QVariantMap{{u"id"_s, id}, {u"title"_s, title}, {u"style"_s, style}, {u"section"_s, sec},
                               {u"items"_s, QVariant(kept.mid(0, max))}, {u"total"_s, kept.size()}};
    };
    QVariantList popular = byIds(picks.value(u"popular"_s).toArray());
    if (popular.size() < 3) {
        popular.clear();
        for (const QVariantMap &e : m_entries) {
            const QString k = e.value(u"kind"_s).toString();
            if ((k == u"app"_s || k == u"agent"_s) && !e.value(u"coverUrl"_s).toString().isEmpty())
                popular << e;
        }
    }
    popular = byStars(popular);   // the stars the catalogue has: taOS does not count what people install
    shelf(u"popular"_s, QObject::tr("Popular"), u"cards"_s, u"apps"_s, popular, 6);
    QVariantList subs = byIds(picks.value(u"subscriptions"_s).toArray());
    shelf(u"subscriptions"_s, QObject::tr("Replace your subscriptions"), u"compact"_s, u"apps"_s, subs, 8, 3);
    QVariantList web = section(u"webapps"_s);
    std::stable_partition(web.begin(), web.end(), [](const QVariant &v) { return v.toMap().value(u"id"_s).toString() == u"youtube"_s; });
    shelf(u"webapps"_s, QObject::tr("Web apps"), u"compact"_s, u"apps"_s, web, 6);
    shelf(u"agents"_s, QObject::tr("Build agents with"), u"cards"_s, u"agents"_s, byStars(section(u"agents"_s)), 6);
    QVariantList models;
    for (const QVariant &v : section(u"models"_s))
        if (v.toMap().value(u"fit"_s).toString() == u"green"_s)
            models << v;
    shelf(u"models"_s, QObject::tr("Models that run well here"), u"compact"_s, u"models"_s, models, 6);
    QVariantList plugs = section(u"plugins"_s);
    plugs.append(section(u"mcp"_s));
    shelf(u"plugins"_s, QObject::tr("Plugins and tools"), u"compact"_s, u"plugins"_s, plugs, 6);
    page[u"shelves"_s] = shelves;
    return page;
}

} // namespace Taos::Store
