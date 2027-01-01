# Tests ability counters on real AD games, one patch at a time (games from different
# patches aren't comparable). For each of the two newest patches it fits a base model
# (judge features minus its counter term, plus each spell/model's own strength), then asks:
#  1. does Brandon's counter list (judge/ability-counter-pairs.json) add to it?
#  2. do individual spell-vs-spell pairs replicate between two random halves of the games?
#  3. do function-group pairs (data/ability_tags.json) replicate between halves and patches?
# Run from anywhere: python3 lab/ml/counter-test.py [outdir]   (needs scikit-learn, scipy, statsmodels)
import json, glob, numpy as np, sys, collections
from scipy import sparse
from sklearn.linear_model import LogisticRegression
import statsmodels.api as sm
import os
L=os.path.join(os.path.dirname(os.path.abspath(__file__)),'..')+'/'
OUT=(sys.argv[1] if len(sys.argv)>1 else L+'runs')+'/'
games={}
for f in sorted(glob.glob(L+'data/ad-games*.jsonl')):
    for l in open(f):
        if l.strip(): g=json.loads(l); games[g['match_id']]=g
F=[f for f in json.load(open(L+'runs/ad-games-features.json')) if f['match_id'] in games]
print('patch counts',collections.Counter(f['patch'] for f in F).most_common(4))
H=json.load(open(L+'../public/heroes_abilities.json'))
byd={}
for h in H:
    byd[(h['display_name']+' (model)',h['display_name'])]='model_'+h['name']
    for a in h['abilities']: byd[(a['display_name'],h['display_name'])]=a['name']
CP=[]
for r in json.load(open(L+'judge/ability-counter-pairs.json')):
    a=byd.get((r['counter'],r['counter_hero'])); b=byd.get((r['countered'],r['countered_hero']))
    if a and b: CP.append((a,b,r['value'],r))
print('counter pairs mapped',len(CP))
def items(p):
    return ['model_'+p['hero']]+[x for x in p['abilities'] if not x.startswith('ad_special')]
voc={}
for g in games.values():
    for p in g['players']:
        for it in items(p): voc.setdefault(it,len(voc))
V=len(voc); print('items',V)
feat=['strength','synergy','aghs','roleFitLost','heroCounters','notes','buildFit']
out={}
PATCHES=sorted({f['patch'] for f in F})[-2:][::-1]; NEW,OLD=PATCHES
for patch in PATCHES:
    P=[f for f in F if f['patch']==patch]; n=len(P)
    y=np.array([int(f['radiant_win']) for f in P])
    J=np.array([[f['diff'][k] for k in feat] for f in P]); J=(J-J.mean(0))/(J.std(0)+1e-9)
    side=[]  # per game: radiant item ids, dire item ids
    rows,cols,vals=[],[],[]
    for i,f in enumerate(P):
        g=games[f['match_id']]; R=set();D=set()
        for p in g['players']:
            (R if p['slot']<128 else D).update(voc[x] for x in items(p))
        side.append((np.array(sorted(R)),np.array(sorted(D))))
        for a in R: rows.append(i);cols.append(a);vals.append(1)
        for a in D: rows.append(i);cols.append(a);vals.append(-1)
    M=sparse.csr_matrix((vals,(rows,cols)),shape=(n,V))
    X=sparse.hstack([sparse.csr_matrix(J),M]).tocsr()
    # base: judge features (minus its counter term) + each item's own strength
    half=np.array([f['match_id']%2 for f in P]); p=np.zeros(n)
    for h in (0,1):  # each half gets its own base model, so the halves stay independent
        m=LogisticRegression(C=0.05,max_iter=3000); m.fit(X[half==h],y[half==h]); p[half==h]=m.predict_proba(X[half==h])[:,1]
    # in-sample p is fine for pair tests since pairs aren't in the model
    # pair accumulators: oriented "a on side, b on other": score for a's side
    res=np.zeros(V*V); var=np.zeros(V*V); cnt=np.zeros(V*V); win=np.zeros(V*V); exp=np.zeros(V*V)
    resH=[np.zeros(V*V),np.zeros(V*V)]; varH=[np.zeros(V*V),np.zeros(V*V)]
    for i,(R,D) in enumerate(side):
        for A,B,yy,pp in ((R,D,y[i],p[i]),(D,R,1-y[i],1-p[i])):
            ids=(A[:,None]*V+B[None,:]).ravel()
            res[ids]+=yy-pp; var[ids]+=pp*(1-pp); cnt[ids]+=1; win[ids]+=yy; exp[ids]+=pp
            resH[half[i]][ids]+=yy-pp; varH[half[i]][ids]+=pp*(1-pp)
    out[patch]=dict(n=n,res=res,var=var,cnt=cnt,win=win,exp=exp,resH=resH,varH=varH,p=p,y=y,side=side,J=J,M=M)
    print(f'\n=== patch {patch}: {n} games')
    # pair coverage
    allc=cnt[cnt>0]
    print('cross pairs seen',len(allc),'median games',np.median(allc),'pairs with >=300 games',(cnt>=300).sum(),'>=1000',(cnt>=1000).sum())
    cc=np.array([cnt[voc[a]*V+voc[b]] for a,b,_,_ in CP if a in voc and b in voc])
    print('your counter pairs: median games',np.median(cc),'min',cc.min(),'max',cc.max())
    # test 1: your counter list as one term on top of base
    s=np.zeros(n); su=np.zeros(n)
    Rm=(M>0).astype(float).tocsc(); Dm=(M<0).astype(float).tocsc()
    for a,b,v,_ in CP:
        if a not in voc or b not in voc: continue
        ia,ib=voc[a],voc[b]
        t=(Rm[:,ia].toarray().ravel()*Dm[:,ib].toarray().ravel())-(Dm[:,ia].toarray().ravel()*Rm[:,ib].toarray().ravel())
        s+=v*t; su+=t
    lo=np.log(p/(1-p))
    for name,z in (('weighted by your strength values',s),('each pair counts 1',su)):
        r=sm.GLM(y,sm.add_constant(z),family=sm.families.Binomial(),offset=lo).fit()
        print(f'  counter list ({name}): coef {r.params[1]:+.4f} p={r.pvalues[1]:.3g}  games touched {(z!=0).sum()}')
    # per-pair direction agreement
    agree=[];tot=0
    rows_out=[]
    for a,b,v,r0 in CP:
        if a not in voc or b not in voc: continue
        k=voc[a]*V+voc[b]
        if cnt[k]<50: continue
        z=res[k]/np.sqrt(var[k]); rows_out.append((z,cnt[k],win[k]/cnt[k],exp[k]/cnt[k],r0))
    zz=np.array([r[0] for r in rows_out])
    print(f'  pairs with 50+ games: {len(zz)}; counter side did better than expected in {np.mean(zz>0):.0%}; mean z {zz.mean():+.2f}; |z|>2 good {np.sum(zz>2)} bad {np.sum(zz<-2)} (chance ~{len(zz)*0.023:.0f} each)')
    out[patch]['rows']=rows_out
    # discovery: split-half replication on all pairs with >=400 games
    ok=np.where(cnt>=400)[0]
    z0=resH[0][ok]/np.sqrt(varH[0][ok]+1e-9); z1=resH[1][ok]/np.sqrt(varH[1][ok]+1e-9)
    print(f'  all pairs with 400+ games: {len(ok)}; half-vs-half correlation of surprise {np.corrcoef(z0,z1)[0,1]:+.3f}')
    top=np.argsort(-z0)[:200]
    print(f'  top 200 in half A: mean z in half B {z1[top].mean():+.2f} (0 = no signal); bottom 200: {z1[np.argsort(z0)[:200]].mean():+.2f}')

# which of the list's pairs hold up in both patches
a61={r[4]['counter']+' > '+r[4]['countered']:r for r in out[NEW]['rows']}; a60={r[4]['counter']+' > '+r[4]['countered']:r for r in out[OLD]['rows']}
both=[(k,a61[k],a60[k]) for k in a61 if k in a60]
zc=np.corrcoef([b[1][0] for b in both],[b[2][0] for b in both])[0,1]
print('\nlist pairs: correlation of surprise between patches',round(zc,3),'over',len(both))
print('strongest in both patches:')
for k,x,z in sorted(both,key=lambda b:-(b[1][0]+b[2][0]))[:15]:
    print(f'  {k:55s} p61 {x[2]:.1%} vs exp {x[3]:.1%} (n={x[1]:.0f}, z={x[0]:+.1f}) | p60 z={z[0]:+.1f}')
print('wrong way in both patches:')
for k,x,z in sorted(both,key=lambda b:(b[1][0]+b[2][0]))[:10]:
    print(f'  {k:55s} p61 {x[2]:.1%} vs exp {x[3]:.1%} (n={x[1]:.0f}, z={x[0]:+.1f}) | p60 z={z[0]:+.1f}')
json.dump([dict(pair=k,counter_hero=x[4]['counter_hero'],countered_hero=x[4]['countered_hero'],list_value=x[4]['value'],
   p61_games=int(x[1]),p61_win=round(x[2],4),p61_expected=round(x[3],4),p61_z=round(x[0],2),p60_games=int(z[1]),p60_win=round(z[2],4),p60_expected=round(z[3],4),p60_z=round(z[0],2)) for k,x,z in both],open(''+OUT+'list-pairs.json','w'),indent=1)
# function-group counters: tag vs tag, split-half
T=json.load(open(L+'data/ability_tags.json')); tg=T['tags']; tg.update(json.load(open(L+'data/ability_tags_edits.json')))
tags=sorted(T['legend']); K=len(tags); ti={t:i for i,t in enumerate(tags)}
Tm=np.zeros((V,K))
for it,i in voc.items():
    for t in tg.get(it,[]):
        if t in ti: Tm[i,ti[t]]=1
for patch in PATCHES:
    d=out[patch]; zs=[]
    for h in (0,1):
        R=d['resH'][h].reshape(V,V); Va=d['varH'][h].reshape(V,V)
        zs.append((Tm.T@R@Tm/np.sqrt(Tm.T@Va@Tm+1e-9)).ravel())
    print(f'patch {patch}: tag-vs-tag ({K*K} combos) half-vs-half correlation {np.corrcoef(zs[0],zs[1])[0,1]:+.3f}')
    zf=(Tm.T@d['res'].reshape(V,V)@Tm/np.sqrt(Tm.T@d['var'].reshape(V,V)@Tm)); d['tagz']=zf
tz=np.corrcoef(out[NEW]['tagz'].ravel(),out[OLD]['tagz'].ravel())[0,1]; print('tag-vs-tag correlation between patches',round(tz,3))
s=out[NEW]['tagz']+out[OLD]['tagz']
idx=np.dstack(np.unravel_index(np.argsort(-s.ravel()),s.shape))[0]
print('group counters strongest in both patches (my group > their group):')
for i,j in idx[:12]: print(f'  {T["legend"][tags[i]][:40]:40s} > {T["legend"][tags[j]][:40]:40s} z61 {out[NEW]["tagz"][i,j]:+.1f} z60 {out[OLD]["tagz"][i,j]:+.1f}')
G=[]
for i in range(K):
    for j in range(K):
        G.append(dict(mine=T['legend'][tags[i]],theirs=T['legend'][tags[j]],z61=round(float(out[NEW]['tagz'][i,j]),2),z60=round(float(out[OLD]['tagz'][i,j]),2)))
G.sort(key=lambda g:-(g['z61']+g['z60']))
json.dump(G,open(''+OUT+'group-pairs.json','w'),indent=1)
