// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QString>

class WeatherModel {
public:
    static QString iconForCode(int code);
    static QString textForCode(int code);
};
