import { cpuTarget, createMatch, heroMaxHp, heroes, resolve, roll, skipTurn } from "./combat.mjs";

const app = document.querySelector("#app");
const picks = [null, null];
const dieFaces = [[4], [0, 8], [0, 4, 8], [0, 2, 6, 8], [0, 2, 4, 6, 8], [0, 2, 3, 5, 6, 8]];
const formIcons = { heal: "❤️", defense: "🛡️", attack: "🗡️" };
const rollDuration = 1250;
const actionPause = 1150;
let solo = false;
let mode = "side";
let match;
let cpuHero;
let starter = 0;
let rolling = false;

function playerName(player) {
  return solo ? player === 0 ? "You" : "CPU" : `Player ${player + 1}`;
}

function art(id) {
  return '<img class="hero-art" draggable="false" alt="" src="./art/' + heroes[id].art + '.png">';
}

function setup() {
  app.innerHTML = `
    <header class="masthead">
      <p class="credit">A game by Harrison</p>
      <h1>Bob Cow Battles</h1>
      <p class="intro">Pick a hero. Roll the dice. Last cow standing wins.</p>
    </header>
    <section class="setup">
      <fieldset class="layout-select">
        <legend>Players</legend>
        ${[["solo", "1 player"], ["local", "2 players"]].map(([value, label]) =>
          `<label><input type="radio" name="players" value="${value}" ${(value === "solo") === solo ? "checked" : ""}><span>${label}</span></label>`
        ).join("")}
      </fieldset>
      ${solo ? "" : `<fieldset class="layout-select">
        <legend>Screen layout</legend>
        ${[["side", "Side by side"], ["table", "Across the table"]].map(([value, label]) =>
          `<label><input type="radio" name="layout" value="${value}" ${mode === value ? "checked" : ""}><span>${label}</span></label>`
        ).join("")}
      </fieldset>`}
      <div class="draft${solo ? " draft-solo" : ""}">
        ${(solo ? picks.slice(0, 1) : picks).map((pick, player) => `
          <fieldset class="player-draft player-${player}">
            <legend>${solo ? "Your hero" : playerName(player)}</legend>
            <div class="cards">${Object.entries(heroes).map(([id, hero]) => `
              <button class="hero-card" data-pick="${id}" data-player="${player}" aria-pressed="${pick === id}" ${!solo && picks[1 - player] === id ? "disabled" : ""}>
                ${art(id)}
                <span class="card-name">${hero.name}</span>
                <span class="card-hp">${heroMaxHp(id)} HP${hero.petHp ? ` · ${hero.petHp} pet HP` : ""}</span>
                <span class="card-ability"><strong>${hero.ability}</strong> ${hero.description}</span>
              </button>`).join("")}</div>
          </fieldset>`).join("")}
      </div>
      <button class="primary begin" data-action="start" ${canStart() ? "" : "disabled"}>Start battle</button>
    </section>`;
}

function canStart() {
  return Boolean(picks[0] && (solo || picks[1] && picks[0] !== picks[1]));
}

async function revealCpuHero(opponents) {
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  app.innerHTML = `<section class="cpu-draw player-1">
    <h2 tabindex="-1">CPU hero</h2>
    <div class="cpu-preview" aria-hidden="true"></div>
    <p class="cpu-draw-status" role="status">${reducedMotion ? "" : "Shuffling heroes…"}</p>
  </section>`;
  const draw = app.querySelector(".cpu-draw");
  const preview = draw.querySelector(".cpu-preview");
  const status = draw.querySelector(".cpu-draw-status");
  draw.querySelector("h2").focus();

  if (!reducedMotion) {
    const previews = opponents.filter(id => id !== cpuHero);
    for (const [step, id] of previews.entries()) {
      preview.innerHTML = `${art(id)}<span class="card-name">${heroes[id].name}</span>`;
      await new Promise(done => setTimeout(done, 80 + step * 25));
    }
  }

  draw.classList.add("cpu-picked");
  preview.innerHTML = `${art(cpuHero)}<span class="card-name">${heroes[cpuHero].name}</span>`;
  status.textContent = `CPU picked ${heroes[cpuHero].name}!`;
  await new Promise(done => setTimeout(done, reducedMotion ? 550 : 750));
}

async function startBattle(action) {
  if (!canStart()) return;
  if (solo && action === "start") {
    const opponents = Object.keys(heroes).filter(id => id !== picks[0]);
    cpuHero = opponents[Math.floor(Math.random() * opponents.length)];
    await revealCpuHero(opponents);
  }
  starter = action === "start" ? 0 : 1 - starter;
  match = createMatch(solo ? [picks[0], cpuHero] : picks, starter);
  advanceBattle();
}

function health(label, value, max) {
  return `<div class="health-row">
    <span>${label}</span><strong>${value} / ${max} HP</strong>
    <progress aria-label="${label}" max="${max}" value="${value}"></progress>
  </div>`;
}

function canRoll() {
  return match && !match.finished && !match.skipped && !match.pending && !rolling &&
    match.rolls.length === 0 && (!solo || match.active === 0);
}

function turnControls(player) {
  if (match.finished) {
    const result = match.winner === null ? "Draw!" : solo && match.winner === 0 ? "You win!" : `${playerName(match.winner)} wins!`;
    return `<div class="outcome"><strong role="status">${result}</strong>
      <div class="actions"><button class="primary" data-action="rematch">Rematch</button>
      <button data-action="setup">Hero select</button></div></div>`;
  }
  if (match.active !== player) return '<p class="waiting">Waiting for opponent</p>';
  if (match.skipped) return '<p class="waiting">Roll skipped</p>';
  if (solo && player === 1) return `<p class="waiting">${rolling ? "CPU rolling…" : "CPU turn"}</p>`;
  if (match.pending) {
    const { healing, amount, choices } = match.pending;
    const prompt = healing ? `Restore up to ${amount} HP to…` : `Deal ${amount} damage to…`;
    const petLabel = healing && match.pending.recipient.petHp === 0 ? "Revive pet" : "Pet";
    return `<div class="target"><p>${prompt}</p><div class="actions">${choices.map(choice =>
      `<button class="primary" data-target="${choice}">${choice === "hero" ? "Hero" : petLabel}</button>`).join("")}</div></div>`;
  }
  const dual = heroes[match.fighters[player].id].dice === 2;
  if (!canRoll()) {
    return `<button class="primary" disabled>${dual ? `Rolling die ${match.rolls.length + 1} of 2…` : "Rolling…"}</button>`;
  }
  return `<button class="primary" data-action="roll">${dual ? "Roll two dice" : "Roll die"}</button>`;
}

function fighterPanel(fighter, player, animation) {
  const hero = heroes[fighter.id];
  const active = match.active === player && !match.finished;
  const impacts = animation.impacts.filter(impact => impact.player === player && impact.change > 0);
  const shieldBlock = fighter.id === "shieldbearer"
    ? animation.impacts.find(impact => impact.player === player && impact.blocked)?.blocked
    : 0;
  const hit = impacts.some(impact => !impact.healing);
  const healed = impacts.some(impact => impact.healing);
  const reaction = hit ? "hit" : healed ? "healing" : animation.attacker === player ? "striking" : "";
  const victory = match.finished && match.winner === player;
  const defeated = match.finished && match.winner !== null && !victory;
  const poisonStacks = fighter.poison.length;
  const stunned = !match.finished && (fighter.stunned > 0 || (active && match.skipped));
  const formIcon = formIcons[fighter.form];
  const feedback = match.pending
    ? `${playerName(match.active)} rolled ${match.pending.die}.`
    : match.last
      ? `${playerName(match.last.player)} ${match.last.message}`
      : "Roll 1–5 to attack or 6 to heal.";
  const turnMessage = match.start?.player === player ? match.start.message : "";
  return `<section class="fighter player-${player} ${active ? "active" : ""} ${reaction} ${poisonStacks ? "poisoned" : ""} ${victory ? "victory" : ""} ${defeated ? "defeated" : ""}" aria-label="${playerName(player)}">
    ${victory ? `<div class="victory-banner" aria-hidden="true">
      <span class="victory-mark">★</span> Victory <span class="victory-mark">★</span>
    </div><div class="confetti" aria-hidden="true">${Array.from({ length: 14 }, (_, i) =>
      `<i style="--x:${8 + i * 6.4}%;--delay:${i % 5 * 70}ms;--drift:${i % 2 ? 38 : -38}px"></i>`).join("")}</div>` : ""}
    <div class="fighter-head"><span>${playerName(player)}</span>${active && !(solo && player === 1) ? "<span>Your turn</span>" : ""}</div>
    <h2>${hero.name}</h2>
    <div class="fighter-body">
      <div class="fighter-portrait">
        ${art(fighter.id)}
        ${stunned ? `<div class="stun-stars" aria-hidden="true"><span>★</span><span>★</span><span>★</span></div>` : ""}
        ${shieldBlock ? `<div class="shield-block" aria-hidden="true"><span>🛡️</span><strong>Blocked ${shieldBlock}</strong></div>` : ""}
      </div>
      ${impacts.length ? `<div class="hp-pop" aria-hidden="true">${impacts.map(impact =>
        `<span class="${impact.healing ? "gain" : ""}">${impact.target === "pet" ? "Pet " : ""}${impact.healing ? "+" : "−"}${impact.change} HP</span>`
      ).join("")}</div>` : ""}
      <div class="fighter-stats">
        ${health("Hero", fighter.hp, heroMaxHp(fighter.id))}
        ${hero.petHp ? health(fighter.petHp ? "Pet" : "Pet down", fighter.petHp, hero.petHp) : ""}
        ${formIcon ? `<p class="fighter-status fighter-form"><span aria-hidden="true">${formIcon}</span> ${fighter.form} form</p>` : ""}
        ${poisonStacks ? `<p class="fighter-status">Poisoned${poisonStacks > 1 ? ` × ${poisonStacks}` : ""}</p>` : ""}
        ${fighter.stunned > 0 ? `<p class="fighter-status">Stunned · ${fighter.stunned} ${fighter.stunned === 1 ? "roll" : "rolls"} left</p>` : ""}
        <p class="ability"><strong>${hero.ability}</strong><br>${hero.description}</p>
      </div>
    </div>
    <div class="turn">${turnControls(player)}</div>
    <p class="feedback" ${player === match.active ? 'role="status"' : ""}>
      ${feedback} ${turnMessage}
    </p>
  </section>`;
}

function pips(face) {
  return Array.from({ length: 9 }, (_, i) =>
    `<span class="${dieFaces[face - 1].includes(i) ? "pip" : ""}"></span>`).join("");
}

function battle(focus, action, start) {
  const face = match.pending?.die ?? match.last?.die ?? 1;
  const dieClass = rolling ? "tumbling" : match.pending || action ? "landed" : "";
  const animation = {
    attacker: action && !action.healing ? action.player : null,
    impacts: [...(action?.impacts ?? []), ...(start?.impacts ?? [])]
  };
  app.innerHTML = `<div class="match match-${solo ? "side" : mode}">
    <header class="match-header"><span>Bob Cow Battles</span><span>Turn ${match.turns + Number(!match.finished)}</span></header>
    <div class="arena">
      ${fighterPanel(match.fighters[0], 0, animation)}
      <button type="button" class="dice-tray from-${match.active}" data-action="roll"
        aria-label="${heroes[match.fighters[match.active].id].dice === 2 ? "Roll two dice" : "Roll die"}" ${canRoll() ? "" : "disabled"}>
        <span class="die ${dieClass}" aria-hidden="true" style="--roll-duration:${rollDuration}ms">${pips(face)}</span>
      </button>
      ${fighterPanel(match.fighters[1], 1, animation)}
    </div>
  </div>`;
  if (focus) {
    const player = match.winner ?? match.active;
    app.querySelector(`.fighter.player-${player} .primary:not(:disabled)`)?.focus({ preventScroll: true });
  }
}

function advanceBattle(action, previousStart) {
  battle(true, action, match.start !== previousStart ? match.start : null);
  if (match.finished || match.pending) return;

  if (match.skipped) {
    setTimeout(() => {
      const skippedStart = match.start;
      skipTurn(match);
      advanceBattle(null, skippedStart);
    }, actionPause);
  } else if ((solo && match.active === 1) || match.rolls.length > 0) {
    setTimeout(rollDie, actionPause);
  }
}

function rollDie() {
  rolling = true;
  const face = 1 + Math.floor(Math.random() * 6);
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  battle();
  const die = app.querySelector(".die");
  let preview = 0;
  const cycle = reducedMotion ? null : setInterval(() => {
    preview = (preview + 5) % 6;
    die.innerHTML = pips(preview + 1);
  }, 135);
  setTimeout(() => {
    clearInterval(cycle);
    rolling = false;
    const previousStart = match.start;
    const cpuTurn = solo && match.active === 1;
    roll(match, face);
    if (cpuTurn && match.pending) resolve(match, cpuTarget(match));
    advanceBattle(match.pending ? null : match.last, previousStart);
  }, reducedMotion ? 0 : rollDuration);
}

app.addEventListener("change", event => {
  if (event.target.name === "layout") mode = event.target.value;
  if (event.target.name === "players") {
    solo = event.target.value === "solo";
    if (!solo && picks[0] === picks[1]) picks[1] = null;
    setup();
    app.querySelector('input[name="players"]:checked').focus();
  }
});

app.addEventListener("click", event => {
  const button = event.target.closest("button");
  if (!button || button.disabled) return;
  const { pick, player, action, target } = button.dataset;
  if (pick) {
    picks[Number(player)] = pick;
    for (const card of app.querySelectorAll(".hero-card")) {
      const side = Number(card.dataset.player);
      card.setAttribute("aria-pressed", String(picks[side] === card.dataset.pick));
      card.disabled = !solo && picks[1 - side] === card.dataset.pick;
    }
    app.querySelector(".begin").disabled = !canStart();
  }
  if (action === "start" || action === "rematch") startBattle(action);
  if (action === "setup") {
    match = null;
    setup();
    app.querySelector(".begin").focus();
  }
  if (action === "roll" && canRoll()) rollDie();
  if (target) {
    const previousStart = match.start;
    resolve(match, target);
    advanceBattle(match.last, previousStart);
  }
});

setup();
