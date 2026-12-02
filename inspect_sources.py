import argparse
from pathlib import Path
import json
import pandas as pd
import pyogrio
import duckdb

p=argparse.ArgumentParser(); p.add_argument('--source',type=Path,default=Path('.')); a=p.parse_args()
root=a.source
report={}
for name in ['bts_all_regions_dec_01.xlsx','bgd_admin_boundaries.xlsx']:
    path=root/name
    try:
        with pd.ExcelFile(path) as book:
            report[name]=[{'sheet':s,'columns':list(pd.read_excel(book,sheet_name=s,nrows=0).columns)} for s in book.sheet_names]
    except Exception as e: report[name]={'error':str(e)}
try:
    path=root/'bgd_admin_boundaries.gdb'
    report['gdb']=[]
    for layer, kind in pyogrio.list_layers(path):
        info=pyogrio.read_info(path,layer=layer)
        report['gdb'].append({'layer':layer,'geometry':kind,'crs':info['crs'],'features':info['features'],'fields':list(info['fields'])})
except Exception as e: report['gdb_error']=str(e)
try:
    with (root/'bangladeshgis.sql').open(encoding='utf-8',errors='replace') as f:
        report['sql_schema_preview']=[line.strip()[:300] for line in f if line.lstrip().upper().startswith(('CREATE TABLE','CREATE SCHEMA','CREATE EXTENSION','CREATE INDEX','ALTER TABLE'))][:100]
except Exception as e: report['sql_error']=str(e)
try:
    with duckdb.connect() as con:
        con.execute('INSTALL spatial'); con.execute('LOAD spatial'); report['duckdb_spatial']='OK'
except Exception as e: report['duckdb_spatial']=str(e)
output=json.dumps(report,indent=2,ensure_ascii=False,default=str)
Path('inspection_report.json').write_text(output,encoding='utf-8'); print(output)
