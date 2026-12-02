import streamlit as st
import streamlit.components.v1 as components
from search_engine import DB,operators,search
from export_results import make_map,excel_bytes,MAP_VERSION,operator_style
import export_results
st.set_page_config(page_title='Bangladesh BTS GIS',layout='wide'); st.title('Bangladesh BTS GIS'); st.caption(MAP_VERSION)
with st.sidebar:
    db=st.text_input('Database',str(DB));
    try: ops=operators(db)
    except Exception as e: st.error(str(e)); st.stop()
    with st.form('search'):
        lat=st.number_input('Latitude',value=23.8103,format='%.8f'); lon=st.number_input('Longitude',value=90.4125,format='%.8f'); radius=st.number_input('Radius',min_value=0.001,value=2.0); unit=st.selectbox('Unit',['m','km','ft'],index=1); op=st.selectbox('Operator',['all']+ops,format_func=lambda x: 'ALL' if x=='all' else f'{operator_style(x)[0]} ({x})'); go=st.form_submit_button('Search')
    basemap=st.checkbox('Online OpenStreetMap basemap (sends map tile requests)',value=False)
    st.subheader('Map display')
    site_labels=st.checkbox('Show BTS Site Code labels',value=True,key='pin_v5_site_labels')
    admin_labels=st.checkbox('Show administrative area names',value=True,key='pin_v5_admin_labels')
    admin_levels=st.multiselect('Initially visible admin levels',[1,2,3,4],default=[3,4],key='pin_v5_admin_levels')
    cluster_markers=st.checkbox('Cluster nearby BTS pins',value=False,key='pin_v5_cluster')
    st.caption('Renderer: '+str(export_results.__file__))
    unknown=[str(o) for o in ops if operator_style(o)[0]=='?']
    if unknown: st.warning('Unrecognized operator values: '+', '.join(unknown))
if go:
    st.session_state.pop('result',None)
    try:
        with st.spinner('Searching database'): st.session_state.result=search(lat,lon,radius,unit,op,db)
    except Exception as e: st.error(str(e))
if 'result' in st.session_state:
    r=st.session_state.result; st.caption(f"Center {r['lat']}, {r['lon']} | Radius {r['radius_m']:g} m | Operator {r['operator']}"); a,b,c=st.columns(3); a.metric('BTS records',len(r['hits'])); b.metric('Admin areas',len(r['areas'])); c.metric('Nearest BTS (m)',f"{r['nearest'].iloc[0].DISTANCE_M:.2f}" if len(r['nearest']) else 'N/A')
    tabs=st.tabs(['Map','BTS','Center admin','Radius admin','Nearest BTS'])
    with tabs[0]:
        if len(r['hits'])>5000: st.warning('Map markers limited to nearest 5,000 records; exports contain all results.')
        m=make_map({**r,'hits':r['hits'].head(5000)},basemap,site_labels,admin_labels,admin_levels,cluster_markers); components.html(m.get_root().render(),height=650); st.download_button('Download HTML map',m.get_root().render(),'BTS_Map.html','text/html')
    for tab,key in zip(tabs[1:],['hits','center','areas','nearest']):
        with tab: st.dataframe(r[key],use_container_width=True)
    st.download_button('Download Excel',excel_bytes(r),'BTS_Results.xlsx'); st.download_button('Download CSV',r['hits'].to_csv(index=False),'BTS_Results.csv','text/csv')
else: st.info('Choose your search parameters and press Search.')
