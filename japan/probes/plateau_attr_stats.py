import zipfile, re, sys, collections, json
zp, out = sys.argv[1], sys.argv[2]
z = zipfile.ZipFile(zp)
U = collections.Counter(); S = collections.Counter(); US = collections.Counter()
yr = collections.Counter(); nf = collections.Counter(); tags = collections.Counter(); n = 0
hU = collections.defaultdict(list)
rx = lambda k: re.compile('<' + k + r'[^>]*>([^<]*)<')
ru, rs, ry, rn, rh = rx('bldg:usage'), rx('uro:buildingStructureType'), rx('bldg:yearOfConstruction'), rx('bldg:storeysAboveGround'), rx('bldg:measuredHeight')
rt = re.compile(r'<((?:bldg|uro):[A-Za-z]+)')
for name in z.namelist():
    if not name.endswith('.gml') or '/bldg/' not in name and not name.startswith('udx/bldg/'):
        continue
    t = z.read(name).decode('utf8', 'replace')
    for b in t.split('<bldg:Building ')[1:]:
        n += 1
        u = (ru.search(b) or [None, ''])[1]; s = (rs.search(b) or [None, ''])[1]
        U[u] += 1; S[s] += 1; US[u + '/' + s] += 1
        y = (ry.search(b) or [None, ''])[1]; yr['known' if y and y not in ('0001', '9999', '0') else 'unknown'] += 1
        f = (rn.search(b) or [None, ''])[1]; nf['known' if f and f != '9999' else 'unknown'] += 1
        for k in set(rt.findall(b)): tags[k] += 1
json.dump({'n': n, 'usage': U.most_common(), 'struct': S.most_common(), 'us': US.most_common(40), 'year': yr, 'floors': nf,
           'tags': tags.most_common(90)}, open(out, 'w'), ensure_ascii=False, indent=1)
print(zp, n)
