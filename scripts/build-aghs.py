# Refreshes the "excess" numbers in public/aghs_upgrades.json from windrun's ability-aghs export.
# Which picks have a Scepter/Shard upgrade (and "needs") is hand-kept in the file; this only recomputes
# excess = (winrate with upgrade - without) - that patch's average for picks with no such upgrade.
# Usage: python3 scripts/build-aghs.py <windrun-repo>/src/data <ability-aghs.json> public
import json, sys, statistics as st
src, aghs_path, outdir = sys.argv[1:4]
def ts_obj(path, var):
    t = open(path).read(); i = t.index('export const ' + var); i = t.index('{', i); d = 0
    for j in range(i, len(t)):
        if t[j] == '{': d += 1
        elif t[j] == '}':
            d -= 1
            if d == 0: return json.loads(t[i:j + 1])
AB = ts_obj(src + '/abilities.ts', 'abilitiesById'); HE = ts_obj(src + '/heroes.ts', 'heroesById')
def key(i):
    if i < 0: h = HE.get(str(-i)); return h and h['npc'].replace('npc_dota_hero_', '')
    a = AB.get(str(i)); return a and a.get('shortName')
data = json.load(open(aghs_path))['data']; patch = data['patches']['overall'][-1]
ag = {key(x['abilityId']): x for x in data['abilityAghs'] if key(x['abilityId'])}
path = outdir + '/aghs_upgrades.json'; f = json.load(open(path)); base = {}
for kind, (A, N) in {'scepter': ('aghsScepter', 'noAghsScepter'), 'shard': ('aghsShard', 'noAghsShard')}.items():
    d = {k: (x[A]['winrate'] - x[N]['winrate']) * 100 for k, x in ag.items() if x.get(A, {}).get('total') and x.get(N, {}).get('total')}
    base[kind] = st.mean(v for k, v in d.items() if k not in f[kind])
    for k, v in f[kind].items():
        if k in d: v['excess'] = round(d[k] - base[kind], 2)
        else: print('no data for', kind, k)
f['patch'] = patch
f['note'] = ('Scepter/shard upgrades per AD pick (game files + Brandon corrections). excess = winrate with upgrade - without, '
             'minus the average for picks with no such upgrade (%s: scepter %.2f, shard %.2f). needs = other picks required in the same build. '
             'Refreshed by scripts/build-aghs.py.' % (patch, base['scepter'], base['shard']))
json.dump(f, open(path, 'w'), indent=1, ensure_ascii=False)
print(patch, {k: round(v, 2) for k, v in base.items()}, {k: len(f[k]) for k in ('scepter', 'shard')})
