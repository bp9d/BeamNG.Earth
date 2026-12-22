import zipfile, re, sys, collections, json, gzip, glob, math
zp, lat0, lat1, lon0, lon1 = sys.argv[1], *map(float, sys.argv[2:6])
def area(ring):
    la = ring[0][1]; kx = 111320 * math.cos(math.radians(la)); ky = 110540
    return abs(sum((a[0] * kx) * (b[1] * ky) - (b[0] * kx) * (a[1] * ky) for a, b in zip(ring, ring[1:]))) / 2
roof = {}
for p in glob.glob('japan/plateau_data/14/*/*.json.gz'):
    for f in json.load(gzip.open(p, 'rt', encoding='utf-8'))['features']:
        pr = f['properties']; g = f['geometry']
        ring = g['coordinates'][0] if g['type'] == 'Polygon' else g['coordinates'][0][0]
        if not (lat0 <= ring[0][1] <= lat1 and lon0 <= ring[0][0] <= lon1): continue
        if 'roof_height' in pr or pr.get('roof_shape') or pr.get('parts'):
            roof[pr['id']] = (pr.get('roof_shape') or ('parts' if pr.get('parts') else 'mixed'), area(ring), pr.get('height'), pr.get('roof_height'))
print('lod2 buildings', len(roof))
z = zipfile.ZipFile(zp)
rx = lambda k: re.compile('<' + k + r'[^>]*>([^<]*)<')
ru, rs, ry, ri = rx('bldg:usage'), rx('uro:buildingStructureType'), rx('bldg:yearOfConstruction'), re.compile(r'gml:id="([^"]+)"')
T = collections.defaultdict(collections.Counter); Y = collections.defaultdict(collections.Counter); A = collections.defaultdict(list)
for name in z.namelist():
    if not name.endswith('.gml') or 'udx/bldg/' not in name: continue
    t = z.read(name).decode('utf8', 'replace')
    for b in t.split('<bldg:Building ')[1:]:
        m = ri.search(b)
        if not m or m[1] not in roof: continue
        shape, ar, h, rh = roof[m[1]]
        u = (ru.search(b) or [None, ''])[1]; s = (rs.search(b) or [None, ''])[1]; y = (ry.search(b) or [None, ''])[1]
        size = 'S' if ar < 40 else 'M' if ar <= 260 else 'L'
        shape = shape if shape in ('flat', 'gabled', 'hipped', 'skillion', 'mixed', 'parts') else 'other'
        T[(u, s, size)][shape] += 1; T[('all', s, size)][shape] += 1; T[(u, 'all', size)][shape] += 1
        if y.isdigit() and 1800 < int(y) < 2100 and size == 'M' and u == '411':
            Y[(int(y) // 20) * 20][shape] += 1
for k in sorted(T, key=lambda k: -sum(T[k].values())):
    n = sum(T[k].values())
    if n < 150: continue
    print('%-4s %-4s %s %6d  ' % (*k, n) + ' '.join(f'{s}:{100 * T[k][s] / n:.0f}' for s in ('flat', 'gabled', 'hipped', 'skillion', 'other', 'mixed', 'parts')))
print('houses (411, M) by year')
for k in sorted(Y):
    n = sum(Y[k].values()); print(' ', k, n, ' '.join(f'{s}:{100 * Y[k][s] / n:.0f}' for s in ('flat', 'gabled', 'hipped', 'skillion', 'other', 'mixed')))
