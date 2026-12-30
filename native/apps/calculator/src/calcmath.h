// SPDX-License-Identifier: AGPL-3.0-or-later
// The arithmetic of the Calculator: reading a calculation, working it out and writing numbers. No state and no
// script engine. The web Calculator follows the same rules (desktop/src/apps/calculator/engine.ts); the table
// tests/cases.json is run against both.
#pragma once
#include <QString>

namespace Taos::Apps::Calc {

// A calculation is written with these operators; "-" (ASCII) is only ever the sign of a number.
inline constexpr QChar Add = u'+';
inline constexpr QChar Sub = u'\u2212';
inline constexpr QChar Mul = u'\u00d7';
inline constexpr QChar Div = u'\u00f7';
inline constexpr int MaxLength = 200; // characters in one calculation

enum class Status { Ok, Unfinished, DivideByZero, TooLarge };
struct Value {
    Status status = Status::Unfinished;
    double number = 0;
};

bool isOperator(QChar c);
/// The number being typed: what follows the last operator. May be empty or a lone sign.
QString lastNumber(const QString &expression);
/// × and ÷ before + and −.
Value evaluate(const QString &expression);
/// 12 significant digits, an exponent from 1e12 up and below 1e-6, never "-0".
QString format(double number);
/// Turns pasted text into a calculation, or "" when it is not a number or a calculation.
QString readPaste(const QString &text);

} // namespace Taos::Apps::Calc
