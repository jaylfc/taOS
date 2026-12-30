// What the Calculator shows and what its keys do, as plain values. The native twin is
// native/apps/calculator/src/calcengine.cpp: the same keys, words and results.
import { ADD, DIV, MAX_LENGTH, MUL, SUB, evaluate, format, isOperator, lastNumber, readPaste } from "./math";

export interface Sum {
  id: number;
  expression: string;
  result: string;
}

export interface CalcState {
  expression: string;
  result: string;
  /** A result or an error is showing. */
  done: boolean;
  /** The result line says what went wrong. */
  failed: boolean;
  notice: string;
  /** Newest first, this window only. */
  history: Sum[];
  /** Words for a screen reader; `n` changes each time something is said. */
  said: { words: string; n: number };
}

export const START: CalcState = {
  expression: "0", result: "", done: false, failed: false, notice: "", history: [], said: { words: "", n: 0 },
};

const MAX_HISTORY = 200;

const say = (s: CalcState, words: string): CalcState => ({ ...s, said: { words, n: s.said.n + 1 } });
const fail = (s: CalcState, status: string): CalcState => {
  const words = status === "divide-by-zero" ? "Cannot divide by zero" : "Number too large";
  return say({ ...s, result: words, done: true, failed: true }, words);
};
const cleared = (s: CalcState): CalcState => ({ ...s, expression: "0", result: "", done: false, failed: false });

function digit(s: CalcState, d: string): CalcState {
  if (s.done) return { ...cleared(s), expression: d };
  const n = lastNumber(s.expression);
  if (n.includes("e")) return s;
  if (n === "0" || n === "-0") return { ...s, expression: s.expression.slice(0, -1) + d };
  return s.expression.length < MAX_LENGTH ? { ...s, expression: s.expression + d } : s;
}

function point(s: CalcState): CalcState {
  if (s.done) return { ...cleared(s), expression: "0." };
  const n = lastNumber(s.expression);
  if (n.includes(".") || n.includes("e") || s.expression.length >= MAX_LENGTH - 1) return s;
  return { ...s, expression: s.expression + (n === "" || n === "-" ? "0." : ".") };
}

function operator(s: CalcState, o: string): CalcState {
  let e = s.done && !s.failed ? s.result : s.expression;
  const base = s.done ? { ...s, result: "", done: false, failed: false } : s;
  const n = lastNumber(e);
  if (n === "" || n === "-") {
    // after × or ÷ a minus is the sign of the next number
    const last = e.slice(-1);
    if (o === SUB && (last === "-" || last === MUL || last === DIV)) {
      return { ...base, expression: last === "-" || e.length >= MAX_LENGTH ? e : `${e}-` };
    }
    if (n === "-") e = e.slice(0, -1);
    if (isOperator(e.slice(-1))) e = e.slice(0, -1);
    e = e || "0";
  }
  return { ...base, expression: e.length < MAX_LENGTH ? e + o : e };
}

function backspace(s: CalcState): CalcState {
  if (s.done) {
    // after an error, back to the calculation to put it right
    return s.failed ? { ...s, result: "", done: false, failed: false } : cleared(s);
  }
  const n = lastNumber(s.expression);
  // a number with an exponent was worked out, not typed: it goes as a whole
  const e = s.expression.slice(0, -(n.includes("e") ? n.length : 1));
  return { ...s, expression: e === "" || e === "-" ? "0" : e };
}

function negate(s: CalcState): CalcState {
  if (s.done) {
    if (s.failed || s.result === "0") return s;
    const expression = s.result.startsWith("-") ? s.result.slice(1) : `-${s.result}`;
    return { ...s, expression, result: "", done: false };
  }
  const n = lastNumber(s.expression);
  const head = s.expression.slice(0, s.expression.length - n.length);
  if (n.startsWith("-")) return { ...s, expression: head + n.slice(1) || "0" };
  if (n === "0" || s.expression.length >= MAX_LENGTH) return s;
  return { ...s, expression: `${head}-${n}` };
}

function percent(s: CalcState): CalcState {
  if (s.done && s.failed) return s;
  const v = evaluate(s.done ? s.result : s.expression);
  if (v.status === "unfinished") return s;
  if (v.status !== "ok") return fail(s, v.status);
  return { ...s, expression: format(v.number / 100), result: "", done: false };
}

function equals(s: CalcState): CalcState {
  if (s.done) return s;
  const v = evaluate(s.expression);
  if (v.status === "unfinished") return s;
  if (v.status !== "ok") return fail(s, v.status);
  const result = format(v.number);
  let history = s.history;
  if ([...s.expression].some(isOperator)) { // "5 = 5" is not worth keeping
    const id = (history[0]?.id ?? 0) + 1;
    history = [{ id, expression: s.expression, result }, ...history].slice(0, MAX_HISTORY);
  }
  return say({ ...s, result, done: true, history }, `Result ${result}`);
}

const OPERATOR_KEYS: Record<string, string> = { "+": ADD, "-": SUB, "*": MUL, "/": DIV };

/** One key: 0-9 . + - * / = % C (clear) B (backspace) N (plus or minus). */
export function press(state: CalcState, key: string): CalcState {
  const s = state.notice ? { ...state, notice: "" } : state;
  if (/^[0-9]$/.test(key)) return digit(s, key);
  switch (key) {
    case ".": return point(s);
    case "+": case "-": case "*": case "/": return operator(s, OPERATOR_KEYS[key]!);
    case "=": return equals(s);
    case "%": return percent(s);
    case "C": return cleared(s);
    case "B": return backspace(s);
    case "N": return negate(s);
    default: return s;
  }
}

/** Puts a whole number or calculation where the number being typed is. */
function insert(s: CalcState, text: string): CalcState {
  const from = s.done ? cleared(s) : s;
  const next = from.expression.slice(0, from.expression.length - lastNumber(from.expression).length) + text;
  return next.length <= MAX_LENGTH ? { ...from, expression: next } : from;
}

export function paste(state: CalcState, text: string): CalcState {
  const s = { ...state, notice: "" };
  const read = readPaste(text);
  if (read) return insert(s, read);
  const words = "Cannot paste that";
  return say({ ...s, notice: words }, words);
}

export function recall(state: CalcState, id: number): CalcState {
  const sum = state.history.find((h) => h.id === id);
  return sum ? insert({ ...state, notice: "" }, sum.result) : state;
}

export const removeSum = (s: CalcState, id: number): CalcState => ({ ...s, history: s.history.filter((h) => h.id !== id) });
export const clearHistory = (s: CalcState): CalcState => ({ ...s, history: [] });

/** What copy takes: the result, else the calculation. */
export const copyable = (s: CalcState) => (s.done && !s.failed ? s.result : s.expression);
