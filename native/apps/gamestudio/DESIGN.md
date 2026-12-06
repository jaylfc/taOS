# Game Studio: design notes for the native app

This is the design pass for the first slice of native Game Studio. It records what the screens are for, how they
lay out at each window class, and every state that is drawn. The visual language is the one the other native apps
already use (tokens from `Taos.Style` through `Look`, components from `native/apps/common`); nothing here adds a
second one.

## Intent

1. **Who and what for.** Someone who wants to make a game without writing code, and the hobby developer beside
   them: they describe an idea, start from a template and direct an agent, at a desk, on an ultrawide screen or
   on a phone.
2. **The one thing it must make obvious.** What the game looks like right now and what the agent wants to change.
   The preview and the proposal are the centre of the app, and nothing changes until the person says Accept.
3. **What is not on it.** No engine jargon or node trees on the first screens, no reply the agent did not give, no
   prices, and no room that pretends to work before it does.

## Principles this slice holds to

- **The engine owns the rules.** Every action in the window is an operation of the `taos-game` engine, and the
  same operation is a `taos-game` command. The window follows the project folder, so a change made by an agent or
  from a terminal appears without a reload.
- **Proposals, not surprises.** An agent's change arrives as a card: plain words, before and after pictures (or
  the pictures around a made object), the files that change with counts, and the checks that ran. Accept applies
  it; Reject changes nothing. Both are said back to the agent in the same conversation.
- **Provenance is written by the engine.** Every asset carries where it came from, who made it, its licence and,
  for made assets, the recipe. A file with no record is shown as "No licence stated", never guessed.
- **Honest states.** A room that is not built says so, says what it will do and points at what works today.
  Unknown is shown as unknown. An error names the problem and the way out.
- **Outside tools stay outside.** The game engine and Blender are found on the computer, never installed by the
  app. Without the game engine the preview is a still picture of the level and says so; without Blender the
  asset panel shows a finished "not on this computer" state. The Blender bridge is a separate community program
  under GPL-3.0: it starts only after the person accepts that licence and runs as its own process.

## Window classes

The window decides its layout from its own width, in one place (`Main.qml`).

| Class | Width | Layout |
|---|---|---|
| Phone | under 760 (checked at 390 x 844) | One thing at a time. A bottom tab bar: Projects, Create, Agent, Assets, More. Play, Shape, Team and Publish are reached through More and show a bar that leads back. The agent is a full-screen tab. The asset panel covers the grid instead of sitting beside it. Gutters 16. |
| Desktop | 760 to 2399 (checked at 1920 x 1080) | Three panes: sidebar 232, the room, agent 360. The agent closes to give the room its width, or pops out into its own window. Create and Shape are two-pane inside the room when it is wide enough. The asset panel is an inspector 400 wide beside the grid, which stays. Gutters 32. |
| Ultrawide | 2400 and up (checked at 3840 x 1200) | The same three panes: sidebar 248, the room, agent 420. The room's content stops at a block of 2400 and is centred. Grids add columns (cards stay 280 to 360 wide); running text keeps a measure of 720 or less; nothing stretches. |

Minimum window: 360 x 560. Default: up to 1560 x 960, less on a small screen.

The phone tab bar differs from the room order on purpose: Play is not built in this slice, so it does not get a
tab of its own yet. When Play is built it takes the first tab.

## Rooms and their states

### Home
- **Loaded:** the last opened game as a wide panel (cover, name, template, when opened, the idea, Continue and
  Assets); the other projects as cover cards; the templates as cover cards.
- **Loading:** skeletons in the shape of that panel and those cards.
- **Empty:** "Make your first game", what happens next, one button, and the templates below it.
- **A project that cannot be read:** its card stays in the list with the reason and "Its files are untouched".

### Create
- A sentence or two, a template (eight tiles with their level as the picture), a name suggested from the idea.
- The pane beside the form (under it on a phone) shows the template's level and says the preview starts when the
  game exists.
- Creating opens the game in Shape, starts the preview, and sends the idea to the agent as the first message of
  the game's conversation. Signed out, the note under the button says no agent gets the idea.
- **Error:** the engine's reason, inline above the button.

### Shape
- The preview pane and, beside it, what is in the scene (pieces by kind, level size, view, engine).
- Tools for editing by hand are not in this slice, and the room says so and offers "Ask the agent".
- **No game open:** an empty state with a way to Home.

### The preview pane (shared component)
One stage and one row of status and controls. The pane does not know how the picture is made.

| State | What is drawn |
|---|---|
| Template | The template's level; caption says when the preview starts. |
| Not running | The game's cover, dimmed, with "Start preview". |
| Starting | The cover dimmed, a line saying what is happening, an activity bar. |
| Live | Frames from the game engine; Pause and Stop. |
| Still picture | One picture of the level with the reason it is not moving. |
| Paused | The last frame dimmed with a pause mark; Continue and Stop. |
| Stopped (error) | What went wrong in the engine's own words, and "Try again". |

### Assets
- A grid of tiles (picture or kind glyph, name, licence badge), filters for kind, licence and name.
- A note when assets have no licence stated: fine for your own use, needed before sharing, "Show them".
- "Waiting for you": assets an agent or Blender made, as proposal cards with the pictures around the object.
- The panel beside the grid: one asset (pictures, licence and what it means, where it came from, Open in
  Blender), Import a file (drop or choose, licence, who made it, where it is from), Create with agent (what to
  make, a name, "Ask the agent" or "Make it here", progress, failure, and the Blender bridge with its licence
  step).
- **States:** no game open; no assets yet; nothing matches the filters; Blender not on this computer; Blender
  working; Blender failed; bridge not installed, needs your OK, ready, running.

### Play, Team, Publish
Not built in this slice. Each says so, lists what the room will do, and points at what works today.

### The agent panel (shared component)
- A header with the agent's name, the game's name and the connection state; the conversation; a line that says
  what the agent is doing while it works; the composer (Return sends, Shift+Return starts a new line).
- **States:** not signed in; no game open; opening (skeleton); no agent yet; the conversation could not be
  opened (reason and Try again); ready with nothing said (three requests to start from); the conversation;
  a message that failed to send (reason, Try again, Discard); a proposal waiting, accepted or rejected; a
  reference to a proposal that is not on this computer (a card that says so, never a gap).

## Colour, type, motion

- Tokens only. Colour is neutral; the accent marks the primary action, selection and focus. Semantic colour is
  kept for real state: added and removed counts, a failed check, an error, a licence a person has to act on.
- Pictures of a level are game content, drawn by the engine in its own fixed colours, the same in every theme,
  as a running game would be.
- Type: page title 24, card title 16 semibold, body 13 to 14, secondary text one step dimmer.
- Motion: colour and opacity changes of 120 to 200 ms; the only loops are the activity bar and the dot beside
  the agent's status. Reduced motion removes them.

## Keyboard

Ctrl+1 to Ctrl+7 open the rooms, Ctrl+N goes to Create, Ctrl+Shift+A shows or hides the agent, Ctrl+L puts the
cursor in the agent's composer. Every control takes focus and shows a ring; cards and tiles act on Return.

## Not in this slice

Play, Team and Publish; editing by hand in Shape; co-edit mode for the agent; generated images, sound and music;
asset packs; an embedded running game (the preview shows frames written by the engine, or a still picture).
