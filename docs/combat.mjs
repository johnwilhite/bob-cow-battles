export const heroes = {
  axe: {
    name: "Big Axe", hp: 43, bonus: 2, art: "axe",
    ability: "Heavy swing", description: "Add 2 damage on every attack."
  },
  trainer: {
    name: "Beast Trainer", hp: 40, bonus: 3, petHp: 16, art: "trainer",
    ability: "Best friends", description: "Your pet adds 3 attack damage while alive. A 6 can heal or revive it."
  },
  shieldbearer: {
    name: "Shieldbearer", hp: 41, block: 2, art: "shieldbearer",
    ability: "Shield up", description: "Block up to 2 damage from each attack."
  },
  dualWielder: {
    name: "Dual Wielder", hp: 32, dice: 2, art: "dual-wielder",
    ability: "Double roll", description: "Roll twice each turn. Each die attacks or heals on its own."
  },
  alchemist: {
    name: "Alchemist", hp: 40, potionHeal: 5, poisonDamage: 2, poisonTurns: 4, art: "alchemist",
    ability: "Potions", description: "A 4 also adds poison that deals 2 damage for 4 turns. A 5 also heals 5 HP."
  },
  hammer: {
    name: "Big Hammer", hp: 54, stunTurns: 2, art: "big-hammer",
    ability: "Stunning blow", description: "A 5 also makes your opponent skip rolling on their next 2 turns."
  },
  shapeshifter: {
    name: "Shapeshifter", hp: 39, attackBonus: 2, defenseReduction: 1, healRegen: 3, sixHeal: 5, art: "shapeshifter",
    ability: "Change form", description: "A 1 shifts to Defense (block 1), a 5 to Attack (+2 damage), and a 6 heals 5 HP and shifts to Heal (+3 HP each turn)."
  },
  priest: {
    name: "Priest", hp: 32, fiveHeal: 5, sixHeal: 10, sixDamage: 6, art: "priest",
    ability: "Divine healing", description: "A 5 also heals 5 HP. A 6 deals 6 damage and heals 10 HP."
  }
};

const heal = 3;
const turnCap = 300;
const aiExpectedDamagePerTurn = 2.5;
const beastHeroDangerHp = 6;
const beastPetValueWeight = 1.5;

export function heroMaxHp(id) {
  return heroes[id].hp;
}

export function createMatch(picks, starter) {
  return {
    fighters: picks.map(id => ({
      id, hp: heroMaxHp(id), petHp: heroes[id].petHp ?? 0,
      form: "normal", poison: [], stunned: 0
    })),
    active: starter, turns: 0, rolls: [], pending: null, last: null,
    start: null, skipped: false, winner: null, finished: false
  };
}

function makeAction(actor, rival, die) {
  const hero = heroes[actor.id];
  const action = { die, healing: die === 6, amount: die === 6 ? heal : die };

  switch (actor.id) {
    case "axe":
      if (!action.healing) action.amount += hero.bonus;
      break;
    case "trainer":
      if (!action.healing && actor.petHp > 0) action.amount += hero.bonus;
      break;
    case "alchemist":
      if (die === 4) action.poison = { damage: hero.poisonDamage, turns: hero.poisonTurns };
      if (die === 5) action.selfHeal = hero.potionHeal;
      break;
    case "hammer":
      if (die === 5) action.stun = hero.stunTurns;
      break;
    case "shapeshifter":
      // The form at the time of the roll determines its damage.
      if (!action.healing && actor.form === "attack") action.amount += hero.attackBonus;
      if (die === 1) action.form = "defense";
      if (die === 5) action.form = "attack";
      if (die === 6) {
        action.form = "heal";
        action.amount = hero.sixHeal;
      }
      break;
    case "priest":
      if (die === 5) action.selfHeal = hero.fiveHeal;
      if (die === 6) {
        action.healing = hero.sixDamage === 0;
        action.amount = action.healing ? hero.sixHeal : hero.sixDamage;
        if (!action.healing) action.selfHeal = hero.sixHeal;
      }
      break;
  }

  action.recipient = action.healing ? actor : rival;
  action.choices = ["hero"];
  if (action.healing ? hero.petHp : rival.petHp > 0) action.choices.push("pet");
  return action;
}

export function roll(match, die) {
  if (match.finished || match.skipped || match.pending || !Number.isInteger(die) || die < 1 || die > 6) return;
  const [actor, rival] = currentFighters(match);
  match.rolls.push(die);
  match.pending = makeAction(actor, rival, die);
  if (match.pending.choices.length === 1) resolve(match, "hero");
}

function currentFighters(match) {
  return [match.fighters[match.active], match.fighters[1 - match.active]];
}

function changeHp(fighter, target, amount, healing) {
  const stat = target === "pet" ? "petHp" : "hp";
  const before = fighter[stat];
  if (healing) {
    const max = target === "pet" ? heroes[fighter.id].petHp : heroMaxHp(fighter.id);
    fighter[stat] = Math.min(max, before + amount);
  } else {
    fighter[stat] = Math.max(0, before - amount);
  }
  return Math.abs(fighter[stat] - before);
}

function attackBlock(fighter) {
  const hero = heroes[fighter.id];
  return fighter.form === "defense" ? hero.defenseReduction : hero.block ?? 0;
}

export function resolve(match, target) {
  const action = match.pending;
  if (!action?.choices.includes(target)) return;

  const player = match.active;
  const [actor, rival] = currentFighters(match);
  const { recipient, healing, die } = action;
  const recipientPlayer = healing ? player : 1 - player;
  const petWasDown = target === "pet" && recipient.petHp === 0;
  const blocked = !healing && target === "hero" ? Math.min(action.amount, attackBlock(recipient)) : 0;
  const change = changeHp(recipient, target, action.amount - blocked, healing);
  const name = target === "pet" ? "The pet" : heroes[recipient.id].name;
  const effects = [healing
    ? petWasDown ? `The pet is back with ${change} HP!` : `${name} recovered ${change} HP.`
    : `${name} took ${change} damage.`];
  const impacts = [{ player: recipientPlayer, target, healing, change, blocked }];

  if (blocked) effects.push(`Blocked ${blocked} damage.`);
  if (!healing && target === "pet" && recipient.petHp === 0) effects.push("The pet is down!");
  // Poison and stun affect the opposing hero even when the attack hits the pet.
  if (rival.hp > 0 && action.poison) {
    rival.poison.push(action.poison);
    effects.push(`${heroes[rival.id].name} was poisoned.`);
  }
  if (rival.hp > 0 && action.stun) {
    rival.stunned += action.stun;
    effects.push(`${heroes[rival.id].name} was stunned.`);
  }
  if (action.selfHeal) {
    const restored = changeHp(actor, "hero", action.selfHeal, true);
    impacts.push({ player, target: "hero", healing: true, change: restored });
    effects.push(`${heroes[actor.id].name} recovered ${restored} HP.`);
  }
  if (action.form) {
    actor.form = action.form;
    effects.push(`Shifted to ${action.form} form.`);
  }

  const dice = heroes[actor.id].dice ?? 1;
  const dieLabel = dice > 1 ? ` (die ${match.rolls.length} of ${dice})` : "";
  match.last = { die, player, healing, impacts, message: `rolled ${die}${dieLabel}. ${effects.join(" ")}` };
  match.pending = null;
  if (rival.hp === 0 || match.rolls.length === dice) finishTurn(match);
}

export function skipTurn(match) {
  if (match.skipped && !match.finished) finishTurn(match);
}

export function cpuTarget(match) {
  const { healing, amount, recipient: beast } = match.pending;
  if (healing) {
    if (beast.hp <= beastHeroDangerHp) return "hero";
    const heroGain = Math.min(amount, heroMaxHp(beast.id) - beast.hp);
    const petGain = Math.min(amount, heroes[beast.id].petHp - beast.petHp);
    return petGain * beastPetValueWeight > heroGain ? "pet" : "hero";
  }
  if (amount >= beast.hp) return "hero";
  if (amount >= beast.petHp) return "pet";
  const remainingTurns = Math.max(1, Math.round(beast.hp / aiExpectedDamagePerTurn));
  return heroes[beast.id].bonus * remainingTurns > beast.petHp ? "pet" : "hero";
}

function finishTurn(match) {
  const [, rival] = currentFighters(match);
  match.turns++;
  if (rival.hp === 0) {
    match.finished = true;
    match.winner = match.active;
  } else if (match.turns >= turnCap) {
    const [a, b] = match.fighters.map(fighter => fighter.hp / heroMaxHp(fighter.id));
    match.finished = true;
    match.winner = a === b ? null : a > b ? 0 : 1;
  } else {
    match.active = 1 - match.active;
    match.rolls = [];
    startTurn(match, rival);
  }
}

function startTurn(match, actor) {
  const player = match.active;
  const effects = [];
  const impacts = [];
  let poisonDamage = 0;
  for (const stack of actor.poison) {
    poisonDamage += changeHp(actor, "hero", stack.damage, false);
    stack.turns--;
    if (actor.hp === 0) break;
  }
  actor.poison = actor.poison.filter(stack => stack.turns > 0);
  if (poisonDamage) {
    effects.push(`Poison dealt ${poisonDamage} damage.`);
    impacts.push({ player, target: "hero", healing: false, change: poisonDamage });
  }

  match.skipped = false;
  if (actor.hp === 0) {
    match.turns++;
    match.finished = true;
    match.winner = 1 - player;
  } else {
    if (actor.form === "heal") {
      const change = changeHp(actor, "hero", heroes[actor.id].healRegen, true);
      if (change) {
        effects.push(`Heal form restored ${change} HP.`);
        impacts.push({ player, target: "hero", healing: true, change });
      }
    }
    if (actor.stunned > 0) {
      actor.stunned--;
      match.skipped = true;
      effects.push("Stunned. Roll skipped.");
    }
  }
  match.start = effects.length ? { player, message: effects.join(" "), impacts } : null;
}
