### Added

- **Shared parts for the new look of the web apps** (`desktop/src/components/look/`): avatar, person row, group header, pill and round buttons, search field, ask card, side list, pill tabs and group card, built to the same names and sizes as the native apps, so every web app can be redesigned on one set.
  - Keyboard: every control is reachable and shows a focus ring; pill tabs move with Left, Right, Home and End; Escape empties the search box.
  - Safety: an ask card offers the approve tick only when the whole question fits in four lines, otherwise it offers Open.
  - New theme tokens for the colours of agents, groups and labels (`desktop/src/theme/look-tokens.css`), with light-scheme values.
  - Phone sizes (44 px controls, full-width side list) apply below 768 px.
  - Agents work the parts through the same accessible roles and names; no new API or command.
  - Known limit: no app uses these parts yet, so nothing on screen changes until the redesigns land. No upgrade step.
