// SPDX-License-Identifier: AGPL-3.0-or-later
#include "pluginmanifest.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QRegularExpression>

namespace {
const QRegularExpression kIdRe(QStringLiteral("^[a-z][a-z0-9-]*(\\.[a-z][a-z0-9-]*)+$"));
const QRegularExpression kActionRe(QStringLiteral("^[a-z][A-Za-z0-9]{0,39}$"));
const QRegularExpression kKeyRe(QStringLiteral("^[A-Za-z][A-Za-z0-9_]{0,39}$"));
const QRegularExpression kApiRe(QStringLiteral("^(\\d+)\\.(\\d+)$"));

QString str(const QJsonObject &o, const char *k) { return o.value(QLatin1String(k)).toString(); }

// One declarative widget: known type, its fields present, its action declared, keys well formed.
void checkWidget(const QJsonObject &w, const QVariantMap &actions, const QString &where, QStringList &errors) {
    const QString type = str(w, "type");
    const QString at = QStringLiteral("%1: %2").arg(where, type.isEmpty() ? QStringLiteral("widget") : type);
    auto needKey = [&](const char *field, bool optional = false) {
        const QJsonValue v = w.value(QLatin1String(field));
        if (v.isUndefined() && optional) return;
        if (!v.isString() || !kKeyRe.match(v.toString()).hasMatch())
            errors << QStringLiteral("%1: \"%2\" must name a state key").arg(at, QLatin1String(field));
    };
    auto needText = [&](const char *field, bool optional = false) {
        const QJsonValue v = w.value(QLatin1String(field));
        if (v.isUndefined() && optional) return;
        if (!v.isString() || v.toString().isEmpty() || v.toString().size() > 200)
            errors << QStringLiteral("%1: \"%2\" must be a short text").arg(at, QLatin1String(field));
    };
    auto needAction = [&]() {
        const QString a = str(w, "action");
        if (!actions.contains(a)) errors << QStringLiteral("%1: action \"%2\" is not declared in \"actions\"").arg(at, a);
    };
    if (w.contains(QStringLiteral("visibleIf")) && !w.value(QStringLiteral("visibleIf")).isString())
        errors << QStringLiteral("%1: \"visibleIf\" must be a text").arg(at);
    if (type == QLatin1String("status")) {
        needText("text");
    } else if (type == QLatin1String("battery")) {
        const QJsonArray cells = w.value(QStringLiteral("cells")).toArray();
        if (cells.isEmpty() || cells.size() > 3) errors << QStringLiteral("%1: 1 to 3 \"cells\"").arg(at);
        for (const QJsonValue &c : cells) {
            const QJsonObject o = c.toObject();
            if (str(o, "label").isEmpty() || !kKeyRe.match(str(o, "level")).hasMatch())
                errors << QStringLiteral("%1: each cell needs a label and a level key").arg(at);
            if (o.contains(QStringLiteral("charging")) && !kKeyRe.match(str(o, "charging")).hasMatch())
                errors << QStringLiteral("%1: \"charging\" must name a state key").arg(at);
        }
    } else if (type == QLatin1String("segmented")) {
        needText("label");
        needKey("current");
        needKey("pending", true);
        const QJsonValue opts = w.value(QStringLiteral("options"));
        if (!(opts.isString() && kKeyRe.match(opts.toString()).hasMatch()) && !(opts.isArray() && !opts.toArray().isEmpty()))
            errors << QStringLiteral("%1: \"options\" must be a state key or a list").arg(at);
        needAction();
    } else if (type == QLatin1String("toggle")) {
        needText("title");
        needText("note", true);
        needKey("bind");
        needAction();
    } else if (type == QLatin1String("rename")) {
        needText("label");
        needKey("bind");
        needAction();
    } else if (type == QLatin1String("button")) {
        needText("label");
        needAction();
    } else {
        errors << QStringLiteral("%1: unknown widget type").arg(at);
    }
}

QVariantList section(const QJsonObject &point, const QVariantMap &actions, const QString &where, QStringList &errors) {
    const QJsonValue v = point.value(QStringLiteral("section"));
    if (!v.isArray() || v.toArray().isEmpty()) {
        errors << QStringLiteral("%1: \"section\" must be a non-empty list of widgets").arg(where);
        return {};
    }
    if (v.toArray().size() > 24) errors << QStringLiteral("%1: at most 24 widgets").arg(where);
    for (const QJsonValue &w : v.toArray()) checkWidget(w.toObject(), actions, where, errors);
    return v.toArray().toVariantList();
}
}  // namespace

QString PluginApi::engineBusName(const QString &pluginId) { return QStringLiteral("org.taos.plugin.") + pluginId; }
bool PluginApi::validId(const QString &id) { return id.size() <= 100 && kIdRe.match(id).hasMatch(); }

bool DeviceMatcher::matches(const QStringList &deviceUuids, const QString &deviceModalias) const {
    for (const QString &u : uuids)
        for (const QString &d : deviceUuids)
            if (u.compare(d, Qt::CaseInsensitive) == 0) return true;
    for (const QString &m : modalias)
        if (!m.isEmpty() && deviceModalias.startsWith(m, Qt::CaseInsensitive)) return true;
    return false;
}

DeviceMatcher DeviceMatcher::fromJson(const QJsonObject &o) {
    DeviceMatcher m;
    for (const QJsonValue &v : o.value(QStringLiteral("uuids")).toArray()) m.uuids << v.toString().toLower();
    for (const QJsonValue &v : o.value(QStringLiteral("modalias")).toArray()) m.modalias << v.toString();
    return m;
}

PluginManifest PluginManifest::parse(const QByteArray &json, const QString &dir) {
    PluginManifest m;
    QJsonParseError pe;
    const QJsonDocument doc = QJsonDocument::fromJson(json, &pe);
    if (!doc.isObject()) {
        m.errors << QStringLiteral("manifest.json is not a JSON object (%1)").arg(pe.errorString());
        return m;
    }
    const QJsonObject o = doc.object();
    if (o.value(QStringLiteral("schemaVersion")) != QJsonValue(1)) m.errors << QStringLiteral("schemaVersion must be the number 1");
    m.id = str(o, "id");
    if (!PluginApi::validId(m.id)) m.errors << QStringLiteral("id \"%1\" is not a reverse-DNS id (like org.example.thing)").arg(m.id);
    m.name = str(o, "name");
    if (m.name.isEmpty() || m.name.size() > 120) m.errors << QStringLiteral("name is missing or longer than 120 characters");
    m.version = str(o, "version");
    if (m.version.isEmpty() || m.version.size() > 64) m.errors << QStringLiteral("version is missing");
    m.author = str(o, "author");
    m.description = str(o, "description").left(500);
    m.license = str(o, "license");
    m.taosApi = str(o, "taos_api");
    m.icon = str(o, "icon");
    if (!m.icon.isEmpty()) {
        const QString clean = QDir::cleanPath(m.icon);
        if (QDir::isAbsolutePath(m.icon) || clean != m.icon || clean.startsWith(QLatin1String("..")) || !(m.icon.endsWith(QLatin1String(".svg")) || m.icon.endsWith(QLatin1String(".png"))))
            m.errors << QStringLiteral("icon must be an .svg or .png inside the plugin folder");
        else if (!dir.isEmpty()) {
            const QFileInfo fi(dir + QLatin1Char('/') + m.icon);
            if (fi.isSymLink() || !fi.isFile()) m.errors << QStringLiteral("icon \"%1\" is not a file in the plugin folder").arg(m.icon);
        }
    }
    const auto api = kApiRe.match(m.taosApi);
    if (api.hasMatch()) {
        m.apiMajor = api.captured(1).toInt();
        m.apiMinor = api.captured(2).toInt();
    } else {
        m.errors << QStringLiteral("taos_api must be like \"1.0\"");
    }
    const QJsonValue sig = o.value(QStringLiteral("signature"));
    m.signature = sig.isString() ? sig.toString() : sig.isObject() ? QStringLiteral("store") : QString();
    if (m.signature.isEmpty()) m.errors << QStringLiteral("signature must be \"local\" or a store signature");

    // actions: what faces and agents may ask the engine to do
    const QJsonObject acts = o.value(QStringLiteral("actions")).toObject();
    for (auto it = acts.begin(); it != acts.end(); ++it) {
        const QString type = it.value().toString();
        if (!kActionRe.match(it.key()).hasMatch() || !(type.isEmpty() || type == QLatin1String("s") || type == QLatin1String("b") || type == QLatin1String("i")))
            m.errors << QStringLiteral("action \"%1\" must be a camelCase name with type \"\", \"s\", \"b\" or \"i\"").arg(it.key());
        else
            m.actions.insert(it.key(), type);
    }
    // grants: asked for, shown before install
    for (const QJsonValue &g : o.value(QStringLiteral("grants")).toArray()) {
        const QJsonObject go = g.toObject();
        if (!PluginApi::grants().contains(str(go, "id")) || str(go, "why").isEmpty())
            m.errors << QStringLiteral("grant \"%1\" is unknown or has no \"why\"").arg(str(go, "id"));
        m.grants << go.toVariantMap();
    }
    // engine: a program inside the plugin folder
    const QJsonObject eng = o.value(QStringLiteral("engine")).toObject();
    if (!eng.isEmpty()) {
        m.engineExec = str(eng, "exec");
        for (const QJsonValue &a : eng.value(QStringLiteral("args")).toArray()) m.engineArgs << a.toString();
        const QString clean = QDir::cleanPath(m.engineExec);
        if (m.engineExec.isEmpty() || QDir::isAbsolutePath(m.engineExec) || clean.startsWith(QLatin1String("..")) || clean != m.engineExec
            || m.engineExec.contains(QLatin1Char('\\')))
            m.errors << QStringLiteral("engine.exec must be a plain path inside the plugin folder");
        else if (!dir.isEmpty()) {
            const QFileInfo fi(dir + QLatin1Char('/') + m.engineExec);
            if (fi.isSymLink() || !fi.isFile() || !fi.isExecutable())
                m.errors << QStringLiteral("engine.exec \"%1\" is not an executable file in the plugin folder").arg(m.engineExec);
        }
    }
    // extension points
    for (const QJsonValue &v : o.value(QStringLiteral("extends")).toArray()) {
        const QString p = v.toString();
        if (PluginApi::points().contains(p)) m.extends << p;
        else m.unknownPoints << p;
    }
    if (m.extends.isEmpty() && m.unknownPoints.isEmpty()) m.errors << QStringLiteral("extends lists no extension point");
    if (m.hasPoint(QStringLiteral("audio.device"))) {
        const QJsonObject p = o.value(QStringLiteral("audio.device")).toObject();
        m.match = DeviceMatcher::fromJson(p.value(QStringLiteral("match")).toObject());
        if (m.match.isEmpty()) m.errors << QStringLiteral("audio.device: \"match\" needs uuids or modalias");
        m.deviceSection = section(p, m.actions, QStringLiteral("audio.device"), m.errors);
        m.deviceGlyph = str(p, "glyph");
        if (!m.deviceGlyph.isEmpty() && !QStringList{QStringLiteral("earbuds"), QStringLiteral("headphones"), QStringLiteral("speaker")}.contains(m.deviceGlyph))
            m.errors << QStringLiteral("audio.device: glyph must be earbuds, headphones or speaker");
        m.deviceSummary = str(p, "summary").left(80);
        m.deviceSummaryIf = str(p, "summaryIf");
    }
    if (m.hasPoint(QStringLiteral("settings.panel"))) {
        const QJsonObject p = o.value(QStringLiteral("settings.panel")).toObject();
        m.settingsTitle = str(p, "title");
        m.settingsPage = str(p, "page");
        m.settingsVisibleIf = str(p, "visibleIf");
        if (m.settingsTitle.isEmpty() || !QStringList{QStringLiteral("network"), QStringLiteral("sound")}.contains(m.settingsPage))
            m.errors << QStringLiteral("settings.panel: needs a title and a page (network or sound)");
        m.settingsSection = section(p, m.actions, QStringLiteral("settings.panel"), m.errors);
    }
    if ((m.hasPoint(QStringLiteral("audio.device")) || m.hasPoint(QStringLiteral("settings.panel"))) && m.engineExec.isEmpty())
        m.errors << QStringLiteral("audio.device and settings.panel need an engine to talk to");
    return m;
}

PluginManifest PluginManifest::load(const QString &dir) {
    QFile f(dir + QStringLiteral("/manifest.json"));
    if (QFileInfo(f.fileName()).isSymLink() || !f.open(QIODevice::ReadOnly)) {
        PluginManifest m;
        m.errors << QStringLiteral("no readable manifest.json");
        return m;
    }
    return parse(f.read(256 * 1024), dir);
}
