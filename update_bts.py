import argparse,subprocess,sys,tempfile,shutil,os
from pathlib import Path
from datetime import datetime
import duckdb
from search_engine import DB
p=argparse.ArgumentParser(description='Stage a complete BTS snapshot and compare before publication. Close all database clients first.')
p.add_argument('--bts-file',required=True,type=Path); p.add_argument('--source',type=Path,default=Path('.')); p.add_argument('--database',type=Path,default=DB); p.add_argument('--sheet'); p.add_argument('--header-row',type=int); p.add_argument('--apply',action='store_true'); p.add_argument('--allow-rejected',action='store_true'); a=p.parse_args()
target=a.database.resolve(); stamp=datetime.now().strftime('%Y%m%d_%H%M%S_%f'); out=target.parent/'updates'/stamp; out.mkdir(parents=True)
if not target.is_file(): p.error('Current database missing')
if Path(str(target)+'.wal').exists(): p.error('WAL exists: close clients and checkpoint first')
with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
    stage=Path(tmp)/'candidate.duckdb'; cmd=[sys.executable,str(Path(__file__).with_name('build_database_v2.py')),'--source',str(a.source),'--bts-file',str(a.bts_file.resolve()),'--database',str(stage)]
    if a.sheet: cmd+=['--sheet',a.sheet]
    if a.header_row: cmd+=['--header-row',str(a.header_row)]
    subprocess.run(cmd,check=True)
    with duckdb.connect(str(stage)) as con:
        con.execute('LOAD spatial'); con.execute('ATTACH ? AS old_db (READ_ONLY)' if False else "ATTACH '"+str(target).replace("'","''")+"' AS old_db (READ_ONLY)")
        cols='OPERATOR,"SITE CODE",ADDRESS,DIVISION,DISTRICT,THANA,LATITUDE,LONGITUDE'
        for label,left,right in [('added_or_changed','bts_sites','old_db.bts_sites'),('removed_or_changed','old_db.bts_sites','bts_sites')]:
            df=con.execute(f'SELECT {cols} FROM {left} EXCEPT ALL SELECT {cols} FROM {right}').df(); df.to_csv(out/(label+'.csv'),index=False); print(label,len(df))
        counts=con.execute('SELECT operator_key,count(*) AS records FROM bts_sites GROUP BY 1 ORDER BY 1').df(); counts.to_csv(out/'operator_counts.csv',index=False)
        coverage=con.execute('SELECT matched_levels,count(*) AS records FROM mapping_coverage GROUP BY 1 ORDER BY 1').df(); coverage.to_csv(out/'mapping_coverage.csv',index=False); print(coverage.to_string(index=False))
        rejected=con.execute('SELECT count(*) FROM bts_rejected').fetchone()[0]; print('Rejected:',rejected)
        con.execute('DETACH old_db'); con.execute('CHECKPOINT')
    if a.apply:
        if rejected and not a.allow_rejected: raise SystemExit('Not published: rejected rows exist; review before using --allow-rejected')
        if Path(str(target)+'.wal').exists(): raise SystemExit('WAL appeared; not published')
        backup=out/'previous.duckdb'; shutil.copy2(target,backup); os.replace(stage,target); print('Published:',target,'Backup:',backup)
    else: print('Preview only: existing database unchanged. Rerun with --apply after review.')
print('Reports:',out)
