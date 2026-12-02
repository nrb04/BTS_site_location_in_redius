import io,json,html,re
from pathlib import Path
import pandas as pd
import folium
from folium.plugins import MarkerCluster

def summary(r):
    return pd.DataFrame([{'latitude':r['lat'],'longitude':r['lon'],'radius_m':r['radius_m'],'operator':r['operator'],'total_records':len(r['hits'])}])

def excel_bytes(r):
    buf=io.BytesIO()
    with pd.ExcelWriter(buf,engine='openpyxl') as w:
        for name,df in [('Summary',summary(r)),('Operator_Counts',r['hits'].groupby('OPERATOR',dropna=False).size().reset_index(name='records')),('BTS_Results',r['hits']),('Center_Admin',r['center']),('Radius_Admin',r['areas']),('Nearest_BTS',r['nearest'])]:
            # Avoid treating source strings as spreadsheet formulas.
            safe=df.copy()
            for c in safe.select_dtypes(include=['object','string']).columns:
                safe[c]=safe[c].map(lambda v: "'"+v if isinstance(v,str) and v.startswith(('=','+','-','@')) else v)
            safe.to_excel(w,sheet_name=name,index=False)
    return buf.getvalue()

OPERATOR_STYLES = {
    'ro': ('ROBI', '#dc2626'), 'bg': ('BL', '#f97316'), 'te': ('TT', '#16a34a'),
    'gp': ('GP', '#2563eb'), 'grameenphone': ('GP', '#2563eb'),
    'robi': ('ROBI', '#dc2626'), 'bl': ('BL', '#f97316'),
    'banglalink': ('BL', '#f97316'), 'tt': ('TT', '#16a34a'),
    'teletalk': ('TT', '#16a34a'),
}

def operator_style(op):
    key = re.sub(r'[^a-z0-9]', '', str(op).casefold())
    aliases = {'grameenphoneltd':'gp','grameenphoneplc':'gp','gpltd':'gp','gpplc':'gp','robiaxiata':'robi','robiaxiataltd':'robi','robiaxiataplc':'robi','rb':'robi','airtel':'robi','banglalinkdigitalcommunications':'bl','banglalinkdigitalcommunicationsltd':'bl','banglalinkdigitalcommunicationslimited':'bl','banglalinkltd':'bl','teletalkbangladesh':'tt','teletalkbangladeshltd':'tt','teletalkbangladeshlimited':'tt','teletalkltd':'tt'}
    key = aliases.get(key,key)
    return OPERATOR_STYLES.get(key, ('?', '#64748b'))

def pin_icon(op):
    label, color = operator_style(op)
    label = {'GP':'G', 'ROBI':'R', 'BL':'B', 'TT':'T'}.get(label, '?')
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="18" height="24" viewBox="0 0 18 24">
    <path d="M9 23 C6 18 1 13 1 9 A8 8 0 1 1 17 9 C17 13 12 18 9 23Z" fill="{color}" stroke="white" stroke-width="0.8"/>
    <text x="9" y="12" text-anchor="middle" font-family="Arial,sans-serif" font-size="10" font-weight="bold" fill="white">{html.escape(label)}</text></svg>'''
    return folium.DivIcon(html=svg, icon_size=(18,24), icon_anchor=(9,23), class_name='operator-pin')

MAP_VERSION = 'Operator Pins v5'

def make_map(r, basemap=False, site_labels=True, admin_labels=True, admin_levels=(3,4), cluster_markers=False):
    from shapely.geometry import shape
    from folium.plugins import Fullscreen
    m=folium.Map(location=[r['lat'],r['lon']],zoom_start=15,tiles='OpenStreetMap' if basemap else None)
    m.get_root().header.add_child(folium.Element('''<style>
    .operator-pin { background:transparent !important; border:0 !important; }
    .operator-pin svg { display:block; overflow:visible; }
    .site-code-label { background:rgba(255,255,255,.92); border:0; border-radius:3px; box-shadow:none; font-size:10px; font-weight:bold; color:#172033; padding:1px 2px; }
    .site-code-label:before { display:none; }
    .admin-area-label { background:transparent; border:none; box-shadow:none; pointer-events:none; }
    </style>'''))
    folium.Marker([r['lat'],r['lon']],tooltip='Search center',icon=folium.DivIcon(html='<svg width="30" height="40" viewBox="0 0 30 40"><path d="M15 39 Q0 20 0 15 A15 15 0 0 1 30 15 Q30 20 15 39Z" fill="#222" stroke="white"/><circle cx="15" cy="15" r="5" fill="white"/></svg>',icon_size=(30,40),icon_anchor=(15,39),class_name='operator-pin')).add_to(m)
    folium.GeoJson(r['circle'],name='Search radius',style_function=lambda _: {'color':'#2563eb','fillOpacity':0.08}).add_to(m)
    circle_shape=shape(r['circle'])
    admin_colors={1:'#7c3aed',2:'#2563eb',3:'#0f766e',4:'#64748b'}
    for level in range(1,5):
        f=[x for x in r['boundaries']['features'] if x['properties']['level']==level]
        if not f: continue
        color=admin_colors[level]
        group=folium.FeatureGroup(name=f'Admin {level} boundaries',show=level in admin_levels).add_to(m)
        folium.GeoJson({'type':'FeatureCollection','features':f},style_function=lambda _,c=color: {'color':c,'weight':2,'fillOpacity':0.025},tooltip=folium.GeoJsonTooltip(fields=['name','pcode'])).add_to(group)
        labels=folium.FeatureGroup(name=f'Admin {level} names',show=admin_labels and level in admin_levels).add_to(m)
        for feature in f:
            geom=shape(feature['geometry'])
            if not geom.is_valid:
                from shapely.validation import make_valid
                geom=make_valid(geom)
            clipped=geom.intersection(circle_shape)
            if clipped.is_empty: continue
            point=clipped.representative_point()
            name=html.escape(str(feature['properties'].get('name') or ''))
            if not name: continue
            label=f'<div style="transform:translate(-50%,-50%);width:max-content;max-width:220px;text-align:center;font:bold {15-level}px Arial;color:{color};text-shadow:1px 1px white,-1px -1px white,1px -1px white,-1px 1px white;background:rgba(255,255,255,.65);padding:2px 4px;border-radius:3px">{name}</div>'
            folium.Marker([point.y,point.x],icon=folium.DivIcon(html=label,icon_size=(0,0),icon_anchor=(0,0),class_name='admin-area-label'),interactive=False,keyboard=False,z_index_offset=-1000).add_to(labels)
    # Separate operator layers, with optional clustering for dense searches.
    for op,df in r['hits'].groupby('operator_key',dropna=False):
        label,_=operator_style(op)
        group=folium.FeatureGroup(name='BTS '+html.escape(label)+' ('+str(len(df))+')').add_to(m)
        target=MarkerCluster().add_to(group) if cluster_markers else group
        for _,s in df.iterrows():
            popup='<br>'.join(f'{html.escape(str(k))}: {html.escape(str(s.get(k,"")))}' for k in ['OPERATOR','SITE CODE','ADDRESS','DISTANCE_M','BGD_ADMIN1','BGD_ADMIN2','BGD_ADMIN3','BGD_ADMIN4'])
            marker=folium.Marker([s.latitude_num,s.longitude_num],popup=folium.Popup(popup,max_width=400),icon=pin_icon(op)).add_to(target)
            folium.Tooltip(html.escape(str(s['SITE CODE'])),permanent=site_labels,direction='top',offset=(0,-23),class_name='site-code-label').add_to(marker)
    if not r['nearest'].empty:
        s=r['nearest'].iloc[0]
        # Avoid drawing a second pin over a matching BTS.
        if s.record_id not in set(r['hits']['record_id']):
            group=folium.FeatureGroup(name='Nearest BTS outside radius',show=True).add_to(m)
            marker=folium.Marker([s.latitude_num,s.longitude_num],icon=pin_icon(s.operator_key),popup=folium.Popup('Nearest BTS outside radius: '+html.escape(str(s['SITE CODE']))+f'<br>Distance: {s.DISTANCE_M:.2f} m')).add_to(group)
            folium.Tooltip(html.escape(str(s['SITE CODE'])),permanent=site_labels,direction='top',offset=(0,-23),class_name='site-code-label').add_to(marker)
    coords=r['circle']['coordinates'][0]
    m.fit_bounds([[min(y for x,y in coords),min(x for x,y in coords)],[max(y for x,y in coords),max(x for x,y in coords)]],max_zoom=19)
    legend='<div style="position:fixed;bottom:25px;left:15px;z-index:9999;background:white;color:#222;padding:10px 14px;border:1px solid #aaa;border-radius:5px;font:13px Arial"><b>Operator Pins v5</b><br>' + '<br>'.join(f'<span style="color:{c};font-weight:bold">&#9679;</span> {n}' for n,c in [ ('G – Grameenphone','#2563eb'),('R – Robi','#dc2626'),('B – Banglalink','#f97316'),('T – Teletalk','#16a34a')])+'</div>'
    m.get_root().html.add_child(folium.Element(legend))
    Fullscreen().add_to(m)
    folium.LayerControl(collapsed=False).add_to(m)
    return m

def export(r, folder, basemap=False):
    folder=Path(folder); folder.mkdir(parents=True,exist_ok=True)
    (folder/'BTS_Results.xlsx').write_bytes(excel_bytes(r)); r['hits'].to_csv(folder/'BTS_Results.csv',index=False)
    (folder/'Admin_Boundaries.geojson').write_text(json.dumps(r['boundaries'],ensure_ascii=False)); (folder/'Search_Circle.geojson').write_text(json.dumps({'type':'Feature','geometry':r['circle'],'properties':{}}))
    features=[]
    for _,s in r['hits'].iterrows():
        props=json.loads(s.to_json()); features.append({'type':'Feature','geometry':{'type':'Point','coordinates':[s.longitude_num,s.latitude_num]},'properties':props})
    (folder/'BTS_Points.geojson').write_text(json.dumps({'type':'FeatureCollection','features':features},ensure_ascii=False)); (folder/'Search_Summary.json').write_text(summary(r).to_json(orient='records'))
    make_map(r,basemap).save(str(folder/'BTS_Map.html'))
