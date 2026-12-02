import argparse
from pathlib import Path
from search_engine import DB,connect
p=argparse.ArgumentParser(); p.add_argument('--database',default=str(DB)); p.add_argument('--output',default='output/audit'); a=p.parse_args(); out=Path(a.output); out.mkdir(parents=True,exist_ok=True)
with connect(a.database) as c:
    queries={'unmatched_bts':'SELECT b.* EXCLUDE(geom),m.matched_levels FROM bts_sites b JOIN mapping_coverage m USING(record_id) WHERE m.matched_levels<4','duplicate_site_codes':'SELECT operator_key,"SITE CODE",count(*) AS records FROM bts_sites GROUP BY 1,2 HAVING count(*)>1','operator_counts':'SELECT operator_key,count(*) AS records,count(DISTINCT "SITE CODE") AS unique_codes FROM bts_sites GROUP BY 1','mapping_coverage':'SELECT matched_levels,count(*) AS records FROM mapping_coverage GROUP BY 1','rejected':'SELECT * FROM bts_rejected','import_history':'SELECT * FROM import_history'}
    for name,q in queries.items():
        df=c.execute(q).df(); df.to_csv(out/(name+'.csv'),index=False); print(name,len(df))
