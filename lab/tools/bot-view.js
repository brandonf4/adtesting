// The site bot's own view of finished builds: for every pick, the bot's
// personal score for it given the rest of that seat's build (as if it were the
// last pick of the draft). Order-only parts (denial, scarcity, get-back, pool)
// are left out. Output per game: Radiant minus Dire for each part.
//   node tools/bot-view.js > runs/bot-view.json
'use strict';
const fs = require('fs'), path = require('path');
const { loadEngine } = require('../engine');
const PARTS = ['base', 'ownSynergy', 'combo', 'scepter', 'shard', 'heroCounters', 'heroCombos'];
(async () => {
  const e = await loadEngine(), L = e.lab;
  const H = L.ALL_HEROES, heroes = new Set(H.map(h => h.name)), abil = new Set(H.flatMap(h => h.abilities.map(a => a.name)));
  const dir = path.join(__dirname, '../data'), seen = new Set();
  const src = process.argv[2] ? JSON.parse(fs.readFileSync(process.argv[2], 'utf8')) : fs.readdirSync(dir).filter(f => /^ad-games.*\.jsonl$/.test(f)).sort()
    .flatMap(f => fs.readFileSync(path.join(dir, f), 'utf8').split('\n').filter(Boolean).map(JSON.parse))
    .filter(g => !seen.has(g.match_id) && seen.add(g.match_id));
  const [k, N] = (process.env.SHARD || '0/1').split('/').map(Number), last = +(process.env.LAST || 0);
  const todo = (last ? [...src].sort((a, b) => a.start_time - b.start_time).slice(-last) : src).filter((_, i) => i % N === k);
  const out = [];
  for (const g of todo) {
    const ps = [...g.players].sort((a, b) => a.slot - b.slot);
    if (ps.length !== 10 || ps.some(p => !heroes.has(p.hero))) continue;
    const seatNames = ps.map(p => [p.hero, ...p.abilities.filter(a => abil.has(a))]);
    if (seatNames.some(s => s.length < 4)) continue;
    e.setPool(seatNames.flat());
    const seats = seatNames.map(s => s.map(n => e.item(n)));
    L.picks = seats.map(s => [...s]); L.pickIndex = 39; L.resetCache();
    const team = [{}, {}];
    for (let s = 0; s < 10; s++) {
      for (const it of seats[s]) {
        L.picks[s] = seats[s].filter(x => x !== it);
        const pp = L.personalParts(it, s);
        for (const k of PARTS) team[s < 5 ? 0 : 1][k] = (team[s < 5 ? 0 : 1][k] || 0) - (Number.isFinite(pp[k]) ? pp[k] : 0);
      }
      L.picks[s] = [...seats[s]];
    }
    out.push({ match_id: g.match_id, diff: Object.fromEntries(PARTS.map(k => [k, team[0][k] - team[1][k]])) });
  }
  process.stdout.write(JSON.stringify(out));
  process.stderr.write(`${out.length} games\n`);
})();
