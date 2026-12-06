# Bob Cow Battles

A dice battle game by Harrison with eight playable heroes.

[Play Bob Cow Battles](https://johnwilhite.github.io/bob-cow-battles/)

From the project root, run `python3 -m http.server 8000 --directory docs` and
open http://localhost:8000. The game is entirely client-side and has no
external dependencies.

## GitHub Pages

The game’s entry point is `docs/index.html`. In the repository’s
**Settings → Pages**, choose **Deploy from a branch**, select **main** and
**/docs**, then click **Save**.

## How to play

In **1 player**, pick your hero and start the battle to see the CPU shuffle
through the other heroes and reveal its random pick. In **2 players**, choose
two different heroes and pick **Side by side** for a shared monitor or
**Across the table** for a flat tablet. In
tabletop mode, Player 2's side faces the opposite edge. Player 1 starts the
first battle. Rematches keep the same heroes and alternate the starter.

The browser combat rules live in `docs/combat.mjs`. All eight heroes use the
simulator's starting HP and ability values. Humans choose attack and heal targets
when they can select a hero or a pet. The CPU follows the simulator's targeting
and healing rules. Poison and Heal form resolve before a turn's roll, including
turns skipped due to stun. Dual Wielder's dice resolve one at a time.
