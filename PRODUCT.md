# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Confirmed by the maintainer (2026-12-03): all three audiences use the dashboard, none is secondary.

- A developer running agents on their own laptop or server, at ease with terminals and diffs.
- A few technical people who share one soma instance over the built-in tunnel, each checking on runs. They share a single access token: soma has no separate user accounts, so everyone sees and can act on everything.
- A non-technical person who hands off a task and reads the result, without wanting to see steps, hashes or sandboxes.

## Product Purpose

soma is an open-source agent execution kernel written in Go. It runs an AI agent's work as a durable, replayable record instead of a chat transcript, inside a fail-closed OS sandbox. Where a task has external checks, soma runs them before accepting the result; where it has none, soma says the result is unchecked instead of calling it proven. `soma web` is the local dashboard for it.

The dashboard has three everyday jobs, all confirmed as equally important:

- Chat back and forth in short turns.
- Supervise long runs: start a task, leave it, come back to see what it did, approve risky actions, resume stalled runs.
- Review and apply changes: the diff, the verification result and the audit trail.

## Positioning

Unlike a chat assistant, soma can show its work and prove it: every step is hashed and exactly replayable, risky actions wait for a person, changes land in an isolated branch workspace until applied, and every finished task states whether it was verified, checked, or left unchecked.

## Operating Context

- Served on localhost (`127.0.0.1:7420`) from a single static bundle embedded in the Go binary: plain HTML, CSS and one JavaScript file, no build step, no external network requests.
- Optionally exposed through a Cloudflare tunnel with token sign-in, so it is also opened on phones.
- Often left open for hours beside an editor or terminal while a run proceeds.

## Capabilities and Constraints

- Screens today: Tasks (conversation timeline, branch selector, stop/resume, details, branch, audit replay, changed-files bar with review and apply), Approvals, Virtual Desktop (noVNC, take over), Connectors (installed MCP servers, catalog, channel bridges), Memory & Skills, Settings (models and providers, sandbox and embeddings, remote access, automations).
- Every existing feature must keep working. Navigation, layout, labels and wording may be reorganised freely (confirmed).
- The bundle must stay self-contained: no CDN fonts, scripts or images, because the page is served under a strict local policy and may run offline.
- Light and dark themes both ship; the theme toggle persists per browser.
- Terminology that is product truth: task, branch, step, approval, sandbox, connector, bridge, skill, memory, replay, apply.

## Brand Commitments

- The name is `soma`, lowercase.
- Must not feel playful or cute (confirmed). No other look was pinned.
- soma follows the LilaFold visual identity (confirmed 2026-12-03): violet-black ground, lilac accent `#e9a6ff`, Funnel Sans, as on lilafold.io.
- No em dashes in interface copy or documentation (confirmed 2026-12-03).
- The previous gradient sparkle mark was not declared binding.

## Evidence on Hand

- A running instance in `--mock` mode produces real task timelines, diffs and replay results for screenshots.
- No testimonials, customer names or benchmark claims exist for the dashboard; none may be invented.

## Product Principles

1. Show the work, then prove it: state, evidence and the next action are always visible without digging.
2. One surface for three depths: a delegator reads the outcome, an operator sees what needs them, a developer can reach every hash and diff.
3. Nothing risky happens quietly: approvals, sandbox status and unapplied changes are never hidden behind a menu.
4. Calm under long runs: the screen can sit open for hours without nagging, and makes a change of state obvious when it happens.

## Accessibility & Inclusion

No product-specific standard was set. Working default: WCAG 2.2 AA contrast, full keyboard operation, visible focus, reduced-motion respected.
