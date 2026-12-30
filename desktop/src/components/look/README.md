# look: the shared parts of the new look (web)

Every web app is built from these; no app draws its own. Names, sizes and
states follow the native parts (`Taos.Apps`). Import from `@/components/look`.

| Part | Required props | Optional |
| --- | --- | --- |
| `Avatar` | `id` | `name`, `size` (32, 38, 40, 44, 64 or `"row"`), `color`, `picture`, `icon`, `person`, `offline`, `className` |
| `PersonRow` | `id`, `name` | `status`, `time`, `newCount`, `dot`, `attention`, `problem`, `labels`, `selected`, `offline`, `color`, `picture`, `icon`, `person`, button props |
| `GroupHeader` | `title`, `open` | `count`, `tone`, `onOpenChange`, `controls`, `className` |
| `PillButton` | (words as children) | `variant` (`tint`, `primary`), `danger`, `icon`, `accessibleName`, button props |
| `RoundButton` | `icon`, `label` | `primary`, button props |
| `SearchField` | `value`, `onChange` | `label`, `onEscape`, `placeholder`, input props |
| `AskCard` | `question`, `onApprove`, `onReject`, `onOpen` | `detail`, `onReply`, `approveLabel`, `rejectLabel`, `className` |
| `SideList` | `title` | `actionIcon` + `actionLabel` + `onAction`, `query` + `onQueryChange`, `searchLabel`, `searchPlaceholder`, `filterIcon` + `filterLabel` + `onFilter` + `filterActive`, `children`, `className` |
| `SideItem` | `icon`, `label` | `count`, `selected`, button props |
| `PillTabs` | `label`, `tabs` (`{id, label, panelId?}`), `active`, `onSelect` | `id` (tab ids become `<id>-tab-<tab id>`), `className` |
| `GroupCard` | `children` (one per row) | `label`, `className` |
| `Toggle` | `label`, `checked`, `onChange` | button props |
| `Segmented` | `label`, `options` (`{id, label, hint?}`), `value`, `onPick` | `disabled`, `className` |
| `Dialog` | `title`, `onClose` | `children`, `actions`, `busy`, `label`, `className` |

`useMenu(items)` gives a thing one menu for right-click, the menu key and a long
press: spread `bind`, render `node`; a visible "More" button calls `openFrom` with
itself. `useCompact(ref)` is true on a phone and in
a narrow window, where an app shows one page at a time.

`avatarColor(id)` gives the steady colour name (`Tone`) for an id; the native
apps work out the same one.

Rules:

- Colours are theme tokens only (`shell-*`, `accent`). The tone colours are in
  `src/theme/look-tokens.css`. A test fails on a fixed colour in this folder.
- Every control works from the keyboard and shows a focus ring; motion stops
  with `prefers-reduced-motion`.
- Phone sizes start below 768 px (`max-md:`).
- Rows are buttons (`aria-current` marks the chosen one), not listbox options.
  The app hides the rows of a closed group.
- `AskCard` shows the tick only when the question and detail are measured to
  fit in four lines. Otherwise it shows Open: handle `onOpen` by showing the
  whole request.
- Tests run without layout, so there `AskCard` always shows Open. To test an
  approve path, stub `offsetWidth` and `offsetHeight` as `AskCard.test.tsx` does.
- `GroupCard` and `AskCard` take the width of their parent. On a very wide
  window the app gives them a maximum width.
