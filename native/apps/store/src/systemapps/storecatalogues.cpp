// SPDX-License-Identifier: AGPL-3.0-or-later
#include "storecatalogues.h"
#include "cataloguefiles.h"

#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QStandardPaths>

using namespace Qt::StringLiterals;

namespace Taos::Store {

namespace {
constexpr int kLongestRetryMs = 10 * 60 * 1000;
constexpr int kEndMs = 2000;
} // namespace

StoreCatalogues::StoreCatalogues(QObject *parent)
    : QObject(parent), m_flatpakRoots(defaultFlatpakRoots()), m_debianRoots(defaultDebianRoots())
{
    m_retryTimer.setSingleShot(true);
    connect(&m_retryTimer, &QTimer::timeout, this, &StoreCatalogues::start);
}

StoreCatalogues::~StoreCatalogues()
{
    if (!m_flatpak) return;
    m_flatpak->disconnect(this);
    m_flatpak->terminate();
    if (m_flatpak->waitForFinished(kEndMs)) return;
    m_flatpak->kill();
    m_flatpak->waitForFinished(kEndMs);
}

bool StoreCatalogues::refreshedToday() const
{
    const QFileInfo stamp(m_stampPath);
    return stamp.exists() && stamp.lastModified().secsTo(QDateTime::currentDateTime()) < 24 * 3600;
}

void StoreCatalogues::tell(const QString &source)
{
    const CatalogueFiles files = findCatalogues(m_flatpakRoots, m_debianRoots);
    const bool there = !(source == "flathub"_L1 ? files.flathub : files.debian).isEmpty();
    Q_EMIT stateChanged(source, there ? u"ready"_s : u"missing"_s);
}

void StoreCatalogues::prepare()
{
    tell(u"debian"_s);
    if (m_flatpak || m_retryTimer.isActive()) return;
    if (refreshedToday() && !findCatalogues(m_flatpakRoots, {}).flathub.isEmpty()) return end();
    start();
}

void StoreCatalogues::retry()
{
    m_retryTimer.stop();
    m_retryMs = m_firstRetryMs;
    tell(u"debian"_s);
    if (!m_flatpak) start();
}

void StoreCatalogues::start()
{
    if (QStandardPaths::findExecutable(u"flatpak"_s).isEmpty()) return end();
    m_steps = {{u"remote-add"_s, u"--user"_s, u"--if-not-exists"_s, u"flathub"_s,
                u"https://dl.flathub.org/repo/flathub.flatpakrepo"_s},
               {u"update"_s, u"--user"_s, u"--noninteractive"_s, u"--appstream"_s, u"flathub"_s}};
    Q_EMIT stateChanged(u"flathub"_s, u"building"_s);
    run(m_steps.takeFirst());
}

void StoreCatalogues::run(const QStringList &args)
{
    m_flatpak = new QProcess(this);
    // A program that starts and crashes sends both signals: only a start that failed is taken from errorOccurred.
    connect(m_flatpak, &QProcess::finished, this, [this](int code, QProcess::ExitStatus status) {
        stepEnded(status == QProcess::NormalExit && code == 0);
    });
    connect(m_flatpak, &QProcess::errorOccurred, this, [this](QProcess::ProcessError error) {
        if (error == QProcess::FailedToStart) stepEnded(false);
    }, Qt::QueuedConnection);
    m_flatpak->setStandardInputFile(QProcess::nullDevice());
    m_flatpak->setStandardOutputFile(QProcess::nullDevice());
    m_flatpak->setProcessChannelMode(QProcess::ForwardedErrorChannel);
    m_flatpak->start(u"flatpak"_s, args);
}

void StoreCatalogues::stepEnded(bool ok)
{
    m_flatpak->deleteLater();
    m_flatpak = nullptr;
    if (ok && !m_steps.isEmpty()) return run(m_steps.takeFirst());
    if (ok) {
        m_retryMs = m_firstRetryMs;
        QDir().mkpath(QFileInfo(m_stampPath).absolutePath());
        QFile stamp(m_stampPath);
        if (stamp.open(QIODevice::WriteOnly | QIODevice::Truncate))
            stamp.write(QDateTime::currentDateTimeUtc().toString(Qt::ISODate).toUtf8());
    } else {
        m_retryTimer.start(m_retryMs);
        m_retryMs = qMin(m_retryMs * 2, kLongestRetryMs);
    }
    end();
}

void StoreCatalogues::end()
{
    tell(u"flathub"_s);
    Q_EMIT finished();
}

} // namespace Taos::Store
