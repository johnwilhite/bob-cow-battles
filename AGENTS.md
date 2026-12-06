# AGENTS.md

## What this is

Bob Cow Battles is Harrison's turn-based dice battle game. This project contains
the browser adaptation under `docs/`, a Python Monte Carlo balance simulator
under `sims/`, and Harrison's original board and hero cards under
`source_assets/`.

## Browser game

- Run `python3 -m http.server 8000 --directory docs` from the project root and
  open `http://localhost:8000`. The game uses plain HTML, CSS, and JavaScript
  modules with no external dependencies. The standalone `Bob-Cow-Battles.html`
  export embeds its assets and opens directly in a browser.
- GitHub Pages publishes `docs/` from `main`. Its entry point is `docs/index.html`.
- The browser build has all eight playable heroes. In **1 player**, the CPU gets
  a random hero different from the player's pick. In **2 players**, players
  choose distinct heroes and select **Side by side** or **Across the table**.
  Tabletop rotates Player 2's panel 180 degrees. Player 1 starts the first
  battle. Rematches keep the matchup and alternate the starter.
- `docs/combat.mjs` owns combat rules and stats. `docs/game.mjs` handles UI
  and interaction. `docs/style.css` handles layout and animation. Compare
  combat behavior with `sims/dice_battle_sim.py` when updating hero mechanics.
  Humans choose between hero and pet targets when applicable, including healing
  or reviving a downed pet. The CPU uses the simulator's targeting and healing
  heuristics with the browser match's current HP values.
- The browser uses the same starting and maximum hero HP as the simulator.
  Big Axe starts at 43 HP, Beast Trainer at 40 HP, and the pet at 16 HP.
- Preserve the white ruled-notebook background and hand-drawn Holstein style.
  The shared die rolls between the panels. Keep the slower attack, damage and
  healing animations, the victory celebration, and reduced-motion behavior.

## Approved hero art

All eight portraits are approved. Use the transparent PNGs in
[Bob-Cow-Battles-Hero-Art.zip](https://chatgpt.com/library?file_id=libfile_73f6cfe74a388191a202350fa97ee92a&account_id=personal).
All eight PNGs in `docs/art/` match the approved archive. The standalone
browser export embeds those same portraits.

- The browser uses `docs/art/axe.png` for `big-axe.png` and
  `docs/art/trainer.png` for `beast-trainer.png`. The six other filenames match.
- Keep future art edits localized and preserve Harrison's poses and pencil
  texture. The approved Beast Trainer holds a short sword beside a leaping
  orange tabby. Big Axe and Big Hammer each use a two-handed grip.
  Shapeshifter has a helmet, outward-pointing swords, small hearts near the
  feet, and prominent purple motion streaks. Alchemist has both natural arms
  and a backpack with a mechanical claw arcing down over the test tubes.

## Base rules

Six-sided die, players alternate rolls:
- **1–5** = that much damage to the opponent
- **6** = heal yourself (can't exceed max HP)

Every character overrides these with their own abilities (extra damage, blocking,
poison, stun, pet, form-shifting, etc.).

## How to run the simulator

```
python3 sims/dice_battle_sim.py
```

No dependencies beyond the Python standard library. Output prints to the console
and is also written to a timestamped `.txt` file in `sims/results/`. Source material lives in
`source_assets/`.

## How the simulator is structured

Everything you'd normally tune lives in two blocks at the top of the file:

- **`CONFIG`** — sim count, turn cap, fairness/AI switches, rule-interpretation
  toggles, and the over/under-powered thresholds used by the report.
- **`CHARACTERS`** — one dict entry per character (HP + ability numbers). This is
  where ~95% of rebalancing happens. Changing one number here is the normal way
  to tune a fighter; you should not need to touch the engine.

Below that is the engine, which rarely needs editing:
- One class per character (`BigAxe`, `BeastTrainer`, …), all subclassing
  `Character`. Each class's `act()` method resolves that character's roll.
- A battle/turn loop, status-effect handling (poison, stun, Shapeshifter forms),
  Beast Trainer pet logic, a stats collector, and the report generator.

To **add a character**: add a `CHARACTERS` entry, write a matching class with an
`act()` method, and register it in `CLASS_REGISTRY`.

## Design decisions already locked in

These were deliberate calls (all configurable), worth knowing before changing
behavior:

- **Fair matchups.** Player 1 goes first, and going first is a real edge, so each
  matchup splits its runs evenly with the two characters taking turns being
  Player 1. This cancels first-move advantage out of the win rates.
- **"Smart enough" AI.** The only targeting decision in a 1-on-1 is against the
  Beast Trainer (hit the hero or the pet); the AI finishes off a killable target,
  kills the pet when it's worth it, otherwise hits the hero. Healers heal
  themselves; the Beast Trainer heals whichever of hero/pet gains the most value,
  with hero survival as an override.
- **Rule edge cases** are resolved and commented in the script's docstring:
  poison ticks at start of turn and ignores blocking; a stun only skips the roll
  (poison/heal-form still tick); Shapeshifter holds one form at a time; Dual
  Wielder's two dice resolve independently; etc.
- Balance suggestions in the report are **dumb heuristics** (nudge win rate toward
  50%) — starting points for discussion, never auto-applied.

## How we got here

- Started from a full design spec and a set of rule clarifications (who goes
  first, how poison/stun/forms interact, the healing and targeting AI). The
  original back-and-forth that pinned all this down is worth skimming if a rule's
  intent is ever unclear.
- Built the simulator to that spec, verified it runs and produces a sensible
  report.
- Iterated on balance from the first run (which was wildly lopsided — a +3-on-
  every-hit, 50 HP Big Axe dominating, a 20 HP Priest as a punching bag). Two
  mechanics were added during tuning and are now part of the game:
  - **Priest deals damage on a 6** in addition to healing (`six_damage`; set to 0
    to restore heal-only).
  - **Beast Trainer can heal a downed pet back into the fight**
    (`beast_can_revive_pet`), with `beast_pet_value_weight` controlling how
    eagerly the trainer spends heals to save/revive it.
- Current HP and ability numbers in `CHARACTERS` are the latest hand-tuned pass.
  The roster is close to balanced; the remaining work is fine-tuning the
  stragglers at the top and bottom of the win-rate table.

## Working agreement

- Tuning = edit `CHARACTERS`/`CONFIG`, rerun, read the report. Prefer a number
  change over an engine change.
- When a change alters game *rules* (not just numbers), add a config toggle for it
  rather than hard-coding, and note the interpretation in the docstring — that's
  the pattern the `six_damage` and pet-revive changes followed.
- Keep it dependency-free and runnable with a bare `python3 sims/dice_battle_sim.py`.
