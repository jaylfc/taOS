// SPDX-License-Identifier: AGPL-3.0-or-later
#include "weathermodel.h"

QString WeatherModel::iconForCode(int c) {
    if (textForCode(c).isEmpty()) return QString();
    if (c == 0 || c == 1) return QStringLiteral("clear");
    if (c == 2) return QStringLiteral("partly-cloudy");
    if (c == 3) return QStringLiteral("cloudy");
    if (c == 45 || c == 48) return QStringLiteral("fog");
    if (c >= 51 && c <= 57) return QStringLiteral("drizzle");
    if ((c >= 61 && c <= 67) || (c >= 80 && c <= 82)) return QStringLiteral("rain");
    if ((c >= 71 && c <= 77) || c == 85 || c == 86) return QStringLiteral("snow");
    if (c == 95 || c == 96 || c == 99) return QStringLiteral("thunder");
    return QString();
}

QString WeatherModel::textForCode(int c) {
    switch (c) {
    case 0: return QStringLiteral("Clear");
    case 1: return QStringLiteral("Mainly clear");
    case 2: return QStringLiteral("Partly cloudy");
    case 3: return QStringLiteral("Overcast");
    case 45: return QStringLiteral("Fog");
    case 48: return QStringLiteral("Freezing fog");
    case 51: return QStringLiteral("Light drizzle");
    case 53: return QStringLiteral("Drizzle");
    case 55: return QStringLiteral("Heavy drizzle");
    case 56: case 57: return QStringLiteral("Freezing drizzle");
    case 61: return QStringLiteral("Light rain");
    case 63: return QStringLiteral("Rain");
    case 65: return QStringLiteral("Heavy rain");
    case 66: case 67: return QStringLiteral("Freezing rain");
    case 71: return QStringLiteral("Light snow");
    case 73: return QStringLiteral("Snow");
    case 75: return QStringLiteral("Heavy snow");
    case 77: return QStringLiteral("Snow grains");
    case 80: case 81: return QStringLiteral("Rain showers");
    case 82: return QStringLiteral("Heavy showers");
    case 85: case 86: return QStringLiteral("Snow showers");
    case 95: return QStringLiteral("Thunderstorm");
    case 96: case 99: return QStringLiteral("Thunderstorm with hail");
    }
    return QString();
}
