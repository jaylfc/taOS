// SPDX-License-Identifier: AGPL-3.0-or-later
#pragma once
#include <QString>

namespace taos::search {

struct UnitResult {
    bool ok = false;
    double value = 0;   // the converted amount, in the target unit
    QString text;       // the value formatted (at most 6 decimals, no trailing zeros) followed by the target unit
    QString from;       // the source amount and unit as typed, trimmed
    QString also;       // the same result in one more useful unit of the same kind, or empty
};

// Unit conversion: "<amount> <unit> (in|to|as|=) <unit>", where the amount is anything evaluate() accepts,
// and compound amounts: "5 ft 11 in cm", "5 ft 11 in in cm", "5'11\" in cm", "11 st 4 lb in kg".
// Length, mass, temperature, volume (UK pint, UK gallon, US cup), speed, time, data (KB = 1000 B, KiB = 1024 B)
// and area. Units of different kinds, unknown units and input longer than 256 characters are not ok.
// Pure: no network, no files. No currency.
UnitResult convert(const QString &input);

}  // namespace taos::search
