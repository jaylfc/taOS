// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QDBusConnection>
#include <QDBusServiceWatcher>
#include <QObject>
#include <QPointer>
#include <QVariantMap>

#include "pluginregistry.h"

// One enabled plugin as the faces see it: its declarative sections and the engine's live state, over the
// fixed engine contract (org.taos.Plugin1: GetState, Invoke, StateChanged). State values are read through
// the typed helpers, so a wrong-typed value from an engine never reaches a widget as the wrong type.
class PluginFace : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString pluginId READ pluginId CONSTANT)
    Q_PROPERTY(QString name READ name CONSTANT)
    Q_PROPERTY(QVariantList deviceSection READ deviceSection CONSTANT)
    Q_PROPERTY(QString deviceGlyph READ deviceGlyph CONSTANT)
    Q_PROPERTY(QString deviceSummary READ deviceSummary NOTIFY stateChanged)  // filled, empty when not to show
    Q_PROPERTY(QVariantList settingsSection READ settingsSection CONSTANT)
    Q_PROPERTY(QString settingsTitle READ settingsTitle CONSTANT)
    Q_PROPERTY(QString settingsVisibleIf READ settingsVisibleIf CONSTANT)
    Q_PROPERTY(bool available READ available NOTIFY stateChanged)  // the engine answers
    Q_PROPERTY(QVariantMap state READ state NOTIFY stateChanged)
    Q_PROPERTY(int revision READ revision NOTIFY stateChanged)
    Q_PROPERTY(QString errorText READ errorText NOTIFY errorChanged)
public:
    PluginFace(const PluginManifest &m, const QDBusConnection &bus, QObject *parent = nullptr);
    QString pluginId() const { return m_m.id; }
    QString name() const { return m_m.name; }
    const PluginManifest &manifest() const { return m_m; }
    QVariantList deviceSection() const { return m_m.deviceSection; }
    QString deviceGlyph() const { return m_m.deviceGlyph; }
    QString deviceSummary() const { return m_available && !m_m.deviceSummary.isEmpty() && test(m_m.deviceSummaryIf) ? fill(m_m.deviceSummary) : QString(); }
    QVariantList settingsSection() const { return m_m.settingsSection; }
    QString settingsTitle() const { return m_m.settingsTitle; }
    QString settingsVisibleIf() const { return m_m.settingsVisibleIf; }
    bool available() const { return m_available; }
    QVariantMap state() const { return m_state; }
    int revision() const { return m_rev; }
    QString errorText() const { return m_error; }
    // A state as the engine sends it (also: screens and tests without an engine). The face is then available.
    void applyState(const QVariantMap &s);

    Q_INVOKABLE bool matches(const QStringList &uuids, const QString &modalias) const { return m_m.match.matches(uuids, modalias); }
    // Typed reads of the state.
    Q_INVOKABLE QString str(const QString &key) const;
    Q_INVOKABLE int num(const QString &key, int fallback = -1) const;
    Q_INVOKABLE bool flag(const QString &key) const;
    Q_INVOKABLE QStringList list(const QString &key) const;
    // "key", "!key", "key==value", "key!=value"; empty is true.
    Q_INVOKABLE bool test(const QString &expr) const;
    // "{key}" replaced by the state's text; nothing else is interpreted.
    Q_INVOKABLE QString fill(const QString &tpl) const;
    // An action declared in the manifest, with its value (dropped for "" actions, converted for the rest).
    Q_INVOKABLE void invoke(const QString &action, const QVariant &value = QVariant());
    // Ask the plugin host to start the engine (a face is showing).
    Q_INVOKABLE void ensure();
    Q_INVOKABLE void clearError();

signals:
    void stateChanged();
    void errorChanged();

private slots:
    void onState(const QVariantMap &s);

private:
    void fetch();
    void setError(const QString &e);
    PluginManifest m_m;
    QDBusConnection m_bus;
    QDBusServiceWatcher m_watcher;
    QVariantMap m_state;
    bool m_available = false;
    int m_rev = 0;
    QString m_error;
};

// All enabled plugins for one face process (the bar, Settings). Follows the registry live: a plugin
// installed, switched or removed elsewhere appears or goes without a restart.
class PluginFaces : public QObject {
    Q_OBJECT
    Q_PROPERTY(int revision READ revision NOTIFY changed)
    Q_PROPERTY(QVariantList installed READ installed NOTIFY changed)  // every plugin, for lists and notices
public:
    PluginFaces(const PluginRegistry::Paths &paths, const QDBusConnection &bus, QObject *parent = nullptr);
    PluginRegistry *registry() { return &m_reg; }
    int revision() const { return m_rev; }
    QVariantList installed() const;
    QList<PluginFace *> faces() const;
    PluginFace *face(const QString &id) const;

    // Faces whose audio.device matcher takes this BlueZ device.
    Q_INVOKABLE QVariantList deviceFaces(const QStringList &uuids, const QString &modalias) const;
    // Faces with a settings.panel on this Settings page.
    Q_INVOKABLE QVariantList settingsFaces(const QString &page) const;
    Q_INVOKABLE void setEnabled(const QString &id, bool on);
    Q_INVOKABLE void remove(const QString &id);

signals:
    void changed();
    void announcement(const QString &text);

private:
    void rebuild();
    void hostCall(const QString &method, const QVariantList &args, std::function<bool()> fallback);
    PluginRegistry m_reg;
    QDBusConnection m_bus;
    QList<QPointer<PluginFace>> m_faces;
    int m_rev = 0;
};
