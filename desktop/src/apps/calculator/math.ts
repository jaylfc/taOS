// The arithmetic of the Calculator: reading a calculation, working it out and writing numbers. No eval.
// The native Calculator follows the same rules (native/apps/calculator/src/calcmath.cpp); the table
// cases.json is run against both.

// A calculation is written with these operators; "-" (ASCII) is only ever the sign of a number.
export const ADD = "+";
export const SUB = "\u2212";
export const MUL = "\u00d7";
export const DIV = "\u00f7";
/** Characters in one calculation. */
export const MAX_LENGTH = 200;

export type Value = { status: "ok"; number: number } | { status: "unfinished" | "divide-by-zero" | "too-large" };

export const isOperator = (c: string) => c === ADD || c === SUB || c === MUL || c === DIV;

/** The number being typed: what follows the last operator. May be empty or a lone sign. */
export function lastNumber(expression: string): string {
  let i = expression.length;
  while (i > 0 && !isOperator(expression.charAt(i - 1))) i--;
  return expression.slice(i);
}

const NUMBER = "(?:[0-9]+(?:\\.[0-9]*)?|\\.[0-9]+)(?:[eE][+-]?[0-9]+)?";
const WHOLE = new RegExp(`^-?${NUMBER}$`);

/** × and ÷ before + and −. */
export function evaluate(expression: string): Value {
  let sum = 0;
  let term = 0;
  let pending = ADD; // the sign of the term being built
  let factorOp = ""; // × or ÷ waiting for its right side
  let zeroDivide = false;
  let whole = true; // whole numbers only and no ÷: a small difference is a result
  let start = 0;
  for (let i = 0; i <= expression.length; i++) {
    if (i < expression.length && !isOperator(expression.charAt(i))) continue;
    const text = expression.slice(start, i);
    if (!WHOLE.test(text)) return { status: "unfinished" };
    const n = Number(text);
    whole = whole && factorOp !== DIV && Number.isInteger(n);
    start = i + 1;
    if (factorOp === MUL) term *= n;
    else if (factorOp === DIV) {
      if (n === 0) zeroDivide = true;
      else term /= n;
    } else term = n;
    const op = expression.charAt(i);
    if (op === MUL || op === DIV) {
      factorOp = op;
      continue;
    }
    factorOp = "";
    const right = pending === SUB ? -term : term;
    const next = sum + right;
    // what is left of two numbers that cancel is rounding, not a result: 0.1 + 0.2 - 0.3 is 0
    sum = !whole && Math.abs(next) < Math.max(Math.abs(sum), Math.abs(right)) * 4e-16 ? 0 : next;
    pending = op;
  }
  if (zeroDivide) return { status: "divide-by-zero" };
  if (!Number.isFinite(sum)) return { status: "too-large" };
  return { status: "ok", number: sum };
}

const SIGNIFICANT = 12;

/** 12 significant digits, an exponent from 1e12 up and below 1e-6, never "-0". */
export function format(value: number): string {
  if (value === 0 || !Number.isFinite(value)) return "0";
  // the shortest digits that read back as this number, then rounded half up, as the native app does
  const [mantissa = "", power = "0"] = Math.abs(value).toExponential().split("e");
  let exponent = Number(power);
  let digits = mantissa.replace(".", "");
  if (digits.length > SIGNIFICANT) {
    const up = digits.charAt(SIGNIFICANT) >= "5";
    digits = digits.slice(0, SIGNIFICANT);
    if (up) {
      const raised = (BigInt(digits) + 1n).toString();
      if (raised.length > SIGNIFICANT) exponent++;
      digits = raised;
    }
  }
  digits = digits.replace(/(?!^)0+$/, "");
  let out: string;
  if (exponent >= SIGNIFICANT || exponent < -6) {
    out = digits.charAt(0) + (digits.length > 1 ? `.${digits.slice(1)}` : "") + `e${exponent}`;
  } else if (exponent < 0) {
    out = `0.${"0".repeat(-exponent - 1)}${digits}`;
  } else if (digits.length <= exponent + 1) {
    out = digits + "0".repeat(exponent + 1 - digits.length);
  } else {
    out = `${digits.slice(0, exponent + 1)}.${digits.slice(exponent + 1)}`;
  }
  return value < 0 ? `-${out}` : out;
}

/** One pasted number, written the way the keys would have written it. */
function tidyNumber(n: string): string {
  const out = n.replace("E", "e").replace("e+", "e").replace(/^0+(?=[0-9])/, "");
  return out.startsWith(".") ? `0${out}` : out;
}

const OPERATORS: Record<string, string> = {
  "+": ADD, "-": SUB, [SUB]: SUB, "*": MUL, x: MUL, X: MUL, [MUL]: MUL, "/": DIV, [DIV]: DIV,
};

/** Turns pasted text into a calculation, or "" when it is not a number or a calculation. */
export function readPaste(text: string): string {
  const input = text.trim();
  if (!input || input.length > MAX_LENGTH) return "";
  const number = new RegExp(NUMBER, "y");
  let out = "";
  let i = 0;
  const skipSpace = () => {
    while (i < input.length && /\s/.test(input.charAt(i))) i++;
  };
  for (;;) {
    skipSpace();
    const sign = input.charAt(i);
    if (sign === "+" || sign === "-" || sign === SUB) {
      if (sign !== "+") out += "-";
      i++;
      skipSpace();
    }
    number.lastIndex = i;
    const found = number.exec(input);
    if (!found) return "";
    out += tidyNumber(found[0]);
    i = number.lastIndex;
    skipSpace();
    if (i >= input.length) break;
    const c = input.charAt(i++);
    if (!Object.hasOwn(OPERATORS, c)) return "";
    out += OPERATORS[c];
  }
  return out.length > MAX_LENGTH ? "" : out;
}
