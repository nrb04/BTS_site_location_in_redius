import argparse
from datetime import datetime
from search_engine import search,DB
from export_results import export
p=argparse.ArgumentParser(); p.add_argument('--lat',type=float); p.add_argument('--lon',type=float); p.add_argument('--radius',type=float); p.add_argument('--unit',choices=['m','km','ft'],default='m'); p.add_argument('--operator',default='all'); p.add_argument('--database',default=str(DB)); p.add_argument('--basemap',action='store_true'); p.add_argument('--output'); a=p.parse_args()
if a.lat is None: a.lat=float(input('Latitude: '))
if a.lon is None: a.lon=float(input('Longitude: '))
if a.radius is None:
    a.radius=float(input('Radius: ')); a.unit=input('Unit (m/km/ft) [m]: ').strip() or 'm'
r=search(a.lat,a.lon,a.radius,a.unit,a.operator.lower(),a.database)
print('Total BTS records:',len(r['hits'])); print(r['hits'].groupby('OPERATOR',dropna=False).size()); print('Center admin:',r['center'].to_string(index=False)); print('Nearest:',r['nearest'][['OPERATOR','SITE CODE','DISTANCE_M']].to_string(index=False))
folder=a.output or 'output/search_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'); export(r,folder,a.basemap); print('Exported:',folder)
