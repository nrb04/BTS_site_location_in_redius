from pathlib import Path
import json
import math
import duckdb
import numpy as np
import pandas as pd
from pyproj import Geod
from shapely.geometry import Polygon, mapping

DB = Path(__file__).resolve().parent / 'database/bangladesh_telecom.duckdb'
GEOD = Geod(ellps='WGS84')

def connect(db=DB):
    con = duckdb.connect(str(db), read_only=True)
    try: con.execute('LOAD spatial')
    except Exception:
        con.close(); raise
    return con

def operators(db=DB):
    with connect(db) as con:
        return [r[0] for r in con.execute('SELECT DISTINCT operator_key FROM bts_sites WHERE operator_key IS NOT NULL ORDER BY 1').fetchall()]

def search(lat, lon, radius, unit='m', operator='all', db=DB):
    lat, lon, radius = map(float, (lat, lon, radius))
    meters = radius * {'m':1, 'km':1000, 'ft':0.3048}[unit]
    if not all(map(math.isfinite,(lat,lon,meters))) or not (20 <= lat <= 27 and 88 <= lon <= 93 and 0 < meters <= 500000):
        raise ValueError('Use Bangladesh-region coordinates (20–27 N, 88–93 E) and radius > 0 and <= 500 km.')
    angles=np.linspace(0,360,721)
    xs,ys,_=GEOD.fwd(np.full(721,lon),np.full(721,lat),angles,np.full(721,meters))
    circle=Polygon(zip(xs,ys))
    with connect(db) as con:
        sql='SELECT * EXCLUDE (geom) FROM bts_sites'
        sites=con.execute(sql if operator=='all' else sql+' WHERE operator_key=?', [] if operator=='all' else [operator]).df()
        if len(sites):
            _,_,dist=GEOD.inv(np.full(len(sites),lon),np.full(len(sites),lat),sites.longitude_num.to_numpy(),sites.latitude_num.to_numpy())
            sites['DISTANCE_M']=dist
        else: sites['DISTANCE_M']=pd.Series(dtype=float)
        sites=sites.sort_values(['DISTANCE_M','record_id']); sites['DISTANCE_KM']=sites.DISTANCE_M/1000; sites['DISTANCE_FT']=sites.DISTANCE_M/0.3048
        hits=sites[sites.DISTANCE_M<=meters].copy(); nearest=sites.head(1).copy()
        center=[]; areas=[]; features=[]
        for level in range(1,5):
            name=f'adm{level}_name'; code=f'adm{level}_pcode'
            m=con.execute(f'''SELECT m.record_id, string_agg(DISTINCT json_extract_string(a.attributes, '$.{name}'), ' | ' ORDER BY json_extract_string(a.attributes, '$.{name}')) AS BGD_ADMIN{level}, string_agg(DISTINCT json_extract_string(a.attributes, '$.{code}'), ' | ' ORDER BY json_extract_string(a.attributes, '$.{code}')) AS ADMIN{level}_PCODE FROM site_admin_mapping m JOIN admin{level} a USING(boundary_id) WHERE m.admin_level={level} GROUP BY m.record_id''').df()
            hits=hits.merge(m,on='record_id',how='left'); nearest=nearest.merge(m,on='record_id',how='left')
            for bid,attrs,geo,at_center in con.execute(f'''SELECT boundary_id, attributes::VARCHAR, ST_AsGeoJSON(geom), ST_Intersects(geom, ST_Point(?,?)) FROM admin{level} WHERE ST_Intersects(geom,ST_GeomFromText(?))''',[lon,lat,circle.wkt]).fetchall():
                a=json.loads(attrs); row={'level':level,'boundary_id':bid,**a}; areas.append(row)
                if at_center: center.append(row)
                features.append({'type':'Feature','geometry':json.loads(geo),'properties':{'level':level,'name':a.get(name),'pcode':a.get(code)}})
    return dict(lat=lat,lon=lon,radius_m=meters,operator=operator,hits=hits,nearest=nearest,center=pd.DataFrame(center),areas=pd.DataFrame(areas),boundaries={'type':'FeatureCollection','features':features},circle=mapping(circle))
