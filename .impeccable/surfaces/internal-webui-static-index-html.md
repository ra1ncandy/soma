---
version: 1
slug: "internal-webui-static-index-html"
primary_target: "internal/webui/static/index.html"
related_targets: ["internal/webui/static/style.css","internal/webui/static/app.js"]
---

# soma web dashboard

Scope: the whole `soma web` bundle (`internal/webui/static/index.html`, `style.css`, `app.js`). Mode: Operate.

Audience and job: developers, small technical teams and non-technical delegators, all three; they chat in short turns, supervise long runs, and review and apply changes. Constraints: every existing feature keeps working; the bundle stays self-contained (no external requests); light and dark both ship; no em dashes in copy; must not feel playful.

Chosen direction: Graphite Console, picked by the maintainer on the decision page (2026-12-03) over the assigned Consignment direction, the Line Diagram pick and the category standard.

Memorable moment: opening a task and seeing, without a click, what it is waiting on, what changed and whether it was verified, in a fixed inspector beside the conversation.

Unresolved: none.

## Direction contract

THESIS: The dashboard is a working console where the conversation, the task list and the evidence stay on screen together. It refuses the centred chat column with a hidden sidebar that this category ships.

OWN-WORLD: The console structure of Graphite Console, in the LilaFold palette at the maintainer's request (2026-12-03, "make it fit the lilafold theme"): violet-black ground (#0c0b10), a violet-tinted navigation rail, panels separated by one-pixel lilac-grey seams, never by shadow or card stacks. Funnel Sans (self-hosted, the LilaFold typeface) for all text; a monospace only for identifiers, commands and figures. Small uppercase panel headers. Colour appears for state only: lilac (#e9a6ff) for running, selection and the primary action, amber for anything waiting on a person, green for verified or done, red for failed or destructive. Squared status marks, 6px radii, destructive actions outlined and set apart. The light theme keeps the seams on a pale violet paper ground with a deep violet accent.

STORY: The visitor sees which tasks need them, opens one, reads what the agent did and said, sees the approval, the verification and the changed files in the inspector, acts, and replies.

FIRST VIEWPORT: Four columns at 1440 wide. A 76px navigation rail with the wordmark, six labelled destinations and theme control. A 304px task pane with a filter (All, Active, Needs you) and rows of status mark, title and state. The task column with a header (title, state, branch, Stop or Resume, Branch, Verify replay), the timeline, and the reply box pinned at the bottom with Send as the primary action. A 360px inspector with Needs you, Status, Changes and Details panels. Below 1240px the inspector folds into a panel opened from the header, and anything waiting on a person shows as a strip above the conversation.

SIGNATURE: Persistent panels. Selecting a task or acting on it changes panel contents in place; the layout never rearranges. The inspector Status panel draws the run as an ordered list of real stages (started, working, waiting for approval, verified, finished, changes to apply).

MOTION: 150ms state transitions only; one live indicator on a running task; nothing on page load. Reduced motion removes the indicator animation.

FORM: Graphite Console, the dealt challenger chosen by the user (catalog `digital-design-canon-dark-first-developer-console`); seed:d12fc9c651d065fb.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
