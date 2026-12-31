// SPDX-License-Identifier: AGPL-3.0-or-later
#include "sysindex.h"
#include "sysindex_worker.h"

#include <QCoreApplication>
#include <QStandardPaths>

#include <utility>

using namespace Qt::StringLiterals;

namespace Taos::Store {

namespace {
constexpr qint64 kSameCatalogueAgainS = 600;
constexpr qint64 kAskedCountsEveryS = 60;
constexpr int kBuilderEndMs = 2000;

QString builderProgram()
{
    const QString name = u"taos-store-index"_s;
    const QString sibling = QStandardPaths::findExecutable(name, {QCoreApplication::applicationDirPath()});
    return sibling.isEmpty() ? name : sibling;
}
} // namespace

SysIndex::SysIndex(QObject *parent) : QObject(parent), m_worker(new SysIndexWorker(m_newestSearch))
{
    m_worker->moveToThread(&m_thread);
    connect(&m_thread, &QThread::finished, m_worker, &QObject::deleteLater);
    connect(m_worker, &SysIndexWorker::scanned, this, &SysIndex::onScanned);
    connect(m_worker, &SysIndexWorker::found, this, [this](quint64 number, const QList<SysApp> &apps) {
        if (number == m_newestSearch->load()) Q_EMIT found(number, apps);
    });
    connect(m_worker, &SysIndexWorker::appFound, this, &SysIndex::appFound);
    connect(m_worker, &SysIndexWorker::categoriesFound, this, &SysIndex::categoriesFound);
    m_thread.start();
}

SysIndex::~SysIndex()
{
    if (m_builder) {
        m_builder->disconnect(this);
        m_builder->terminate();
        if (!m_builder->waitForFinished(kBuilderEndMs)) {
            m_builder->kill();
            m_builder->waitForFinished(kBuilderEndMs);
        }
    }
    m_thread.quit();
    m_thread.wait();
}

void SysIndex::setIndexPath(const QString &path)
{
    m_indexPath = path;
    QMetaObject::invokeMethod(m_worker, [w = m_worker, path] { w->setIndexPath(path); });
}

void SysIndex::setRoots(const QStringList &flatpak, const QStringList &debian)
{
    m_flatpakRoots = flatpak;
    m_debianRoots = debian;
    m_rootsSet = true;
}

SysIndex::State SysIndex::state(const QString &source) const
{
    if (source == "flathub"_L1) return m_flathub;
    return source == "debian"_L1 ? m_debian : Missing;
}

void SysIndex::scan(bool asked)
{
    if (m_scanning || m_builder) {
        m_again = true;
        m_againAsked = m_againAsked || asked;
        return;
    }
    const QDateTime now = QDateTime::currentDateTimeUtc();
    m_asked = asked && (!m_askedAt.isValid() || m_askedAt.secsTo(now) >= kAskedCountsEveryS);
    if (m_asked) m_askedAt = now;
    m_scanning = true;
    QMetaObject::invokeMethod(m_worker, [w = m_worker, set = m_rootsSet, flatpak = m_flatpakRoots, debian = m_debianRoots] {
        w->scan(set ? flatpak : defaultFlatpakRoots(), set ? debian : defaultDebianRoots());
    });
}

bool SysIndex::mayBuild(const QByteArray &fingerprint)
{
    const QDateTime now = QDateTime::currentDateTimeUtc();
    if (fingerprint == m_tried && !m_asked && m_triedAt.secsTo(now) < kSameCatalogueAgainS) return false;
    m_asked = false;
    m_tried = fingerprint;
    m_triedAt = now;
    return true;
}

void SysIndex::onScanned(const ScanResult &result)
{
    m_scanning = false;
    m_usable = result.readable;
    m_broken = result.broken;
    const bool flathub = !result.files.flathub.isEmpty();
    const bool debian = !result.files.debian.isEmpty();
    const bool outdated = (flathub || debian) && (!result.readable || result.fingerprint != result.indexFingerprint);
    const bool building = outdated && mayBuild(result.fingerprint);
    const State present = building ? Building : result.readable ? Ready : Missing;
    m_flathub = flathub ? present : Missing;
    m_debian = debian ? present : Missing;
    if (building) build(result.files);
    Q_EMIT stateChanged();
    if (m_again && !m_builder) {
        m_again = false;
        scan(std::exchange(m_againAsked, false));
    }
}

void SysIndex::build(const CatalogueFiles &files)
{
    QStringList args{u"--out"_s, m_indexPath};
    for (const QString &file : files.flathub) args << u"--flathub-file"_s << file;
    for (const QString &file : files.debian) args << u"--debian-file"_s << file;
    if (!m_sameApp.isEmpty()) args << u"--same-app"_s << m_sameApp;
    if (!m_ownIds.isEmpty()) args << u"--own-ids"_s << m_ownIds;

    m_builder = new QProcess(this);
    // A program that starts and crashes sends both signals: only a start that failed is taken from errorOccurred.
    connect(m_builder, &QProcess::finished, this, &SysIndex::buildEnded);
    connect(m_builder, &QProcess::errorOccurred, this, [this](QProcess::ProcessError error) {
        if (error == QProcess::FailedToStart) buildEnded();
    }, Qt::QueuedConnection);
    m_builder->setStandardInputFile(QProcess::nullDevice());
    m_builder->setStandardOutputFile(QProcess::nullDevice());
    m_builder->setProcessChannelMode(QProcess::ForwardedErrorChannel);
    m_builder->start(m_indexer.isEmpty() ? builderProgram() : m_indexer, args);
}

// Good or bad: the next look at the disk tells what there is now. A failed build is not repeated (mayBuild).
void SysIndex::buildEnded()
{
    m_builder->deleteLater();
    m_builder = nullptr;
    m_again = false;
    scan(std::exchange(m_againAsked, false));
}

quint64 SysIndex::search(const QString &text, const QString &category, int limit, int offset)
{
    const quint64 number = ++m_number;
    m_newestSearch->store(number);
    QMetaObject::invokeMethod(m_worker, [=, w = m_worker] { w->search(number, text, category, limit, offset); });
    return number;
}

quint64 SysIndex::byId(const QString &id)
{
    const quint64 number = ++m_number;
    QMetaObject::invokeMethod(m_worker, [=, w = m_worker] { w->byId(number, id); });
    return number;
}

quint64 SysIndex::categories()
{
    const quint64 number = ++m_number;
    QMetaObject::invokeMethod(m_worker, [=, w = m_worker] { w->categories(number); });
    return number;
}

} // namespace Taos::Store
