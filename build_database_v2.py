"""Build a fresh database; publish only after successful validation."""
import argparse, json, hashlib, os, tempfile, re, unicodedata
from pathlib import Path
import pandas as pd
import geopandas as gpd
import pyogrio
import duckdb

p=argparse.ArgumentParser()
p.add_argument('--source',type=Path,default=Path('.'))
p.add_argument('--database',type=Path,default=Path('database/bangladesh_telecom.duckdb'))
p.add_argument('--bts-file',type=Path,default=None)
p.add_argument('--sheet',default=None)
p.add_argument('--header-row',type=int,default=None,help='Excel row number (1-based); default auto-detect first 50 rows')
for i in range(1,5): p.add_argument(f'--admin{i}',default=f'bgd_admin{i}')
p.add_argument('--replace',action='store_true',help='Replace existing database after successful build; close other users first')
a=p.parse_args(); root=a.source; target=a.database
if target.exists() and not a.replace: p.error('Database exists; use --replace only after backup and closing all clients')
if Path(str(target)+'.wal').exists(): p.error('Existing WAL detected; close database clients and checkpoint before rebuilding')
required=['OPERATOR','SITE CODE','ADDRESS','DIVISION','DISTRICT','THANA','LATITUDE','LONGITUDE']
source=a.bts_file or root/'bts_all_regions_dec_01.xlsx'; gdb=root/'bgd_admin_boundaries.gdb'
def normalize_header(value):
    key = re.sub(r'[^A-Z0-9]', '', unicodedata.normalize('NFKC', str(value)).upper())
    aliases = {'SITECODE':'SITE CODE', 'SITEID':'SITE CODE', 'LAT':'LATITUDE', 'LON':'LONGITUDE', 'LONG':'LONGITUDE', 'LNG':'LONGITUDE'}
    return aliases.get(key, key)

with pd.ExcelFile(source) as book:
    if a.header_row is not None and a.header_row < 1:
        p.error('--header-row must be >= 1')
    sheets = [a.sheet] if a.sheet else book.sheet_names
    candidates = []
    diagnostics = []
    for name in sheets:
        if a.header_row is None:
            preview = pd.read_excel(book, sheet_name=name, header=None, nrows=50, dtype=str)
            rows = list(preview.iterrows())
        else:
            preview = pd.read_excel(book, sheet_name=name, header=None, skiprows=a.header_row-1, nrows=1, dtype=str)
            rows = [(a.header_row-1, row) for _, row in preview.iterrows()]
        best = None
        for idx, row in rows:
            headers = [normalize_header(v) for v in row if pd.notna(v)]
            missing = sorted(set(required)-set(headers))
            if best is None or len(missing) < len(best[1]):
                best = (idx+1, missing)
            if not missing and all(headers.count(c)==1 for c in required):
                candidates.append((name, idx))
        diagnostics.append((name, best))
    if len(candidates) != 1:
        raise ValueError(f'Expected one BTS header; matches (sheet, zero-based row): {candidates}; closest (sheet, (Excel row, missing columns)): {diagnostics}. Use --sheet and --header-row if needed.')
    sheet, header = candidates[0]
    df = pd.read_excel(book, sheet_name=sheet, header=header, dtype=str)
    df.columns = [normalize_header(c) for c in df.columns]
    print(f'BTS sheet: {sheet}; Excel header row: {header+1}; data rows: {len(df)}', flush=True)
if not set(required)<=set(df.columns) or any(list(df.columns).count(c)!=1 for c in required):
    raise ValueError('Missing or duplicate BTS headers')
# Keep original source values as text, including coordinate precision.
df=df[required].copy(); df.insert(0,'record_id',range(1,len(df)+1))
lat=pd.to_numeric(df.LATITUDE,errors='coerce'); lon=pd.to_numeric(df.LONGITUDE,errors='coerce')
valid=lat.between(-90,90)&lon.between(-180,180)&~((lat==0)&(lon==0))
rejected=df.loc[~valid].copy(); rejected['reason']='Invalid/missing coordinate or zero pair'
clean=df.loc[valid].copy(); clean['latitude_num']=lat[valid]; clean['longitude_num']=lon[valid]; clean['operator_key']=clean.OPERATOR.str.strip().str.lower(); clean['coordinate_review']=~(lat[valid].between(20,27)&lon[valid].between(88,93))
if clean.empty: raise ValueError('No valid BTS records')
# Do not guess layer names or CRS.
layers={str(n).lower():str(n) for n,_ in pyogrio.list_layers(gdb)}
target.parent.mkdir(parents=True,exist_ok=True)
with tempfile.TemporaryDirectory(dir=target.parent) as temp:
    stage=Path(temp)/'build.duckdb'; con=duckdb.connect(str(stage))
    try:
        con.execute('INSTALL spatial'); con.execute('LOAD spatial')
        con.register('src_bts',clean); con.register('src_rejected',rejected)
        con.execute('CREATE TABLE bts_sites AS SELECT *, ST_Point(longitude_num, latitude_num) AS geom FROM src_bts')
        con.execute('CREATE TABLE bts_rejected AS SELECT * FROM src_rejected')
        con.execute('CREATE INDEX bts_geom_idx ON bts_sites USING RTREE (geom)')
        con.execute('CREATE TABLE import_history (source VARCHAR, layer VARCHAR, records BIGINT, imported_at TIMESTAMP DEFAULT current_timestamp)')
        con.execute('INSERT INTO import_history(source,layer,records) VALUES (?,?,?)',[str(source),sheet,len(df)])
        points=gpd.GeoDataFrame(clean[['record_id']].copy(),geometry=gpd.points_from_xy(clean.longitude_num,clean.latitude_num),crs='EPSG:4326')
        mappings=[]
        for i in range(1,5):
            requested=getattr(a,f'admin{i}'); layer=layers.get(requested.lower())
            if layer is None: raise ValueError(f'Layer {requested!r} not found; available: {list(layers.values())}. Use --admin{i}.')
            g=pyogrio.read_dataframe(gdb,layer=layer)
            if g.empty or g.crs is None: raise ValueError(f'{layer}: empty or missing CRS')
            g=g.to_crs('EPSG:4326'); geom=g.geometry
            if geom.isna().any() or geom.is_empty.any(): raise ValueError(f'{layer}: null or empty geometries')
            if not geom.is_valid.all(): raise ValueError(f'{layer}: invalid polygons; inspect and repair explicitly')
            if not geom.geom_type.isin(['Polygon','MultiPolygon']).all(): raise ValueError(f'{layer}: non-polygon geometries')
            g=g.reset_index(drop=True); ids=pd.Series(range(1,len(g)+1),index=g.index,name='boundary_id')
            attrs=g.drop(columns=g.geometry.name).apply(lambda col: col.map(lambda v: None if pd.isna(v) else str(v)))
            data=pd.DataFrame({'boundary_id':ids,'attributes_json':attrs.apply(lambda r: json.dumps(r.to_dict(),ensure_ascii=False),axis=1),'wkb':g.geometry.to_wkb()})
            con.register('src_admin',data)
            con.execute(f'CREATE TABLE admin{i} AS SELECT boundary_id, attributes_json::JSON AS attributes, ST_GeomFromWKB(wkb) AS geom FROM src_admin')
            con.unregister('src_admin'); con.execute(f'CREATE INDEX admin{i}_geom_idx ON admin{i} USING RTREE (geom)')
            polygons=gpd.GeoDataFrame({'boundary_id':ids},geometry=g.geometry,crs=g.crs)
            joined=gpd.sjoin(points,polygons,how='inner',predicate='intersects')
            mapping=joined[['record_id','boundary_id']].copy(); mapping['admin_level']=i; mappings.append(mapping)
            con.execute('INSERT INTO import_history(source,layer,records) VALUES (?,?,?)',[str(gdb),layer,len(g)])
            print(f'Admin {i}: {len(g)} polygons; {mapping.record_id.nunique()} matched BTS; {len(mapping)} mapping rows')
        con.register('src_mapping',pd.concat(mappings,ignore_index=True)); con.execute('CREATE TABLE site_admin_mapping AS SELECT * FROM src_mapping')
        con.execute('CREATE INDEX mapping_record_idx ON site_admin_mapping(record_id)')
        con.execute('CREATE VIEW mapping_coverage AS SELECT b.record_id, count(DISTINCT m.admin_level) AS matched_levels FROM bts_sites b LEFT JOIN site_admin_mapping m USING(record_id) GROUP BY b.record_id')
        print(con.execute('SELECT matched_levels,count(*) AS sites FROM mapping_coverage GROUP BY 1 ORDER BY 1').fetchall())
        con.execute('CHECKPOINT')
    finally: con.close()
    if target.exists() and not a.replace: raise FileExistsError(target)
    os.replace(stage,target)
print(f'Database: {target}; imported {len(clean)} BTS records; rejected {len(rejected)}. No deduplication applied.')
