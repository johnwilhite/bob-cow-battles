#!/usr/bin/env python3
"""
Dice Battle Balance Simulator
=============================

Monte Carlo balance tool for a turn-based dice fighting game.

Rebalancing is done ENTIRELY by editing the CONFIG and CHARACTERS sections
at the top of this file. You should not need to touch the battle logic to
tweak numbers.

Core dice rules (six-sided die):
    1-5  -> that much damage to the opponent
    6    -> heal 3 (cannot exceed max HP)

Each character overrides these base rules with special abilities.

Run:
    python3 sims/dice_battle_sim.py

Output:
    A timestamped report is written to sims/results/, e.g.
    sims/results/results_2026-07-07_20-15-43.txt

------------------------------------------------------------------------
Rule interpretations locked in for this build (all configurable below):
  * Player 1 goes first. To keep matchup win-rates FAIR (going first is a
    real advantage), each pair is simulated with the two characters taking
    turns being Player 1 -> see ALTERNATE_FIRST_PLAYER.
  * Dual Wielder: two dice, each resolves independently. 6,6 -> heal 6.
    4,6 -> 4 dmg AND heal 3 in the same turn.
  * Poison ticks at the START of the poisoned player's turn and is NOT
    reduced by blocking (or, by default, by Shapeshifter defense form).
  * A fighter at 0 HP or below loses immediately. If start-of-turn poison
    is lethal, the turn ends before Heal form can restore HP.
  * A stunned player still takes poison ticks and, if alive, gets Shapeshifter
    heal-form regen on the skipped turn; only the ROLL/action is skipped.
  * Shapeshifter holds one form at a time; a new form replaces the old.
    Rolling a 5 while already in Attack form simply refreshes it. The +2
    attack bonus applies to attack rolls made WHILE in Attack form; by
    default it does not apply to the 5 that first shifts you INTO it
    (ATTACK_FORM_BONUS_ON_TRIGGER_ROLL).
  * Beast Trainer heals whichever pool (hero/pet) gains the most, but the
    hero always takes priority when it is in the danger zone. Heals can also
    revive a downed pet (BEAST_CAN_REVIVE_PET); BEAST_PET_VALUE_WEIGHT tunes
    how eagerly it does so.
  * Priest deals damage on a 6 in addition to healing (Priest "six_damage";
    set to 0 to restore the old heal-only 6).
  * 1-on-1, so the only targeting decision the AI makes is hero-vs-pet
    against the Beast Trainer.
------------------------------------------------------------------------
"""

import random
from datetime import datetime
from pathlib import Path
from statistics import pstdev


########################################################################
# BALANCE CONFIGURATION  --  edit these to rebalance the roster
########################################################################

CONFIG = {
    # ---- simulation size ----
    "simulations_per_matchup": 2000,   # battles run per character pairing
    "max_turns_per_game": 300,         # safety cap; on hit, higher HP% wins
    "include_mirror_matches": False,   # also run A vs A?

    # ---- fairness ----
    # Split each matchup's sims so each character is "Player 1" (goes first)
    # half the time. This removes first-move advantage from the win rates.
    # Set False to force the first-listed character to always go first.
    "alternate_first_player": True,

    # ---- AI heuristics (only matter vs Beast Trainer) ----
    # Rough expected damage per turn used to estimate how long a fight will
    # last, which drives the "is it worth killing the pet?" decision.
    "ai_expected_damage_per_turn": 2.5,
    # If the Beast Trainer hero is at/below this HP it always heals the hero.
    "beast_hero_danger_hp": 6,

    # ---- rule interpretation switches ----
    "poison_bypasses_all_mitigation": True,     # poison ignores block AND defense form
    "attack_form_bonus_on_trigger_roll": False, # +2 NOT applied to the 5 that shifts you in

    # ---- Beast Trainer pet options ----
    "beast_can_revive_pet": True,   # heals may bring a downed pet (0 HP) back into the fight
    "beast_pet_value_weight": 1.5,  # >1 makes the trainer fight harder to save/revive the pet

    # ---- balance-report thresholds (win rate) ----
    "overpowered_at": 0.57,
    "underpowered_at": 0.43,
    "target_win_rate": 0.50,
}

# Base die rules shared by everyone unless overridden by the character.
DIE_SIDES = 6
BASE_HEAL_ON_SIX = 3


# Every character is one entry here. 95% of rebalancing = changing a number
# in this dictionary. "class" ties the entry to its behavior class below.
CHARACTERS = {
    "Big Axe": {
        "class": "BigAxe",
        "hp": 43,
        "bonus_damage": 2,          # added to every attack roll (1-5)
    },
    "Beast Trainer": {
        "class": "BeastTrainer",
        "hp": 40,
        "pet_hp": 16,
        "pet_damage": 3,            # added to attacks while the pet is alive
    },
    "Shieldbearer": {
        "class": "Shieldbearer",
        "hp": 41,
        "block": 2,                 # incoming attack damage reduced by this
    },
    "Dual Wielder": {
        "class": "DualWielder",
        "hp": 32,                   # rolls two dice, both take effect
    },
    "Alchemist": {
        "class": "Alchemist",
        "hp": 40,
        "potion_heal": 5,           # heal added to a 5 roll
        "poison_damage": 2,         # poison damage per tick, added by a 4 roll
        "poison_turns": 4,          # ticks per poison application (stacks)
    },
    "Big Hammer": {
        "class": "BigHammer",
        "hp": 54,
        "stun_turns": 2,            # a 5 roll stuns the enemy this many turns
    },
    "Shapeshifter": {
        "class": "Shapeshifter",
        "hp": 39,
        "attack_bonus": 2,          # +dmg on attack rolls while in Attack form
        "defense_reduction": 1,     # -dmg taken while in Defense form
        "heal_form_regen": 3,       # heal each turn while in Heal form
        "six_heal": 5,              # heal from a 6 roll (also shifts to Heal)
    },
    "Priest": {
        "class": "Priest",
        "hp": 32,
        "five_heal": 5,             # heal added to a 5 roll (also deals 5 dmg)
        "six_heal": 10,             # heal from a 6 roll
        "six_damage": 6,            # damage ALSO dealt on a 6 roll (set 0 to disable)
    },
}


########################################################################
# BATTLE ENGINE  --  you should rarely need to edit below this line
########################################################################

def roll_die():
    return random.randint(1, DIE_SIDES)


class PoisonStack:
    """A single stack of poison applied to a victim, credited to its source."""
    __slots__ = ("turns_left", "dmg", "source")

    def __init__(self, turns_left, dmg, source):
        self.turns_left = turns_left
        self.dmg = dmg
        self.source = source


class Character:
    """Base class. Handles HP, mitigation, healing, status, and per-game stats."""

    def __init__(self, name, cfg):
        self.name = name
        self.cfg = cfg
        self.max_hp = cfg["hp"]
        self.hp = cfg["hp"]
        self.stunned = 0
        self.poison = []          # list[PoisonStack] currently on THIS character
        self.reset_game_stats()

    # -- per-game statistics bucket --
    def reset_game_stats(self):
        self.g = {
            "damage_dealt": 0,
            "healing": 0,
            "poison_damage": 0,     # poison damage THIS char inflicted on others
            "potion_heals": 0,      # Alchemist self-heals from 5 rolls
            "stuns": 0,             # Big Hammer stuns landed
            "own_turns": 0,         # turns this char actually took a turn on
            # Beast Trainer:
            "pet_damage": 0,        # bonus damage the pet contributed
            "pet_healing": 0,       # healing directed at the pet
            # Shapeshifter form time (turns started in each form):
            "form_turns": {"normal": 0, "attack": 0, "defense": 0, "heal": 0},
        }

    def is_alive(self):
        return self.hp > 0

    def damage_reduction(self):
        """Flat reduction applied to incoming ATTACK damage (not poison)."""
        return 0

    def take_damage(self, amount, is_poison=False):
        """Apply damage, honoring mitigation. Returns damage actually dealt."""
        if not is_poison or not CONFIG["poison_bypasses_all_mitigation"]:
            if not is_poison:
                amount = max(0, amount - self.damage_reduction())
            else:
                # poison still bypasses block; only relevant if the flag is off
                amount = max(0, amount)
        self.hp -= amount
        return amount

    def heal(self, amount):
        """Heal without exceeding max HP. Returns HP actually restored."""
        before = self.hp
        self.hp = min(self.max_hp, self.hp + amount)
        return self.hp - before

    def apply_poison(self, victim, source):
        victim.poison.append(
            PoisonStack(self.cfg["poison_turns"], self.cfg["poison_damage"], source)
        )

    # Overridden by every subclass.
    def act(self, opponent):
        raise NotImplementedError


# ---------------------------------------------------------------------
# Damage routing helper (handles Beast Trainer hero-vs-pet targeting)
# ---------------------------------------------------------------------

def apply_attack(attacker, defender, raw_damage):
    """Route an attack's raw damage to the correct target and credit stats."""
    if isinstance(defender, BeastTrainer) and defender.pet_alive:
        target = _beast_target_choice(defender, raw_damage)
        if target == "pet":
            dealt = defender.damage_pet(raw_damage)
        else:
            dealt = defender.take_damage(raw_damage)
    else:
        dealt = defender.take_damage(raw_damage)
    attacker.g["damage_dealt"] += dealt
    return dealt


def _beast_target_choice(beast, dmg):
    """Attacker AI: decide whether to hit the Beast Trainer hero or its pet."""
    if not beast.pet_alive:
        return "hero"
    if dmg >= beast.hp:                 # can finish the hero this turn
        return "hero"
    if dmg >= beast.pet_hp:             # can finish the pet this turn
        return "pet"
    # Is the pet worth killing? Compare its expected remaining contribution
    # against how much HP it would cost to remove it now.
    est_turns = max(1, round(beast.hp / CONFIG["ai_expected_damage_per_turn"]))
    expected_pet_dmg = beast.cfg["pet_damage"] * est_turns
    if expected_pet_dmg > beast.pet_hp:
        return "pet"
    return "hero"


########################################################################
# CHARACTER BEHAVIORS
########################################################################

class BigAxe(Character):
    def act(self, opponent):
        die = roll_die()
        if die == DIE_SIDES:
            self.g["healing"] += self.heal(BASE_HEAL_ON_SIX)
        else:
            apply_attack(self, opponent, die + self.cfg["bonus_damage"])


class Shieldbearer(Character):
    def damage_reduction(self):
        return self.cfg["block"]

    def act(self, opponent):
        die = roll_die()
        if die == DIE_SIDES:
            self.g["healing"] += self.heal(BASE_HEAL_ON_SIX)
        else:
            apply_attack(self, opponent, die)


class DualWielder(Character):
    def act(self, opponent):
        for _ in range(2):
            die = roll_die()
            if die == DIE_SIDES:
                self.g["healing"] += self.heal(BASE_HEAL_ON_SIX)
            else:
                apply_attack(self, opponent, die)
            if not opponent.is_alive():
                break  # second die is moot once the opponent is down


class Alchemist(Character):
    def act(self, opponent):
        die = roll_die()
        if die == 5:
            apply_attack(self, opponent, 5)
            healed = self.heal(self.cfg["potion_heal"])
            self.g["healing"] += healed
            self.g["potion_heals"] += healed
        elif die == 4:
            apply_attack(self, opponent, 4)
            if opponent.is_alive():
                self.apply_poison(opponent, self)
        elif die == DIE_SIDES:
            self.g["healing"] += self.heal(BASE_HEAL_ON_SIX)
        else:
            apply_attack(self, opponent, die)


class BigHammer(Character):
    def act(self, opponent):
        die = roll_die()
        if die == 5:
            apply_attack(self, opponent, 5)
            if opponent.is_alive():
                opponent.stunned += self.cfg["stun_turns"]
                self.g["stuns"] += 1
        elif die == DIE_SIDES:
            self.g["healing"] += self.heal(BASE_HEAL_ON_SIX)
        else:
            apply_attack(self, opponent, die)


class Priest(Character):
    def act(self, opponent):
        die = roll_die()
        if die == 5:
            apply_attack(self, opponent, 5)
            self.g["healing"] += self.heal(self.cfg["five_heal"])
        elif die == DIE_SIDES:
            if self.cfg.get("six_damage", 0) > 0:
                apply_attack(self, opponent, self.cfg["six_damage"])
            self.g["healing"] += self.heal(self.cfg["six_heal"])
        else:
            apply_attack(self, opponent, die)


class Shapeshifter(Character):
    def __init__(self, name, cfg):
        super().__init__(name, cfg)
        self.form = "normal"   # normal | attack | defense | heal

    def damage_reduction(self):
        if self.form == "defense":
            return self.cfg["defense_reduction"]
        return 0

    def _attack_bonus_now(self):
        # Bonus is based on the form BEFORE any shift this roll triggers.
        return self.cfg["attack_bonus"] if self.form == "attack" else 0

    def act(self, opponent):
        die = roll_die()
        if die == DIE_SIDES:
            self.g["healing"] += self.heal(self.cfg["six_heal"])
            self.form = "heal"
        elif die == 5:
            bonus = self._attack_bonus_now()
            if self.form == "attack" or CONFIG["attack_form_bonus_on_trigger_roll"]:
                bonus = self.cfg["attack_bonus"]
            apply_attack(self, opponent, 5 + bonus)
            self.form = "attack"
        elif die == 1:
            apply_attack(self, opponent, 1 + self._attack_bonus_now())
            self.form = "defense"
        else:  # 2, 3, 4
            apply_attack(self, opponent, die + self._attack_bonus_now())


class BeastTrainer(Character):
    def __init__(self, name, cfg):
        super().__init__(name, cfg)
        self.pet_max = cfg["pet_hp"]
        self.pet_hp = cfg["pet_hp"]
        self.pet_alive = True

    def damage_pet(self, amount):
        before = self.pet_hp
        self.pet_hp = max(0, self.pet_hp - amount)
        if self.pet_hp == 0:
            self.pet_alive = False
        return before - self.pet_hp

    def act(self, opponent):
        die = roll_die()
        if die == DIE_SIDES:
            self._smart_heal(BASE_HEAL_ON_SIX)
        else:
            bonus = self.cfg["pet_damage"] if self.pet_alive else 0
            dealt = apply_attack(self, opponent, die + bonus)
            if self.pet_alive:
                # Credit the pet with its share of what actually landed.
                self.g["pet_damage"] += min(self.cfg["pet_damage"], dealt)

    def _smart_heal(self, amount):
        # Hero survival trumps everything.
        if self.hp <= CONFIG["beast_hero_danger_hp"]:
            self.g["healing"] += self.heal(amount)
            return
        hero_gain = min(amount, self.max_hp - self.hp)
        # A downed pet (0 HP) can be healed back into the fight if allowed.
        can_touch_pet = self.pet_alive or CONFIG["beast_can_revive_pet"]
        pet_missing = self.pet_max - self.pet_hp
        pet_gain = min(amount, pet_missing) if can_touch_pet else 0
        # Weight lets the trainer value the pet above its raw HP (it also
        # carries the +damage bonus). >1 => more eager to save/revive it.
        if can_touch_pet and pet_gain * CONFIG["beast_pet_value_weight"] > hero_gain:
            restored = min(amount, pet_missing)
            self.pet_hp += restored
            if self.pet_hp > 0:
                self.pet_alive = True   # revived / kept in the fight
            self.g["pet_healing"] += restored
            self.g["healing"] += restored
        else:
            self.g["healing"] += self.heal(amount)


CLASS_REGISTRY = {
    "BigAxe": BigAxe,
    "BeastTrainer": BeastTrainer,
    "Shieldbearer": Shieldbearer,
    "DualWielder": DualWielder,
    "Alchemist": Alchemist,
    "BigHammer": BigHammer,
    "Shapeshifter": Shapeshifter,
    "Priest": Priest,
}


def make_character(name):
    cfg = CHARACTERS[name]
    return CLASS_REGISTRY[cfg["class"]](name, cfg)


########################################################################
# TURN + GAME LOOP
########################################################################

def start_of_turn(char):
    """Poison ticks and Shapeshifter heal-form regen, before the roll."""
    if char.poison:
        for stack in char.poison:
            char.hp -= stack.dmg
            stack.source.g["poison_damage"] += stack.dmg
            stack.turns_left -= 1
            if not char.is_alive():
                return
        char.poison = [s for s in char.poison if s.turns_left > 0]

    if isinstance(char, Shapeshifter) and char.form == "heal":
        char.g["healing"] += char.heal(char.cfg["heal_form_regen"])


def play_turn(attacker, defender):
    start_of_turn(attacker)
    if not attacker.is_alive():
        return  # died to its own poison before acting

    if isinstance(attacker, Shapeshifter):
        attacker.g["form_turns"][attacker.form] += 1

    if attacker.stunned > 0:
        attacker.stunned -= 1
        return  # turn skipped (start-of-turn effects already applied)

    attacker.g["own_turns"] += 1
    attacker.act(defender)


def play_game(name_a, name_b, a_first=True):
    """Play one game. Returns (winner_name_or_None, turns, char_a, char_b)."""
    a = make_character(name_a)
    b = make_character(name_b)
    order = [a, b] if a_first else [b, a]

    turns = 0
    winner = None
    idx = 0
    cap = CONFIG["max_turns_per_game"]

    while turns < cap:
        attacker = order[idx % 2]
        defender = order[(idx + 1) % 2]
        play_turn(attacker, defender)
        turns += 1

        if not attacker.is_alive():          # attacker died to poison at start
            winner = defender
            break
        if not defender.is_alive():           # attacker's action landed the kill
            winner = attacker
            break
        idx += 1

    if winner is None:
        # Turn cap reached: decide by remaining HP fraction; equal -> draw.
        frac_a = a.hp / a.max_hp
        frac_b = b.hp / b.max_hp
        if frac_a > frac_b:
            winner = a
        elif frac_b > frac_a:
            winner = b
        # else: draw (winner stays None)

    return (winner.name if winner else None), turns, a, b


########################################################################
# STATISTICS AGGREGATION
########################################################################

def new_aggregate():
    return {
        "games": 0, "wins": 0, "losses": 0, "draws": 0,
        "sum_turns": 0,
        "sum_final_hp": 0.0,      # final HP as fraction of max, across all games
        "sum_damage": 0, "sum_healing": 0,
        "sum_poison": 0, "sum_potion": 0, "sum_stuns": 0,
        "pet_survived": 0, "sum_pet_damage": 0, "sum_pet_healing": 0,
        "form_turns": {"normal": 0, "attack": 0, "defense": 0, "heal": 0},
        "sum_form_total": 0,
    }


def fold_game(agg, char, won, drew):
    agg["games"] += 1
    if drew:
        agg["draws"] += 1
    elif won:
        agg["wins"] += 1
    else:
        agg["losses"] += 1

    agg["sum_final_hp"] += max(0, char.hp) / char.max_hp
    agg["sum_damage"] += char.g["damage_dealt"]
    agg["sum_healing"] += char.g["healing"]
    agg["sum_poison"] += char.g["poison_damage"]
    agg["sum_potion"] += char.g["potion_heals"]
    agg["sum_stuns"] += char.g["stuns"]

    if isinstance(char, BeastTrainer):
        if char.pet_alive:
            agg["pet_survived"] += 1
        agg["sum_pet_damage"] += char.g["pet_damage"]
        agg["sum_pet_healing"] += char.g["pet_healing"]

    if isinstance(char, Shapeshifter):
        for form, n in char.g["form_turns"].items():
            agg["form_turns"][form] += n
            agg["sum_form_total"] += n


def run_all_matchups():
    names = list(CHARACTERS)
    aggregates = {n: new_aggregate() for n in names}
    head_to_head = {}   # (a, b) -> {"a_wins", "b_wins", "draws", "sum_turns", "n"}
    total_turns = 0

    sims = CONFIG["simulations_per_matchup"]
    mirror = CONFIG["include_mirror_matches"]
    alternate = CONFIG["alternate_first_player"]

    for i, a in enumerate(names):
        for j, b in enumerate(names):
            if j < i:
                continue
            if i == j and not mirror:
                continue

            record = {"a_wins": 0, "b_wins": 0, "draws": 0, "sum_turns": 0, "n": 0}

            for s in range(sims):
                # Alternate who is Player 1 (goes first) to null out the
                # first-move advantage in the recorded win rates.
                a_first = True if not alternate else (s % 2 == 0)
                winner, turns, ca, cb = play_game(a, b, a_first=a_first)

                drew = winner is None
                a_won = winner == a
                b_won = winner == b

                fold_game(aggregates[a], ca, a_won, drew)
                if i != j:
                    fold_game(aggregates[b], cb, b_won, drew)

                if drew:
                    record["draws"] += 1
                elif a_won:
                    record["a_wins"] += 1
                else:
                    record["b_wins"] += 1
                record["sum_turns"] += turns
                record["n"] += 1
                total_turns += turns

            head_to_head[(a, b)] = record

    return aggregates, head_to_head, total_turns


########################################################################
# REPORT GENERATION
########################################################################

def _bar(name, rate, width=20):
    dots = "." * max(1, width - len(name))
    return f"{name} {dots} {rate * 100:5.1f}%"


def win_rate(agg):
    decisive = agg["wins"] + agg["losses"]
    return agg["wins"] / decisive if decisive else 0.0


def build_report(aggregates, head_to_head, total_turns):
    names = list(CHARACTERS)
    sims = CONFIG["simulations_per_matchup"]
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    rates = {n: win_rate(aggregates[n]) for n in names}
    ranked = sorted(names, key=lambda n: rates[n], reverse=True)

    total_games = sum(a["games"] for a in aggregates.values()) // 1  # per-char games
    matchup_games = sum(r["n"] for r in head_to_head.values())
    avg_game_turns = total_turns / matchup_games if matchup_games else 0

    L = []
    add = L.append

    add("=" * 60)
    add("Dice Battle Balance Report")
    add(now)
    add(f"{sims} simulations per matchup"
        + ("  (first player alternated for fairness)"
           if CONFIG["alternate_first_player"] else "  (first-listed always goes first)"))
    add(f"{matchup_games} total battles across {len(head_to_head)} matchups")
    add(f"Average game length: {avg_game_turns:.1f} turns")
    add("=" * 60)
    add("")

    # ---- overall win rates ----
    add("OVERALL WIN RATES")
    add("-" * 60)
    for n in ranked:
        add(_bar(n, rates[n]))
    add("")

    # ---- per-character detail ----
    add("CHARACTER DETAIL")
    add("-" * 60)
    for n in ranked:
        a = aggregates[n]
        games = a["games"]
        add(n)
        add(f"    Win rate ........... {rates[n] * 100:5.1f}%"
            f"   ({a['wins']}W / {a['losses']}L / {a['draws']}D)")
        add(f"    Avg final HP ....... {a['sum_final_hp'] / games * 100:5.1f}% of max")
        add(f"    Avg damage dealt ... {a['sum_damage'] / games:6.1f}")
        add(f"    Avg healing done ... {a['sum_healing'] / games:6.1f}")

        cls = CHARACTERS[n]["class"]
        if cls == "Alchemist":
            add(f"    Avg poison damage .. {a['sum_poison'] / games:6.1f}")
            add(f"    Avg potion heals ... {a['sum_potion'] / games:6.1f}")
        elif cls == "BigHammer":
            add(f"    Avg stuns landed ... {a['sum_stuns'] / games:6.1f}")
            add(f"    (turns denied) ..... {a['sum_stuns'] / games:6.1f}")
        elif cls == "BeastTrainer":
            add(f"    Pet survival ....... {a['pet_survived'] / games * 100:5.1f}%")
            add(f"    Avg pet damage ..... {a['sum_pet_damage'] / games:6.1f}")
            add(f"    Avg heals to pet ... {a['sum_pet_healing'] / games:6.1f}")
        elif cls == "Shapeshifter":
            tot = a["sum_form_total"] or 1
            ft = a["form_turns"]
            add(f"    Time in Normal ..... {ft['normal'] / tot * 100:5.1f}%")
            add(f"    Time in Attack ..... {ft['attack'] / tot * 100:5.1f}%")
            add(f"    Time in Defense .... {ft['defense'] / tot * 100:5.1f}%")
            add(f"    Time in Heal ....... {ft['heal'] / tot * 100:5.1f}%")
        add("")

    # ---- head to head ----
    add("HEAD-TO-HEAD")
    add("-" * 60)
    for (a, b), r in head_to_head.items():
        if a == b:
            add(f"{a} (mirror)")
            add(f"    {r['n']} games, avg {r['sum_turns'] / r['n']:.1f} turns")
            add("")
            continue
        avg = r["sum_turns"] / r["n"] if r["n"] else 0
        add(f"{a} vs {b}")
        add(f"    {a} wins: {r['a_wins']}")
        add(f"    {b} wins: {r['b_wins']}")
        if r["draws"]:
            add(f"    draws:    {r['draws']}")
        add(f"    avg length: {avg:.1f} turns")
        add("")

    # ---- power ranking ----
    add("POWER RANKING")
    add("-" * 60)
    for pos, n in enumerate(ranked, 1):
        add(f"{pos}. {n}  ({rates[n] * 100:.1f}%)")
    spread = pstdev(list(rates.values())) if len(rates) > 1 else 0.0
    add("")
    add(f"Std dev of win rates: {spread * 100:.1f}%")
    add("")

    # ---- balance summary + suggestions ----
    add("=" * 60)
    add("BALANCE SUMMARY")
    add("=" * 60)
    over = CONFIG["overpowered_at"]
    under = CONFIG["underpowered_at"]
    for n in ranked:
        wr = rates[n]
        tag = ""
        if wr >= over:
            tag = "   OVERPOWERED"
        elif wr <= under:
            tag = "   UNDERPOWERED"
        add(f"{n:<16} {wr * 100:5.1f}%{tag}")
    add("")
    add("SUGGESTIONS (heuristic only -- nothing is changed automatically)")
    add("-" * 60)
    suggested = False
    target = CONFIG["target_win_rate"]
    for n in ranked:
        wr = rates[n]
        hp = CHARACTERS[n]["hp"]
        if wr >= over:
            suggested = True
            # scale HP nudge by how far above target the character is
            drop = max(2, round(hp * (wr - target)))
            add(f"{n} is overpowered ({wr * 100:.1f}%). Try one of:")
            add(f"    - Reduce HP from {hp} -> {hp - drop}")
            add(f"    - Weaken its strongest roll effect by 1")
            add("")
        elif wr <= under:
            suggested = True
            bump = max(2, round(hp * (target - wr)))
            add(f"{n} is underpowered ({wr * 100:.1f}%). Try one of:")
            add(f"    - Increase HP from {hp} -> {hp + bump}")
            add(f"    - Strengthen its signature roll effect by 1-2")
            add("")
    if not suggested:
        add("Roster looks balanced -- every character is within the")
        add(f"{under * 100:.0f}%-{over * 100:.0f}% window. Nice.")
        add("")

    return "\n".join(L)


########################################################################
# MAIN
########################################################################

def main():
    aggregates, head_to_head, total_turns = run_all_matchups()
    report = build_report(aggregates, head_to_head, total_turns)

    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    results_dir = Path(__file__).resolve().parent / "results"
    results_dir.mkdir(exist_ok=True)
    filename = results_dir / f"results_{stamp}.txt"
    filename.write_text(report, encoding="utf-8")

    print(report)
    print("\n" + "=" * 60)
    print(f"Report written to: {filename}")


if __name__ == "__main__":
    main()