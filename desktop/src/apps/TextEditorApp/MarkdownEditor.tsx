import React, { useEffect, useImperativeHandle, useRef } from "react";
import { Compartment, EditorState } from "@codemirror/state";
import { EditorView, keymap, lineNumbers, highlightActiveLine, drawSelection } from "@codemirror/view";
import { markdown } from "@codemirror/lang-markdown";
import { languages } from "@codemirror/language-data";
import { defaultKeymap, history, historyKeymap } from "@codemirror/commands";
import { HighlightStyle, syntaxHighlighting, defaultHighlightStyle } from "@codemirror/language";
import { tags } from "@lezer/highlight";
import { useThemeStore } from "@/stores/theme-store";

export interface MarkdownEditorHandle {
  insertAtCursor: (text: string) => void;
}

type Scheme = "light" | "dark";

const PALETTES = {
  dark: {
    heading: "#f2f2f2",
    name: "#f2f2f2",
    link: "#7dc4ff",
    code: "#a8e6a3",
    keyword: "#d9a3ff",
    string: "#f7c97a",
    comment: "#9aa0a6",
  },
  light: {
    heading: "#1a1a1a",
    name: "#1a1a1a",
    link: "#0b57d0",
    code: "#1e6b3a",
    keyword: "#7b2cbf",
    string: "#9c4a00",
    comment: "#5f6368",
  },
} as const satisfies Record<Scheme, Record<string, string>>;

/** The colours of the text for a theme; each has a contrast of 4.5 on its page. */
export function highlightColors(scheme: Scheme) {
  return PALETTES[scheme];
}

function highlightStyle(scheme: Scheme): HighlightStyle {
  const c = highlightColors(scheme);
  return HighlightStyle.define([
    { tag: tags.heading, color: c.heading, fontWeight: "bold" },
    { tag: tags.link, color: c.link, textDecoration: "underline" },
    { tag: tags.monospace, color: c.code },
    { tag: tags.comment, color: c.comment, fontStyle: "italic" },
    { tag: [tags.keyword, tags.bool, tags.null, tags.tagName], color: c.keyword },
    { tag: [tags.string, tags.number, tags.attributeName], color: c.string },
    { tag: [tags.name, tags.variableName], color: c.name },
    { tag: [tags.regexp, tags.propertyName], color: c.code },
    { tag: [tags.operator, tags.typeName], color: c.link },
    { tag: [tags.punctuation, tags.meta, tags.angleBracket, tags.processingInstruction], color: c.comment },
  ]);
}

const obsidianTheme = EditorView.theme({
  "&": {
    backgroundColor: "var(--color-shell-bg)",
    color: "var(--color-shell-text)",
    height: "100%",
    fontSize: "15px",
  },
  ".cm-content": {
    fontFamily: "'Inter', -apple-system, BlinkMacSystemFont, sans-serif",
    lineHeight: "1.75",
    padding: "24px 32px",
    caretColor: "var(--color-accent)",
  },
  ".cm-cursor": {
    borderLeftColor: "var(--color-accent)",
    borderLeftWidth: "2px",
  },
  ".cm-selectionBackground, &.cm-focused .cm-selectionBackground": {
    backgroundColor: "color-mix(in srgb, var(--color-accent) 25%, transparent) !important",
  },
  ".cm-gutters": {
    backgroundColor: "var(--color-shell-bg)",
    color: "color-mix(in srgb, var(--color-shell-text) 30%, transparent)",
    border: "none",
    paddingLeft: "8px",
  },
  ".cm-activeLineGutter": {
    backgroundColor: "transparent",
    color: "color-mix(in srgb, var(--color-shell-text) 55%, transparent)",
  },
  ".cm-activeLine": {
    backgroundColor: "color-mix(in srgb, var(--color-shell-text) 3%, transparent)",
  },
  ".cm-line": { padding: "0" },
  ".cm-scroller": { overflow: "auto" },
});

export const MarkdownEditor = React.forwardRef<
  MarkdownEditorHandle,
  { content: string; onChange: (value: string) => void }
>(function MarkdownEditor({ content, onChange }, ref) {
  const containerRef = useRef<HTMLDivElement>(null);
  const viewRef = useRef<EditorView | null>(null);
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;
  const scheme = useThemeStore((s) => s.scheme);
  const schemeRef = useRef(scheme);
  const highlightCompartment = useRef(new Compartment());

  useImperativeHandle(ref, () => ({
    insertAtCursor(text: string) {
      const view = viewRef.current;
      if (!view) return;
      const from = view.state.selection.main.from;
      view.dispatch({
        changes: { from, insert: text },
        selection: { anchor: from + text.length },
      });
      view.focus();
    },
  }));

  useEffect(() => {
    if (!containerRef.current) return;
    if (viewRef.current) {
      viewRef.current.destroy();
      viewRef.current = null;
    }
    const state = EditorState.create({
      doc: content,
      extensions: [
        lineNumbers(),
        highlightActiveLine(),
        drawSelection(),
        history(),
        keymap.of([...defaultKeymap, ...historyKeymap]),
        markdown({ codeLanguages: languages }),
        syntaxHighlighting(defaultHighlightStyle, { fallback: true }),
        highlightCompartment.current.of(syntaxHighlighting(highlightStyle(scheme))),
        obsidianTheme,
        EditorView.updateListener.of((update) => {
          if (update.docChanged) onChangeRef.current(update.state.doc.toString());
        }),
        EditorView.lineWrapping,
      ],
    });
    const view = new EditorView({ state, parent: containerRef.current });
    viewRef.current = view;
    return () => {
      view.destroy();
      viewRef.current = null;
    };
    // Mount once per note. Parent remounts via key when switching notes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (schemeRef.current === scheme) return;
    schemeRef.current = scheme;
    const view = viewRef.current;
    if (!view) return;
    view.dispatch({
      effects: highlightCompartment.current.reconfigure(syntaxHighlighting(highlightStyle(scheme))),
    });
  }, [scheme]);

  return <div ref={containerRef} className="h-full w-full" />;
});
