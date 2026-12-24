// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QByteArray>
#include <QString>
#include <QVector>

// Mono 48 kHz 16 bit samples: the one shape every sound is played in.
namespace Wav {
constexpr int kRate = 48000;
// Reads 16 bit PCM WAV (mono or stereo, any rate; mixed down to mono and resampled to 48 kHz). Every length is
// checked against the buffer: a damaged or hostile file gives an error, never a read past the end.
bool parse(const QByteArray &bytes, QVector<qint16> *out, QString *error);
QByteArray write(const QVector<qint16> &mono48k);
// A copy with `ms` of silence in front.
QVector<qint16> withLeadIn(const QVector<qint16> &pcm, int ms);
// Scales down (never up) so the peak is at most -1 dBFS.
void limitPeak(QVector<qint16> *pcm);
int durationMs(const QVector<qint16> &pcm);
}  // namespace Wav
