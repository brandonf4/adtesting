# Builds public/role_skew.json from windrun exports for one patch, then applies the hand-set
# values in scripts/role_overrides.json (they survive every rebuild).
# Usage: python3 scripts/build-role-skew.py <windrun-repo>/src/data <dir with ability-shifts.json and
#        ability-hero-attributes.json> public
# Raw role lists, per ability (heroes_abilities.json names, hero models excluded):
#   pos1    = windrun GPM shift
#   mid     = stat formula: z(xpm) + .5 z(kills) + .5 z(dmg) - .5 z(gpm) - .5 z(deaths) - .5 z(K+A - kills)
#             + .5 z(int pick %) - 1.5 z(agi pick %) - .5 z(str pick %) + .5 z(melee pick %)
#   offlane = % of picks on strength heroes
#   support = K+A shift minus kills shift
# Each role is then z-scored over all abilities (population sd) so roles share one scale.
import json, sys, statistics as st
src, wdir, outdir = sys.argv[1:4]
def ts_obj(path, var):
    t = open(path).read(); i = t.index('export const ' + var); i = t.index('{', i); d = 0
    for j in range(i, len(t)):
        if t[j] == '{': d += 1
        elif t[j] == '}':
            d -= 1
            if d == 0: return json.loads(t[i:j + 1])
AB = ts_obj(src + '/abilities.ts', 'abilitiesById')
shifts = json.load(open(wdir + '/ability-shifts.json'))['data']
attrs = json.load(open(wdir + '/ability-hero-attributes.json'))['data']['abilityHeroAttributeStats']
patch = shifts['patches']['overall'][-1]
names = {}
for h in json.load(open(outdir + '/heroes_abilities.json')):
    for a in h['abilities']: names[a['name']] = (a['display_name'], h['display_name'])
ov = json.load(open('scripts/role_overrides.json'))
raw = {}
for s in shifts['abilityShifts']:
    aid = s['abilityId']
    if aid <= 0 or str(aid) not in AB: continue
    k = AB[str(aid)]['shortName']
    if k not in names: continue
    n = {g: (attrs[g].get(str(aid)) or {}).get('numPicks', 0) for g in attrs}
    tot = sum(n[g] for g in ('str', 'agi', 'int', 'uni')) or 1; tm = (n['melee'] + n['ranged']) or 1
    raw[k] = dict(pos1=s['gpmShift'], support=s['killAssistShift'] - s['killsShift'], offlane=100 * n['str'] / tot,
                  xpm=s['xpmShift'], kills=s['killsShift'], dmg=s['dmgShift'], gpm=s['gpmShift'], deaths=s['deathsShift'],
                  assists=s['killAssistShift'] - s['killsShift'], int=n['int'] / tot, agi=n['agi'] / tot, str=n['str'] / tot, melee=n['melee'] / tm)
keys = sorted(raw)
W = dict(xpm=1, kills=.5, dmg=.5, gpm=-.5, deaths=-.5, assists=-.5, int=.5, agi=-1.5, str=-.5, melee=.5)
ms = {f: (st.mean(raw[k][f] for k in keys), st.pstdev(raw[k][f] for k in keys)) for f in W}
for k in keys: raw[k]['mid'] = sum(w * (raw[k][f] - ms[f][0]) / ms[f][1] for f, w in W.items())
for rl, d in ov['list_values'].items():
    for k, v in d.items():
        if k in raw: raw[k][rl] = v
for k, v in ov['offlane_adjust'].items():
    if k in raw: raw[k]['offlane'] += v
ROLES = ['pos1', 'mid', 'offlane', 'support']; dec = {'pos1': 3, 'mid': 2, 'offlane': 1, 'support': 3}
scale = {r: {'mean': round(st.mean(raw[k][r] for k in keys), 4), 'sd': round(st.pstdev(raw[k][r] for k in keys), 4), 'n': len(keys)} for r in ROLES}
out = {}
for k in keys:
    e = {'ability': names[k][0], 'hero': names[k][1]}
    for r in ROLES:
        z = (raw[k][r] - scale[r]['mean']) / scale[r]['sd']
        if r in ov['final_z'].get(k, {}):
            z = ov['final_z'][k][r]; raw[k][r] = z * scale[r]['sd'] + scale[r]['mean']
        e[r] = round(z, 3)
    e['raw'] = {r: round(raw[k][r], dec[r]) for r in ROLES}
    out[k] = e
missing = [k for k in list(ov['final_z']) + [k for d in ov['list_values'].values() for k in d] + list(ov['offlane_adjust']) if k not in raw]
desc = ('Role skew per ability, keyed by heroes_abilities.json ability name. Each role value is a z-score of that role list '
        '(list value minus its mean, divided by its std dev), so roles are on one scale. Raw list values are under raw. '
        'pos1 = GPM shift; mid = stat formula; offlane = strength pick share; support = K+A shift minus kills shift; '
        'all with manual adjustments (scripts/role_overrides.json). Built by scripts/build-role-skew.py.')
json.dump({'patch': patch, 'description': desc, 'roles': ROLES, 'scale': scale, 'abilities': out}, open(outdir + '/role_skew.json', 'w'), indent=1, ensure_ascii=False)
print('patch', patch, 'abilities', len(out), 'overrides not found', sorted(set(missing)))
