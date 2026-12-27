// SPDX-License-Identifier: AGPL-3.0-or-later
#include "units.h"

#include "calc.h"

#include <QList>
#include <QStringList>
#include <cmath>

namespace taos::search {

namespace {

enum Kind { Length, Mass, Temperature, Volume, Speed, Time, Data, Area };

struct Unit {
    const char *symbol;   // canonical short name, used in results
    Kind kind;
    double factor;        // base units per unit (length m, mass g, volume ml, speed m/s, time s, data B, area m2)
    const char *also;     // one more useful unit of the same kind
    double offset = 0;    // temperature: base = value * factor + offset, base is kelvin
};

const Unit kUnits[] = {
    { "mm", Length, 0.001, "cm" }, { "cm", Length, 0.01, "m" }, { "m", Length, 1, "cm" }, { "km", Length, 1000, "mi" },
    { "in", Length, 0.0254, "cm" }, { "ft", Length, 0.3048, "m" }, { "yd", Length, 0.9144, "m" }, { "mi", Length, 1609.344, "km" },
    { "mg", Mass, 0.001, "g" }, { "g", Mass, 1, "oz" }, { "kg", Mass, 1000, "lb" }, { "t", Mass, 1e6, "kg" },
    { "oz", Mass, 28.349523125, "g" }, { "lb", Mass, 453.59237, "kg" }, { "st", Mass, 6350.29318, "kg" },
    { "C", Temperature, 1, "F", 273.15 }, { "F", Temperature, 5.0 / 9.0, "C", 255.372222222222 }, { "K", Temperature, 1, "C", 0 },
    { "ml", Volume, 1, "l" }, { "l", Volume, 1000, "ml" }, { "UK pt", Volume, 568.26125, "ml" },
    { "UK gal", Volume, 4546.09, "l" }, { "US cup", Volume, 236.5882365, "ml" },
    { "km/h", Speed, 1 / 3.6, "mph" }, { "mph", Speed, 0.44704, "km/h" }, { "m/s", Speed, 1, "km/h" }, { "kn", Speed, 1852.0 / 3600.0, "km/h" },
    { "s", Time, 1, "min" }, { "min", Time, 60, "s" }, { "h", Time, 3600, "min" }, { "d", Time, 86400, "h" }, { "wk", Time, 604800, "d" },
    { "B", Data, 1, "KB" }, { "KB", Data, 1e3, "B" }, { "MB", Data, 1e6, "KB" }, { "GB", Data, 1e9, "MB" }, { "TB", Data, 1e12, "GB" },
    { "KiB", Data, 1024, "B" }, { "MiB", Data, 1048576, "KiB" }, { "GiB", Data, 1073741824, "MiB" }, { "TiB", Data, 1099511627776.0, "GiB" },
    { "m2", Area, 1, "ft2" }, { "ft2", Area, 0.09290304, "m2" }, { "acre", Area, 4046.8564224, "ha" }, { "ha", Area, 10000, "acre" },
};

// Names are matched case insensitively, except the data units: "mb" is not "MB" or "MiB".
struct Name { const char *name; const char *symbol; bool cased = false; };

const Name kNames[] = {
    { "mm", "mm" }, { "millimetre", "mm" }, { "millimetres", "mm" }, { "millimeter", "mm" }, { "millimeters", "mm" },
    { "cm", "cm" }, { "centimetre", "cm" }, { "centimetres", "cm" }, { "centimeter", "cm" }, { "centimeters", "cm" },
    { "m", "m" }, { "metre", "m" }, { "metres", "m" }, { "meter", "m" }, { "meters", "m" },
    { "km", "km" }, { "kilometre", "km" }, { "kilometres", "km" }, { "kilometer", "km" }, { "kilometers", "km" },
    { "in", "in" }, { "inch", "in" }, { "inches", "in" }, { "\"", "in" },
    { "ft", "ft" }, { "foot", "ft" }, { "feet", "ft" }, { "'", "ft" },
    { "yd", "yd" }, { "yard", "yd" }, { "yards", "yd" },
    { "mi", "mi" }, { "mile", "mi" }, { "miles", "mi" },
    { "mg", "mg" }, { "milligram", "mg" }, { "milligrams", "mg" }, { "milligramme", "mg" }, { "milligrammes", "mg" },
    { "g", "g" }, { "gram", "g" }, { "grams", "g" }, { "gramme", "g" }, { "grammes", "g" },
    { "kg", "kg" }, { "kilogram", "kg" }, { "kilograms", "kg" }, { "kilogramme", "kg" }, { "kilogrammes", "kg" },
    { "t", "t" }, { "tonne", "t" }, { "tonnes", "t" },
    { "oz", "oz" }, { "ounce", "oz" }, { "ounces", "oz" },
    { "lb", "lb" }, { "lbs", "lb" }, { "pound", "lb" }, { "pounds", "lb" },
    { "st", "st" }, { "stone", "st" }, { "stones", "st" },
    { "c", "C" }, { "\u00b0c", "C" }, { "degc", "C" }, { "celsius", "C" }, { "centigrade", "C" }, { "degree celsius", "C" }, { "degrees celsius", "C" },
    { "f", "F" }, { "\u00b0f", "F" }, { "degf", "F" }, { "fahrenheit", "F" }, { "degree fahrenheit", "F" }, { "degrees fahrenheit", "F" },
    { "k", "K" }, { "kelvin", "K" }, { "kelvins", "K" },
    { "ml", "ml" }, { "millilitre", "ml" }, { "millilitres", "ml" }, { "milliliter", "ml" }, { "milliliters", "ml" },
    { "l", "l" }, { "litre", "l" }, { "litres", "l" }, { "liter", "l" }, { "liters", "l" },
    { "uk pt", "UK pt" }, { "uk pint", "UK pt" }, { "uk pints", "UK pt" }, { "imperial pint", "UK pt" }, { "imperial pints", "UK pt" },
    { "uk gal", "UK gal" }, { "uk gallon", "UK gal" }, { "uk gallons", "UK gal" }, { "imperial gallon", "UK gal" }, { "imperial gallons", "UK gal" },
    { "us cup", "US cup" }, { "us cups", "US cup" },
    { "km/h", "km/h" }, { "kmh", "km/h" }, { "kph", "km/h" }, { "kmph", "km/h" }, { "kilometres per hour", "km/h" }, { "kilometers per hour", "km/h" },
    { "mph", "mph" }, { "miles per hour", "mph" },
    { "m/s", "m/s" }, { "metres per second", "m/s" }, { "meters per second", "m/s" },
    { "kn", "kn" }, { "kt", "kn" }, { "knot", "kn" }, { "knots", "kn" },
    { "s", "s" }, { "sec", "s" }, { "secs", "s" }, { "second", "s" }, { "seconds", "s" },
    { "min", "min" }, { "mins", "min" }, { "minute", "min" }, { "minutes", "min" },
    { "h", "h" }, { "hr", "h" }, { "hrs", "h" }, { "hour", "h" }, { "hours", "h" },
    { "d", "d" }, { "day", "d" }, { "days", "d" },
    { "wk", "wk" }, { "wks", "wk" }, { "week", "wk" }, { "weeks", "wk" },
    { "B", "B", true }, { "byte", "B" }, { "bytes", "B" },
    { "KB", "KB", true }, { "kilobyte", "KB" }, { "kilobytes", "KB" },
    { "MB", "MB", true }, { "megabyte", "MB" }, { "megabytes", "MB" },
    { "GB", "GB", true }, { "gigabyte", "GB" }, { "gigabytes", "GB" },
    { "TB", "TB", true }, { "terabyte", "TB" }, { "terabytes", "TB" },
    { "KiB", "KiB", true }, { "kibibyte", "KiB" }, { "kibibytes", "KiB" },
    { "MiB", "MiB", true }, { "mebibyte", "MiB" }, { "mebibytes", "MiB" },
    { "GiB", "GiB", true }, { "gibibyte", "GiB" }, { "gibibytes", "GiB" },
    { "TiB", "TiB", true }, { "tebibyte", "TiB" }, { "tebibytes", "TiB" },
    { "m2", "m2" }, { "m^2", "m2" }, { "m\u00b2", "m2" }, { "sq m", "m2" }, { "square metre", "m2" }, { "square metres", "m2" },
    { "square meter", "m2" }, { "square meters", "m2" },
    { "ft2", "ft2" }, { "ft^2", "ft2" }, { "ft\u00b2", "ft2" }, { "sq ft", "ft2" }, { "square foot", "ft2" }, { "square feet", "ft2" },
    { "acre", "acre" }, { "acres", "acre" },
    { "ha", "ha" }, { "hectare", "ha" }, { "hectares", "ha" },
};

const Unit *unitBySymbol(const QString &symbol) {
    for (const Unit &u : kUnits) if (symbol == QLatin1String(u.symbol)) return &u;
    return nullptr;
}

// The unit a name stands for, or nullptr.
const Unit *lookup(const QString &name) {
    const QString lower = name.toLower();
    for (const Name &n : kNames) {
        if (n.cased ? name == QString::fromUtf8(n.name) : lower == QString::fromUtf8(n.name)) return unitBySymbol(QLatin1String(n.symbol));
    }
    return nullptr;
}

bool isWordChar(QChar c) { return c.isLetterOrNumber() || c == QLatin1Char('/') || c == QLatin1Char('^') || c == QChar(0x00B2) || c == QChar(0x00B0); }

struct Source {
    bool ok = false;
    double base = 0;        // the amount in base units
    const Unit *unit = nullptr;   // the first unit
};

// "<amount> <unit>" or a compound "<amount> <unit> <amount> <unit>", parsed from the left. The amount is
// the longest prefix that evaluate() accepts and that is followed by a unit.
Source parseSource(const QString &s) {
    Source out;
    for (int i = s.size(); i >= 1; --i) {
        const CalcResult a = evaluate(s.left(i));
        if (!a.ok) continue;
        QString rest = s.mid(i).trimmed();
        // the unit: the longest leading part that names a unit and ends at a boundary
        const Unit *u = nullptr;
        int len = 0;
        for (int n = rest.size(); n >= 1 && !u; --n) {
            if (n < rest.size() && isWordChar(rest[n - 1]) && isWordChar(rest[n])) continue;
            u = lookup(rest.left(n).trimmed());
            if (u) len = n;
        }
        if (!u) continue;
        rest = rest.mid(len).trimmed();
        out.unit = u;
        out.base = a.value * u->factor + u->offset;
        if (rest.isEmpty()) { out.ok = true; return out; }
        // compound: a second amount and a smaller unit of the same kind (feet and inches, stone and pounds).
        // The second part has no sign of its own: "5 ft -11 in" is not accepted.
        if (rest.startsWith(QLatin1Char('-')) || rest.startsWith(QLatin1Char('+')) || rest.startsWith(QChar(0x2212))) return out;
        const Source second = parseSource(rest);
        if (!second.ok || second.unit->kind != u->kind || u->kind == Temperature) return out;
        if (!(second.unit->factor < u->factor)) return out;
        const bool pair = (QLatin1String(u->symbol) == QLatin1String("ft") && QLatin1String(second.unit->symbol) == QLatin1String("in"))
                          || (QLatin1String(u->symbol) == QLatin1String("st") && QLatin1String(second.unit->symbol) == QLatin1String("lb"));
        if (!pair) return out;
        // a leading minus covers the whole amount: "-5 ft 11 in" is -(5 ft + 11 in)
        if (a.value < 0) out.base -= second.base;
        else out.base += second.base;
        out.ok = true;
        return out;
    }
    return out;
}

QString formatUnit(double v) {
    if (!std::isfinite(v)) return QString();
    v = std::round(v * 1e6) / 1e6;
    if (v == 0) return QStringLiteral("0");
    if (std::fabs(v) >= 1e15) return formatNumber(v);
    QString t = QString::number(v, 'f', 6);
    if (t.contains(QLatin1Char('.'))) {
        while (t.endsWith(QLatin1Char('0'))) t.chop(1);
        if (t.endsWith(QLatin1Char('.'))) t.chop(1);
    }
    return t;
}

double fromBase(const Unit &u, double base) { return (base - u.offset) / u.factor; }

QString withUnit(double v, const Unit &u) {
    const QString n = formatUnit(v);
    return n.isEmpty() ? QString() : n + QLatin1Char(' ') + QLatin1String(u.symbol);
}

bool isSeparator(const QString &w) {
    const QString l = w.toLower();
    return l == QLatin1String("in") || l == QLatin1String("to") || l == QLatin1String("as");
}

}  // namespace

UnitResult convert(const QString &input) {
    UnitResult r;
    QString s = input.simplified();
    s.replace(QChar(0x2032), QLatin1Char('\'')).replace(QChar(0x2033), QLatin1Char('"'));
    s.replace(QChar(0x2019), QLatin1Char('\'')).replace(QChar(0x201D), QLatin1Char('"'));
    if (s.startsWith(QLatin1Char('='))) s = s.mid(1).trimmed();
    if (s.isEmpty() || s.size() > 256) return r;

    // The target unit is at the end: try the last one, two or three words.
    QList<int> starts;   // positions where a word begins
    for (int i = 0; i < s.size(); ++i) if (i == 0 || s[i - 1].isSpace()) starts << i;
    for (int k = 1; k <= 3 && k <= starts.size(); ++k) {
        const int at = starts[starts.size() - k];
        const Unit *target = lookup(s.mid(at));
        if (!target) continue;
        QString left = s.left(at).trimmed();
        if (left.isEmpty()) continue;
        // "in" is also inch: try the separator first, then "in" as the inch unit of the source.
        QStringList sources;
        if (left.endsWith(QLatin1Char('='))) sources << left.left(left.size() - 1).trimmed();
        else {
            const int sp = left.lastIndexOf(QLatin1Char(' '));
            const QString last = sp < 0 ? left : left.mid(sp + 1);
            if (isSeparator(last) && sp >= 0) sources << left.left(sp).trimmed();
            sources << left;
        }
        for (const QString &src : sources) {
            if (src.isEmpty()) continue;
            const Source from = parseSource(src);
            if (!from.ok || from.unit->kind != target->kind) continue;
            const double v = fromBase(*target, from.base);
            r.text = withUnit(v, *target);
            if (r.text.isEmpty()) return UnitResult();
            r.ok = true;
            r.value = v;
            r.from = src;
            const Unit *also = unitBySymbol(QLatin1String(target->also));
            if (also && also != target) r.also = withUnit(fromBase(*also, from.base), *also);
            return r;
        }
    }
    return r;
}

}  // namespace taos::search
