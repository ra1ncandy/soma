---
name: soma
description: The local dashboard for the soma agent kernel, a working console in the LilaFold palette.
colors:
  accent: "#e9a6ff"
  accent-ink: "#220a2c"
  accent-bg: "rgba(233, 166, 255, 0.11)"
  wait: "#f0bd6a"
  wait-ink: "#241703"
  wait-bg: "rgba(240, 189, 106, 0.11)"
  wait-seam: "rgba(240, 189, 106, 0.42)"
  ok: "#86d6a0"
  ok-bg: "rgba(134, 214, 160, 0.11)"
  err: "#ff8f9c"
  err-bg: "rgba(255, 143, 156, 0.11)"
  err-seam: "rgba(255, 143, 156, 0.4)"
  ground: "#0c0b10"
  rail: "#14101c"
  panel: "#121017"
  raise: "#1a1721"
  hover: "#221e2b"
  seam: "#262230"
  seam-strong: "#393246"
  text: "#e4dfee"
  strong: "#f8f5fd"
  muted: "#a39cb2"
  code: "#08070b"
  scrim: "rgba(5, 4, 8, 0.74)"
  light-accent: "#7b2ea6"
  light-accent-ink: "#ffffff"
  light-accent-bg: "rgba(123, 46, 166, 0.09)"
  light-wait: "#8a5800"
  light-wait-ink: "#ffffff"
  light-wait-bg: "rgba(202, 138, 4, 0.12)"
  light-wait-seam: "rgba(160, 105, 0, 0.45)"
  light-ok: "#1a7340"
  light-ok-bg: "rgba(26, 115, 64, 0.1)"
  light-err: "#bb2a36"
  light-err-bg: "rgba(187, 42, 54, 0.08)"
  light-err-seam: "rgba(187, 42, 54, 0.4)"
  light-ground: "#f5f2f9"
  light-rail: "#ece6f4"
  light-panel: "#ffffff"
  light-raise: "#f4f1f8"
  light-hover: "#eae4f2"
  light-seam: "#e1dbeb"
  light-seam-strong: "#c7bdd6"
  light-text: "#2b2634"
  light-strong: "#14101b"
  light-muted: "#625a71"
  light-code: "#f1edf6"
  light-scrim: "rgba(24, 16, 36, 0.42)"
typography:
  headline:
    fontFamily: "Funnel Sans, Segoe UI Variable Text, Segoe UI, system-ui, -apple-system, Helvetica Neue, Arial, sans-serif"
    fontSize: "22px"
    fontWeight: 650
    lineHeight: 1.5
    letterSpacing: "-0.015em"
  title:
    fontFamily: "Funnel Sans, Segoe UI Variable Text, Segoe UI, system-ui, -apple-system, Helvetica Neue, Arial, sans-serif"
    fontSize: "15px"
    fontWeight: 650
    lineHeight: 1.5
    letterSpacing: "-0.005em"
  reading:
    fontFamily: "Funnel Sans, Segoe UI Variable Text, Segoe UI, system-ui, -apple-system, Helvetica Neue, Arial, sans-serif"
    fontSize: "14.5px"
    fontWeight: 400
    lineHeight: 1.6
  body:
    fontFamily: "Funnel Sans, Segoe UI Variable Text, Segoe UI, system-ui, -apple-system, Helvetica Neue, Arial, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.5
  control:
    fontFamily: "Funnel Sans, Segoe UI Variable Text, Segoe UI, system-ui, -apple-system, Helvetica Neue, Arial, sans-serif"
    fontSize: "13px"
    fontWeight: 600
    lineHeight: 1.2
  label:
    fontFamily: "Funnel Sans, Segoe UI Variable Text, Segoe UI, system-ui, -apple-system, Helvetica Neue, Arial, sans-serif"
    fontSize: "11.5px"
    fontWeight: 650
    lineHeight: 1.5
    letterSpacing: "0.07em"
  mono:
    fontFamily: "ui-monospace, Cascadia Mono, SF Mono, Menlo, Consolas, monospace"
    fontSize: "12px"
    fontWeight: 400
    lineHeight: 1.55
rounded:
  mark: "2px"
  sm: "4px"
  md: "6px"
spacing:
  control-gap: "6px"
  row-y: "10px"
  pane-x: "16px"
  feed-gap: "16px"
  stage-y: "24px"
  stage-x: "28px"
  bar-h: "48px"
  rail-w: "88px"
  pane-w: "304px"
  insp-w: "360px"
  measure: "800px"
  measure-wide: "1040px"
components:
  button-primary:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.accent-ink}"
    typography: "{typography.control}"
    rounded: "{rounded.md}"
    padding: "0 12px"
    height: "32px"
  button-secondary:
    backgroundColor: "{colors.raise}"
    textColor: "{colors.strong}"
    typography: "{typography.control}"
    rounded: "{rounded.md}"
    padding: "0 12px"
    height: "32px"
  button-secondary-hover:
    backgroundColor: "{colors.hover}"
  button-danger:
    backgroundColor: "transparent"
    textColor: "{colors.err}"
    typography: "{typography.control}"
    rounded: "{rounded.md}"
    padding: "0 12px"
    height: "32px"
  button-danger-hover:
    backgroundColor: "{colors.err-bg}"
  button-small:
    padding: "0 10px"
    height: "28px"
  icon-button:
    backgroundColor: "transparent"
    textColor: "{colors.muted}"
    rounded: "{rounded.md}"
    size: "34px"
  icon-button-hover:
    backgroundColor: "{colors.hover}"
    textColor: "{colors.strong}"
  pill:
    backgroundColor: "{colors.raise}"
    textColor: "{colors.muted}"
    rounded: "{rounded.sm}"
    padding: "0 8px"
    height: "22px"
  pill-running:
    backgroundColor: "{colors.accent-bg}"
    textColor: "{colors.accent}"
  pill-waiting:
    backgroundColor: "{colors.wait-bg}"
    textColor: "{colors.wait}"
  pill-ok:
    backgroundColor: "{colors.ok-bg}"
    textColor: "{colors.ok}"
  pill-err:
    backgroundColor: "{colors.err-bg}"
    textColor: "{colors.err}"
  status-mark:
    backgroundColor: "{colors.seam-strong}"
    rounded: "{rounded.mark}"
    size: "8px"
  input:
    backgroundColor: "{colors.ground}"
    textColor: "{colors.strong}"
    rounded: "{rounded.md}"
    padding: "5px 10px"
    height: "32px"
  nav-item:
    backgroundColor: "transparent"
    textColor: "{colors.muted}"
    rounded: "{rounded.md}"
    padding: "9px 2px 7px"
  nav-item-active:
    backgroundColor: "{colors.accent-bg}"
    textColor: "{colors.strong}"
  task-row:
    backgroundColor: "transparent"
    textColor: "{colors.text}"
    padding: "10px 12px 10px 16px"
  task-row-active:
    backgroundColor: "{colors.accent-bg}"
  inspector-panel-head:
    textColor: "{colors.muted}"
    typography: "{typography.label}"
    padding: "0 16px"
    height: "36px"
  composer:
    backgroundColor: "{colors.ground}"
    textColor: "{colors.strong}"
    rounded: "{rounded.md}"
  dialog:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.text}"
    padding: "0 20px 20px"
    width: "560px"
  toast:
    backgroundColor: "{colors.strong}"
    textColor: "{colors.ground}"
    rounded: "{rounded.md}"
    padding: "9px 8px 9px 14px"
---

# Design System: soma

## Overview

**Creative North Star: "The Graphite Console"**

The dashboard is a working console, not a chat window. The task list, the conversation and the evidence for the open task stay on screen together in fixed panels, and acting on a task changes what a panel shows without ever rearranging the layout. The structure is the Graphite Console the maintainer chose; the skin is the LilaFold identity they asked for: a violet-black ground, lilac-grey one-pixel seams, one lilac accent and Funnel Sans.

The screen is built to sit open for hours beside an editor. Surfaces are flat and close in tone, so the eye rests until something changes state. Colour is reserved for that change: lilac says something is running or selected, amber says a person is needed, green says a check passed, red says something failed or will destroy work. Density is that of a tool: 14px text, 32px controls, 48px bars, panels that touch at a seam.

Both themes ship and the toggle persists per browser. Dark is the default and the reference; light keeps the same seams and roles on a pale violet paper ground with a deep violet accent. The bundle is plain HTML, CSS and one script served under a strict content security policy from the Go binary, so the system has no inline style attributes, no external requests and no remote fonts.

**Key Characteristics:**
- Four persistent columns: navigation rail, task pane, conversation, inspector.
- Panels meet at one-pixel seams. Only things that float above the layout cast a shadow.
- Four state colours with fixed meanings, in both themes.
- One typeface for all text, a platform monospace for identifiers, commands and figures.
- Squared status marks and tight radii (2px, 4px, 6px).
- Motion is confined to panel slides, overlay fades and one looping live mark.
- Plain-language status names, sentence case, no em dashes, drawn icons from the inline sprite.

## Colors

A violet-tinted near-black (or pale violet paper in light) carrying four state colours, each with a tinted fill and, where a boundary is needed, a translucent seam of the same hue. The frontmatter lists the dark theme under bare names and the light theme under `light-` names; in CSS both are the same custom properties (`--accent`, `--seam` and so on), set on `:root` and overridden under `[data-theme="light"]`.

### Primary
- **LilaFold Lilac** (`accent`, with `accent-ink` and `accent-bg`): running state, the selected task and navigation item, the primary action, the armed Send button. Also the system's interactive signature: the wordmark, links in prose, focus rings, the text caret, text selection, progress fill, tool names in the work log and hunk headers in diffs. In light it becomes a deep violet so it holds contrast on paper.

### Secondary
- **Waiting Amber** (`wait`, with `wait-ink`, `wait-bg`, `wait-seam`): a person is needed. Pending approvals, the approvals badge on the rail, the "Needs you" count, a waiting stage, paused and stalled states, the setup callout, composer hints.

### Tertiary
- **Verified Green** (`ok`, with `ok-bg`): a check passed or work finished. Done pills, finished and verified stages, added files and added diff lines.
- **Failure Red** (`err`, with `err-bg`, `err-seam`): failed or destructive. Failed pills and stages, deleted files and removed diff lines, the outlined danger button, dialog errors, the error toast.

### Neutral
- **Ground** (`ground`): the page and the conversation column; also the inside of inputs and the composer, so fields read as wells cut into a panel.
- **Rail** (`rail`): the navigation rail only. It is the most violet neutral and marks the left edge of the product.
- **Panel** (`panel`): task pane, inspector, top bars, composer band, dialogs, popovers, ruled cells.
- **Raise** (`raise`): resting fill for secondary buttons, pills, the active filter and tab, table headers, row hover.
- **Hover** (`hover`): hover fill for anything that sits on Rail, Panel or Raise.
- **Seam** (`seam`) and **Strong Seam** (`seam-strong`): Seam divides panels, rows and cells. Strong Seam outlines controls (buttons, inputs, composer, popovers, dialogs) and draws the stage connector and scrollbar thumb.
- **Text** (`text`), **Strong** (`strong`), **Muted** (`muted`): Text for running prose and labels, Strong for titles, values and anything the reader acts on, Muted for metadata, placeholders and inactive navigation.
- **Code** (`code`): the well behind code blocks, tool output, diffs and the desktop stage. Darker than Ground in dark, slightly tinted in light.
- **Scrim** (`scrim`): behind dialogs and the phone drawer.

### Named Rules
**The Four Meanings Rule.** Lilac means running, selected or the primary action. Amber means waiting on a person. Green means verified or done. Red means failed or destructive. A state colour is never used for decoration, category or emphasis, and no fifth state colour exists.

**The Amber Fill Rule.** Amber fills a surface only where a person is being asked for something: the "Needs you" inspector panel, its notice strip row, and the setup callout. Everywhere else amber is a mark, a number or a line of text.

**The Tint Pair Rule.** A coloured status is always the solid hue on its own 8 to 12 percent tint (`accent` on `accent-bg`, `ok` on `ok-bg`), never the hue on a neutral fill and never white text on a saturated block. The only saturated fills are the primary button, the armed Send button, the approvals badge and the error toast.

## Typography

**Display Font:** Funnel Sans (self-hosted variable font, weights 300 to 800, with Segoe UI Variable Text, Segoe UI, system-ui as fallbacks)
**Body Font:** Funnel Sans (same stack)
**Label/Mono Font:** the platform monospace (ui-monospace, Cascadia Mono, SF Mono, Menlo, Consolas)

**Character:** One humanist sans does all the talking, at tool sizes and with weight rather than size carrying hierarchy. The monospace is not a second voice; it marks text that is literal, such as an identifier, a path, a command or its output.

### Hierarchy
- **Headline** (650, 22px, tracking -0.015em, balanced wrap): the start screen title only. The largest text in the product.
- **Title** (650, 15px, tracking -0.005em): the open task's title and each view title in the top bar; section headings in settings (15px) and dialog headings (16px) sit in the same role.
- **Reading** (400, 14.5px, line-height 1.6, max 72ch): messages, the live stream and the composer input. The only role with a measure, because it is the only one read as prose.
- **Body** (400, 14px, line-height 1.5): the base. Row titles are 13.5px at 600, descriptions and metadata 12.5px to 13px in Muted.
- **Control** (600, 13px): buttons, tabs, filters, pills (12px), field labels (12.5px).
- **Label** (650, 11.5px, tracking 0.07em, uppercase, Muted): the header of an inspector panel and the group label inside a popover. Nothing else is uppercase.
- **Mono** (400 to 500, 11.5px to 12.5px, line-height 1.55): run and step identifiers, model and sandbox status in the footer, file paths, tool names and output, code blocks, diffs, key chips.

The wordmark is the word `soma` in lowercase, Funnel Sans 700 at 17px with -0.02em tracking, in the accent colour. There is no symbol mark.

### Named Rules
**The Literal Text Rule.** Monospace is for text a person could copy into a terminal or match against a log: identifiers, paths, commands, output, hashes. Figures inside sans text (counts, durations, sizes) stay in Funnel Sans with tabular numerals. Labels, titles and prose are never monospace.

**The Panel Header Rule.** Small uppercase text exists only as the header of a real panel or popover group, naming content that sits directly beneath it. It is never placed above a heading as a kicker and never used for emphasis.

**The Weight Ladder Rule.** Hierarchy steps through 400, 500, 600 and 650, with 700 kept for the wordmark and for counts that demand attention. Sizes stay between 11.5px and 15px outside the start screen title.

## Layout

A full-height flex row of persistent columns that never scrolls as a page; each column scrolls on its own.

- **Navigation rail** (88px, Rail fill): wordmark in a 48px cell, six destinations each drawn as a 20px icon over an 11.5px label, then a ruled footer with the task-list toggle, the theme toggle and sign out.
- **Task pane** (304px, Panel fill): a 48px head with the pane title and "New task", a three-way filter (All, Active, Needs you), ruled task rows, and a footer line with the model and sandbox status in monospace.
- **Conversation column** (flexible, Ground fill): a 48px-minimum top bar, an optional notice strip, the timeline centred to an 800px measure with 24px by 28px padding and 16px between entries, and the composer pinned at the bottom in a Panel band. Settings, connectors, approvals and memory use the same column with a 1040px measure.
- **Inspector** (360px, Panel fill): a stack of ruled panels, each a 36px uppercase header over a body padded 16px.
- **Agent desktop split** (46 percent of the workspace, 360px to 760px): opens beside the task. Under 1700px it takes the inspector's place; from 1700px both show.

Every bar that crosses the top of a column is 48px high, so the seams under the rail wordmark, the pane head, the top bar and the desktop head line up as one rule across the screen.

Spacing follows a small set of repeated steps rather than a named scale: 2px between segmented controls, 6px between adjacent buttons, 10px to 12px inside rows, 16px as the inset of side panels, 28px as the inset of the conversation column. Rows and cells are separated by seams, not by gaps.

**Responsive behaviour.**
- **1240px and below:** the inspector leaves the row and becomes a panel laid over the right edge of the conversation (up to 360px wide, with the floating shadow), opened from the top bar. While it is closed, anything waiting on a person appears as a strip above the conversation. The desktop split stacks under the conversation at 46 percent of the viewport height.
- **860px and below:** the rail and task pane become a drawer (up to 380px or 92 percent of the width) over a scrim, opened from a 52px mobile header. Two-column grids collapse to one. Controls grow to 40px (icon buttons 44px), inputs and the composer use 16px text, the toast moves to the top, the composer respects the bottom safe area, and row actions are always visible because there is no hover.

### Named Rules
**The Persistent Panels Rule.** Selecting a task or acting on one changes panel contents in place. Columns keep their widths; a panel that hides slides out under its neighbour without reflowing its own contents.

**The Needs You Stays Visible Rule.** Whatever is waiting on a person is on screen without a click at every width: in the inspector when it is open, in the notice strip when it is folded, and as a count on the rail and the filter.

## Elevation & Depth

Flat. Depth in the layout is tonal and ruled: Rail, Panel and Ground differ by a few points of lightness and meet at a one-pixel seam. Nothing that belongs to the layout casts a shadow, and no surface uses a gradient, blur or glow.

### Shadow Vocabulary
- **Floating layer** (`box-shadow: 0 12px 32px rgba(0, 0, 0, 0.55)` in dark, `0 12px 32px rgba(40, 20, 60, 0.16)` in light; `--pop-shadow`): the single shadow in the system. Used by composer popovers, dialogs, the toast, the inspector when it overlays the conversation at 1240px and below, and the phone drawer.

### Named Rules
**The Seams Not Shadows Rule.** Panels, rows and cells are separated by a one-pixel seam. A shadow means exactly one thing: this layer is floating above the layout and will go away. If an element stays put, it has a seam and no shadow.

## Shapes

Squared with softened corners. Controls, containers, inputs and code wells take a 6px radius; small inset items (pills, tabs, filters, popover items, row buttons, chips) take 4px; status and stage marks take 2px so they read as console marks, not notification dots. Nothing is fully round: no pill-shaped buttons, no circular avatars, no round badges.

Borders are always one pixel. Selection is drawn as an inset one-pixel line (accent for the selected task, Strong Seam for the active tab and filter) so that selecting never shifts layout. Icons are drawn strokes at 1.6px with round caps and joins on a 24px grid, sized 18px by default.

## Components

### Buttons
Quiet, rectangular and sized for a pointer in a dense tool.
- **Shape:** 6px radius, 32px minimum height, 12px horizontal padding, 13px at weight 600. Small variant 28px high with 12.5px text.
- **Primary:** accent fill with accent-ink text. One per bar or dialog: Resume, Launch desktop, Add custom server, New skill. Hover mixes the accent 14 percent toward Strong.
- **Secondary:** Raise fill, Strong text, Strong Seam outline; hover moves to the Hover fill.
- **Danger:** transparent with red text and a translucent red outline; hover and keyboard focus fill it with the red tint and solidify the outline. It sits 14px apart from its neighbours and is always last, so a destructive action cannot be hit by a slip from the action beside it.
- **Icon button:** 34px square (28px small), no fill, Muted icon; hover takes the Hover fill and Strong icon.
- **States:** press moves the button down 1px; disabled is 50 percent opacity; focus is a 2px accent outline offset 2px.

### Pills
Status readouts, not controls.
- **Style:** 22px high, 4px radius, 12px at weight 600. Neutral pills are Muted text on Raise with a Seam outline.
- **State:** a coloured pill is the state hue on its own tint with no outline: running (lilac), waiting (amber), ok (green), err (red).

### Status marks
An 8px square with a 2px radius beside a task title, a navigation item or a footer line. Strong Seam when idle, then lilac, amber, green or red by the Four Meanings Rule. The marks in the task list and the rail do not animate.

### Ruled lists and grids
Collections are ruled, not stacked as cards.
- **Task rows:** full-width rows divided by a seam, with a status mark, a 13.5px title and a 12.5px state line. Hover takes the Raise fill; the selected row takes the accent tint with an inset accent line. Row actions (rename, delete) appear on hover or keyboard focus.
- **Ruled grid:** connectors, bridges and similar sets are a two-column grid of square-cornered cells that share seams; an odd last cell spans both columns. Starter prompts use the same idea inside a single rounded frame.
- **Single containers:** a lone block (the person's message, a step record, a diff file, a code block) may take a one-pixel Seam outline and the 6px radius. It is never repeated as a stack of identical cards with gaps.

### Inputs
- **Style:** Ground fill inside a Panel, Strong Seam outline, 6px radius, 32px minimum height, 13px text, Muted placeholder.
- **Hover / Focus:** hover moves the outline to Muted; focus draws a 2px accent outline flush to the edge and turns the border accent.
- **Disabled:** 55 percent opacity.
- **Selects:** native, with a drawn chevron at the right edge.

### Navigation
- **Rail items:** icon over label, Muted at rest; hover takes the Hover fill and Strong text; the active item takes the accent tint, Strong text and an accent icon. Counts sit at the item's top right: amber and solid for approvals, neutral and outlined for informational counts.
- **Tabs and filters:** text buttons with a 4px radius in a row with 2px gaps. The active one takes the Raise fill and an inset Strong Seam line. The "Needs you" count turns amber and bold when it is above zero.

### Inspector panels
The evidence column. Each panel is a 36px uppercase header (with an optional count or pill at the right) over a 16px-inset body, divided from the next by a seam. In order: the live desktop preview, Needs you, Status, Changes, Details, and the instance panel. Details is a list of label and value rows, label in Muted at the left and value in Strong at weight 600 at the right with tabular numerals, each row ruled above. The Needs you panel is the one panel that fills amber.

### Stage list
The signature component. The run is drawn as an ordered list of real stages (started, working, waiting for approval, verification, finished, changes to apply). Each row is a 10px squared mark, a 13.5px label at weight 600 and a right-aligned note in Muted; a 2px Strong Seam connector joins the marks. Marks are hollow for stages not reached, green when done, amber when waiting, red when failed, outlined lilac for an informational stage, and solid lilac when active. The active mark is the only thing in the product that animates in a loop.

### File list
Changed files in a single outlined frame with ruled rows, set in monospace at 12px: a one-letter status (A in green, M in lilac, D in red), the path truncated from the left so the file name stays visible, then added and removed line counts in green and red.

### Notice strip
When the inspector is folded, each thing waiting on a person becomes one row above the conversation: a status mark, a single line of 13px text at weight 600 and its action. Rows that need a decision take the amber tint. On phones the text wraps to two lines.

### Composer
A Ground well with a Strong Seam outline pinned in a Panel band under the conversation, 800px wide at most. The input grows from one line to 168px. Below it sits one row: a tools button, the model select and depth control as borderless inline controls, a key hint, and Send. Send is a neutral outlined button until there is text, then becomes the accent-filled primary action. While a task runs it becomes Stop, drawn as the outlined danger button. Focus anywhere inside turns the outline accent. Popovers open above it, 280px wide, on the floating shadow.

### Dialogs
A Panel card up to 560px wide (780px for wide forms) on the scrim, with a Strong Seam outline, the floating shadow and a sticky head ruled underneath. Actions are right-aligned at the bottom; errors appear as a red-tinted block inside the card.

### Toast
One line at the bottom centre (top on phones), inverted: Strong fill with Ground text, 6px radius, the floating shadow, and a close button. The error variant fills red.

### Motion
Motion belongs to the components above and follows five rules.
- **One axis for panels.** The task pane and the inspector slide horizontally under their neighbour at fixed width, 300ms in and 200ms out. The phone drawer slides the same way in 220ms.
- **Overlays fade and rise.** Popovers, dialogs and the toast fade in while rising 6px to 10px (dialogs also scale from 0.985); scrims and view changes fade only. Fades take 180ms to 200ms.
- **One curve.** Everything uses `cubic-bezier(0.16, 1, 0.3, 1)`. Hover and focus changes on controls take 150ms to 180ms and animate colour only.
- **One live indicator.** The active stage mark pulses its opacity between 1 and 0.35 every 1.6 seconds. No other element loops.
- **Nothing before first state.** All transitions are disabled until the first state has loaded and the shell is marked ready, so the page never animates into place on load.

Under reduced motion the panel slides are removed, overlays fade without moving, the live mark stops pulsing and buttons do not shift on press.

## Do's and Don'ts

### Do:
- **Do** keep the four columns persistent and change panel contents in place; hide a panel by sliding it under its neighbour at fixed width.
- **Do** separate panels, rows and cells with a one-pixel seam, and keep the 48px bar height so the top rule runs straight across every column.
- **Do** use each state colour only for its meaning: lilac for running, selected or primary; amber for waiting on a person; green for verified or done; red for failed or destructive.
- **Do** pair a status hue with its own tint, and check every new colour use in both themes.
- **Do** set identifiers, paths, commands and output in the monospace stack, and everything else in Funnel Sans.
- **Do** outline destructive actions in red, put them last and keep the 14px gap from their neighbours.
- **Do** draw icons as strokes in the inline sprite and reference them with `<use>`; give icon-only buttons a title and an accessible name.
- **Do** write interface copy in sentence case with plain-language status names: "Needs approval", "Waiting for your reply", "Out of turns", "Done".
- **Do** keep everything self-hosted: fonts, icons and scripts ship in the bundle and the page makes no external request.
- **Do** honour reduced motion and keep a visible 2px accent focus outline on every interactive element.

### Don't:
- **Don't** use em dashes anywhere, in interface copy or in documentation. This is a confirmed brand commitment.
- **Don't** write inline `style` attributes or inline style blocks. The page is served with `style-src 'self'`, so they are blocked; every style lives in the stylesheet.
- **Don't** load fonts, scripts, images or styles from another origin.
- **Don't** put a shadow on anything that is part of the layout. The one shadow is for popovers, dialogs, the toast and panels that overlay the conversation.
- **Don't** stack repeated cards with gaps between them; lists and sets are ruled rows or a ruled grid.
- **Don't** use text glyphs or emoji as icons (check marks, arrows, crosses, sparkles). Draw the icon.
- **Don't** add a second accent, a gradient, a glow or a blur. The previous gradient sparkle mark is retired; the wordmark is the word `soma` in lowercase.
- **Don't** animate more than one thing in a loop, and don't animate anything while the first state loads.
- **Don't** make round status dots, pill-shaped buttons or radii above 6px on controls.
- **Don't** use uppercase outside panel and popover-group headers, and don't place a small uppercase line above a heading.
- **Don't** make the surface playful or cute: no mascots, no celebratory copy, no decorative illustration.
