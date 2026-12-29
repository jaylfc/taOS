// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
// Settings > Graphics cards & memory: the face's engine. Reads the controller's cards (GET /api/gpu/devices) and
// stored placements (GET /api/gpu/placement), lists the apps in this computer's app groups (taos-appgroups groups,
// list and placement get, all --json), and applies a choice through the controller (PUT/DELETE
// /api/gpu/placement/{kind}/{id}) or, for an app in an app group, through taos-appgroups placement set|clear
// (src/gpupagegroups.cpp).
// It never restarts anything: the page asks the person first and says what a change does to running work.
#include <QHash>
#include <QJsonObject>
#include <QObject>
#include <functional>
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
    // ramCapApplies, cardsChoosable, cardsNote, unavailableCards}
    // unavailableCards: the controller's cards this computer cannot hand to an app in an app group.
    Q_PROPERTY(QVariantMap subject READ subject NOTIFY subjectChanged)
    Q_PROPERTY(bool busy READ busy NOTIFY applyChanged)
    Q_PROPERTY(QString applyError READ applyError NOTIFY applyChanged)
    Q_PROPERTY(QString applyNotice READ applyNotice NOTIFY applyChanged)
    // A deep link to a group with several apps lists only that group's apps ("" when everything shows).
    Q_PROPERTY(QString groupFilterName READ groupFilterName NOTIFY changed)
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

    QString groupFilterName() const;
    Q_INVOKABLE void clearGroupFilter();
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
    struct Subject {
        QString kind, id, name;
        GpuPlacement::Choice choice;
        QString group;             // an app in an app group: its group
        bool asksCompute = false;  // ... and whether it asks for a CUDA card (the gpu-compute grant)
        QString manifestLimit;     // ... the memory limit its manifest asks for ("none": no limit)
        int defaultRamMib = -1;    // ... and the limit it gets with no setting of its own (-1: none)
        // the limit that holds now: its own, or the default
        int ramMib() const { return choice.ramLimitMib == -1 ? defaultRamMib : choice.ramLimitMib > 0 ? choice.ramLimitMib : -1; }
    };
    Taos::Client *client() const;
    void loadAppGroups(int gen);
    void runJson(const QStringList &args, int gen, const std::function<void(const QJsonObject &)> &take);
    void takeGroupApps();
    void openGroup(const QString &group);
    QString labelOf(const Subject &s) const;
    void groupAppView(const Subject &s, QVariantMap *v) const;
    // What a choice (or, with removedLimitMib, a reset) does to an app in an app group, in plain words.
    QString groupAppSentence(const Subject &s, const GpuPlacement::Choice &c, int removedLimitMib = -1) const;
    void applyGroupApp(const GpuPlacement::Choice &c);
    void finishLoad();
    Subject *find(const QString &kind, const QString &id);
    void addSubject(const QString &kind, const QString &id, const QString &name);
    void setApplyResult(bool ok, const QString &text);
    void runAppGroups(const QStringList &args, const GpuPlacement::Choice &c);
    void storedNotApplied(const GpuPlacement::Choice &c, const QString &why);
    void putController(const GpuPlacement::Choice &c);
    void takeDevices(const QJsonObject &doc);
    void stored(const GpuPlacement::Choice &c, const QString &notice);

    QPointer<Taos::Client> m_client;
    QPointer<Taos::EventStream> m_stream;
    QString m_appGroups;
    QHash<QString, QString> m_localCards;     // uuid -> PCI address of this computer's NVIDIA cards
    QHash<QString, QString> m_groupNames;     // group -> display name
    QHash<QString, QString> m_groupMemory;    // group -> its default memory limit ("8GiB", empty: none)
    QJsonObject m_groupPlacements;            // taos-appgroups placement get: {app: {gpus, memory}}
    bool m_placementVerb = false;             // placement get answered: this taos-appgroups has the verb
    QString m_groupFilter;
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
