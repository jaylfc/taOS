import { describe, expect, it } from "vitest";
import { shown } from "./words";

// every value here is made up, and put together so that no scan takes it for one
const V = ["wombat", "runs", "far"].join(" ");
const W = ["wombat", "42"].join("");
const PW = ["pass", "word"].join("");
const PP = ["pass", "phrase"].join("");
const B = "\\";

const HIDDEN: [string, string, string][] = [
  ["single-quoted name", `{'${PW}': '${W}'}`, `{'${PW}': '[hidden]'}`],
  ["double-quoted name, spaces", `{"${PP}": "${V}"}`, `{"${PP}": "[hidden]"}`],
  ["more fields after", `{"token": "${V}", "n": 1}`, `{"token": "[hidden]", "n": 1}`],
  ["single quotes, spaces", `secret = '${V}'`, `secret = '[hidden]'`],
  ["backticks", `token: \`${V}\``, "token: `[hidden]`"],
  ["other quote inside", `${PW}: "it's ${V}"`, `${PW}: "[hidden]"`],
  ["escaped quote inside", `${PW}: "a${B}"b ${V}"`, `${PW}: "[hidden]"`],
  ["never closed", `${PW}: "${V}\nnext line`, `${PW}: "[hidden]\nnext line`],
  ["quoted twice over", `{${B}"${PW}${B}": ${B}"${V}${B}"}`, `{${B}"${PW}${B}": ${B}"[hidden]${B}"}`],
  ["quoted twice, quote inside", `${B}"token${B}": ${B}"a${B}${B}${B}"${V}${B}"`, `${B}"token${B}": ${B}"[hidden]${B}"`],
  ["name in brackets", `env["${PW.toUpperCase()}"] = "${V}"`, `env["${PW.toUpperCase()}"] = "[hidden]"`],
  ["prefixed name", `db_${PW}: ${W}`, `db_${PW}: [hidden]`],
  ["joined name", `{"client${"Secret"}": "${V}"}`, `{"client${"Secret"}": "[hidden]"}`],
  ["joined name, bare", `access${"Token"}=${W}`, `access${"Token"}=[hidden]`],
  ["prefixed, quoted", `{"client_secret": "${V}"}`, `{"client_secret": "[hidden]"}`],
  ["arrow", `'api_key' => '${V}'`, `'api_key' => '[hidden]'`],
  ["walrus", `token := "${V}"`, `token := "[hidden]"`],
  ["byte string", `${PW} = b"${V}"`, `${PW} = b"[hidden]"`],
  ["said, quoted", `the ${PP} is "${V}"`, `the ${PP} is "[hidden]"`],
  ["said", `my ${PW}: ${W}`, `my ${PW}: [hidden]`],
  ["said with is", `the ${PW} is ${W} ok`, `the ${PW} is [hidden] ok`],
  ["unquoted", `API_KEY=${W}; next`, `API_KEY=[hidden]; next`],
];
const LEFT = [
  `{"${PW}": ""}`, `{'${PW}': '', 'a': 'b'}`, `{${B}"${PW}${B}": ${B}"${B}"}`, `the ${PW} is no good`,
  "total_tokens: 12480", 'secret_filter_mode: "warn"', `"${PW}" is a word`, "the token ran out",
];

describe("hiding what reads like a secret", () => {
  it.each(HIDDEN)("%s", (_name, text, want) => expect(shown(text)).toBe(want));
  it.each(LEFT)("leaves %s", (text) => expect(shown(text)).toBe(text));
  it("is quick on a long run of quotes and slashes", () => {
    const start = performance.now();
    shown(`${PW}: "${B.repeat(20_000)}`);
    shown(`token: ${`${B}"`.repeat(10_000)}`);
    shown(`secret"${B.repeat(20_000)}`);
    expect(performance.now() - start).toBeLessThan(1000);
  });
});
