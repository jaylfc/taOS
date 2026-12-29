#include "dirwatch.h"
namespace Taos::FilesApp {
DirWatch::DirWatch(QObject *parent) : QObject(parent) {}
DirWatch::~DirWatch() = default;
bool DirWatch::watch(const QString &) { return false; }
void DirWatch::stop() {}
void DirWatch::drain() {}
}
