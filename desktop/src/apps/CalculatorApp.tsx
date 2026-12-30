import { useEffect, useRef, useState, type ClipboardEvent, type KeyboardEvent } from "react";
import { History as HistoryIcon } from "lucide-react";
import { RoundButton, useCompact } from "@/components/look";
import { copyText } from "@/lib/clipboard";
import { cn } from "@/lib/utils";
import { Display } from "./calculator/Display";
import { History } from "./calculator/History";
import { Keypad } from "./calculator/Keypad";
import { START, clearHistory, copyable, paste, press, removeSum, recall, type CalcState } from "./calculator/engine";

export function CalculatorApp({ windowId: _windowId }: { windowId: string }) {
  const [calc, setCalc] = useState<CalcState>(START);
  const [historyOpen, setHistoryOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const compact = useCompact(root);
  const historyPage = compact && historyOpen;

  useEffect(() => root.current?.focus(), []);
  useEffect(() => {
    if (!compact) setHistoryOpen(false);
  }, [compact]);

  // a removed row or the pressed "Clear history" takes the focus with it: typing must go on working
  useEffect(() => {
    if (document.activeElement === document.body) root.current?.focus();
  }, [calc.history]);

  const key = (k: string) => setCalc((s) => press(s, k));
  const pasteText = (text: string) => setCalc((s) => paste(s, text));
  const copy = (text: string) => void copyText(text);
  const showHistory = (open: boolean) => {
    setHistoryOpen(open);
    root.current?.focus();
  };

  // whatever has the focus, typing works: a key on screen takes Space, Enter is always equals
  function onKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    const target = e.target as HTMLElement;
    // a menu is drawn outside this window and handles its own keys
    if (e.defaultPrevented || !root.current?.contains(target)) return;
    if (e.ctrlKey || e.metaKey) {
      if (e.key.toLowerCase() === "c" && !window.getSelection()?.toString()) {
        e.preventDefault();
        copy(copyable(calc));
      }
      return; // Ctrl+V arrives as a paste
    }
    if (e.altKey) return;
    let k = "";
    if (e.key === "Enter") {
      if (target.closest("button:not([data-key])")) return; // that button's own Enter
      e.preventDefault();
      if (!e.repeat) key("=");
      return;
    }
    if (e.key === "Escape") {
      if (historyPage) {
        e.preventDefault();
        showHistory(false);
        return;
      }
      k = "C";
    } else if (e.key === "Backspace") k = "B";
    else if (e.key === "Delete") k = "C";
    else if (e.key === "F9") k = "N";
    else if (e.key === ",") k = ".";
    else if (e.key === "x") k = "*";
    else if (e.key.length === 1 && "0123456789.+-*/=%".includes(e.key)) k = e.key;
    if (!k) return;
    e.preventDefault();
    key(k);
  }

  function onPaste(e: ClipboardEvent) {
    e.preventDefault();
    pasteText(e.clipboardData.getData("text"));
  }

  const canRead = typeof navigator !== "undefined" && !!navigator.clipboard?.readText;
  const pasteFromClipboard = canRead
    ? () => void navigator.clipboard.readText().then(pasteText, () => pasteText(""))
    : undefined;

  return (
    <div
      ref={root}
      role="group"
      aria-label="Calculator"
      tabIndex={-1}
      onKeyDown={onKeyDown}
      onPaste={onPaste}
      className="flex h-full min-h-0 select-none bg-shell-bg text-shell-text outline-none"
    >
      {(!compact || historyOpen) && (
        <History
          sums={calc.history}
          onUse={(id) => {
            setCalc((s) => recall(s, id));
            if (compact) showHistory(false);
          }}
          onCopy={copy}
          onRemove={(id) => setCalc((s) => removeSum(s, id))}
          onClear={() => setCalc(clearHistory)}
          onClose={compact ? () => showHistory(false) : undefined}
        />
      )}
      {!historyPage && (
        <div className="flex min-w-0 flex-1 justify-center overflow-y-auto p-3">
          <div className="flex h-full max-h-[1100px] w-full max-w-[max(560px,70vh)] flex-col">
            {compact && (
              <RoundButton icon={HistoryIcon} label="History" onClick={() => showHistory(true)} />
            )}
            <Display calc={calc} onCopy={() => copy(copyable(calc))} onPaste={pasteFromClipboard} />
            <p className={cn("m-0 h-6 shrink-0 px-2 text-right text-sm text-shell-danger", !calc.notice && "invisible")}>
              {calc.notice}
            </p>
            <Keypad onPress={key} />
          </div>
        </div>
      )}
      <div role="status" className="sr-only">
        <span key={calc.said.n}>{calc.said.words}</span>
      </div>
    </div>
  );
}
