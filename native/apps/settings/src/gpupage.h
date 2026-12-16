// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Settings > Graphics cards & memory: the face's engine. Reads the controller's cards (GET /api/gpu/devices) and
// stored placements (GET /api/gpu/placement), lists app groups (taos-appgroups groups --json), and applies a choice
// through the controller (PUT/DELETE /api/gpu/placement/{kind}/{id}) or through taos-appgroups for an app group.
// It never restarts anything: the page asks the person first and says what a change does to running work.
#include <QObject>
#include <QPointer>
#include <QStringList>
#include <QVariantList>
#include <QVariantMap>

#include "gpuplacement.h"

#include "taosqt/client.h"
#include "taosqt/eventstream.h"

namespace TaosSettings {

class GpuPage : public QObject {
    Q_OBJECT
    // "loading", "ready", "error" (message says why and what to do)
    Q_PROPERTY(QString phase READ phase NOTIFY changed)
    Q_PROPERTY(QString message READ message NOTIFY changed)
    Q_PROPERTY(bool probeAvailable READ probeAvailable NOTIFY changed)
    Q_PROPERTY(QVariantList cards READ cards NOTIFY changed)
    // [{kind, id, name, kindLabel, summary}]
    Q_PROPERTY(QVariantList subjects READ subjects NOTIFY changed)
    // The subject being edited ({} when the list shows): {kind, id, name, kindLabel, anyCard, gpus, ramLimitMib,
    // ramCapApplies}
    Q_PROPERTY(QVariantMap subject READ subject NOTIFY subjectChanged)
    Q_PROPERTY(bool busy READ busy NOTIFY applyChanged)
    Q_PROPERTY(QString applyError READ applyError NOTIFY applyChanged)
    Q_PROPERTY(QString applyNotice READ applyNotice NOTIFY applyChanged)
    // True while the page shows: follows the controller's card stream for live use.
    Q_PROPERTY(bool active READ active WRITE setActive NOTIFY activeChanged)
public:
    explicit GpuPage(QObject *parent = nullptr);

    // Tests and screenshots: a client on a fake controller, and the taos-appgroups program to run.
    void setClient(Taos::Client *c) { m_client = c; }
    void setAppGroupsProgram(const QString &p) { m_appGroups = p; }
    QString appGroupsProgram() const;

    QString phase() const { return m_phase; }
    QString message() const { return m_message; }
    bool probeAvailable() const { return m_devices.probeAvailable; }
    QVariantList cards() const;
    QVariantList subjects() const;
    QVariantMap subject() const;
    bool busy() const { return m_busy; }
    QString applyError() const { return m_applyError; }
    QString applyNotice() const { return m_applyNotice; }
    bool active() const { return m_stream != nullptr; }
    void setActive(bool on);

    Q_INVOKABLE void refresh();
    // Open one subject (a row, or a deep link "kind:id" from `taos-settings --subject`).
    Q_INVOKABLE void select(const QString &kind, const QString &id, const QString &name = QString());
    Q_INVOKABLE bool selectToken(const QString &token);
    Q_INVOKABLE void closeSubject();
    Q_INVOKABLE QString effect(bool anyCard, const QStringList &gpus, int ramLimitMib) const;
    Q_INVOKABLE QString restartNote() const;
    // What "Reset to any card" does to the open subject (says so when a memory limit goes with it).
    Q_INVOKABLE QString resetEffect() const;
    // Apply to the open subject. Call only after the person confirmed the prompt.
    Q_INVOKABLE void apply(bool anyCard, const QStringList &gpus, int ramLimitMib);
    // Back to the default: any card, no cap (DELETE on the controller; "any"/"none" for an app group).
    Q_INVOKABLE void resetToDefault();
    Q_INVOKABLE void clearApplyMessages();

signals:
    void changed();
    void subjectChanged();
    void applyChanged();
    void applied(bool ok);
    void activeChanged();

private:
    struct Subject { QString kind, id, name; GpuPlacement::Choice choice; };
    Taos::Client *client() const;
    void loadPlacements();
    void loadAppGroups(int gen);
    void finishLoad();
    Subject *find(const QString &kind, const QString &id);
    void addSubject(const QString &kind, const QString &id, const QString &name);
    void setApplyResult(bool ok, const QString &text);
    void runAppGroups(const QStringList &args, const GpuPlacement::Choice &c);
    void putController(const GpuPlacement::Choice &c);
    void takeDevices(const QJsonObject &doc);
    void stored(const GpuPlacement::Choice &c, const QString &notice);

    QPointer<Taos::Client> m_client;
    QPointer<Taos::EventStream> m_stream;
    QString m_appGroups;
    QString m_phase = QStringLiteral("loading");
    QString m_message;
    GpuPlacement::Devices m_devices;
    QList<Subject> m_subjects;
    QString m_openKind, m_openId;
    QString m_pendingToken;
    int m_pending = 0;
    int m_loadGen = 0;   // which refresh the answers on their way belong to
    QString m_loadError;
    bool m_busy = false;
    QString m_applyError, m_applyNotice;
};

} // namespace TaosSettings
