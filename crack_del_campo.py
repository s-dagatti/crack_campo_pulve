import io, base64, re, time
from datetime import datetime
from pathlib import Path
import pandas as pd
import streamlit as st
import requests
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from utils.data_loader import cargar_datos, normalizar_encabezados, COLUMN_MAPPING_CLIENTES
from utils.metrics import BASIC, ELITE, calcular_scores, clasificar
from utils.github_clientes import cargar_clientes_github, guardar_clientes_github, normalizar_numero_serie_valor

st.set_page_config(page_title='Crack del Campo | Pulverizadoras',page_icon='🌱',layout='wide')
REGISTRO_REPO='suyai-d/reportes-seguridad-db'
def github_log(method,archivo,payload=None):
    token=st.secrets.get('GITHUB_TOKEN','')
    if not token:raise RuntimeError('Falta GITHUB_TOKEN en Streamlit secrets')
    r=requests.request(method,f'https://api.github.com/repos/{REGISTRO_REPO}/contents/{archivo}',headers={'Authorization':f'Bearer {token}','Accept':'application/vnd.github+json'},params={'ref':'main'} if method=='GET' else None,json=payload,timeout=20)
    r.raise_for_status();return r.json()
def leer_log(archivo):
    d=github_log('GET',archivo);return pd.read_csv(io.StringIO(base64.b64decode(d['content']).decode('utf-8-sig')),dtype=str,keep_default_na=False),d['sha']
def registrar(accion,cliente=''):
    usuario=st.session_state.get('pulv_usuario','')
    if not usuario:return
    fila={'fecha_hora':datetime.now().strftime('%Y-%m-%d %H:%M:%S'),'usuario':usuario,'accion':accion,'cliente':cliente or 'No especificado'}
    for intento in range(3):
        df,sha=leer_log('registro_actividad.csv')
        for c in fila:
            if c not in df:raise ValueError('Falta columna '+c)
        df=pd.concat([df,pd.DataFrame([fila])],ignore_index=True)
        payload={'message':f'Log crack del campo - pulverizadoras: {accion}','content':base64.b64encode(df.to_csv(index=False).encode()).decode(),'sha':sha,'branch':'main'}
        try:github_log('PUT','registro_actividad.csv',payload);return
        except requests.HTTPError as e:
            if e.response.status_code!=409 or intento==2:raise
            time.sleep(.4*(intento+1))
def registrar_descarga(cliente):
    try:registrar('Exportó crack del campo - pulverizadoras a PDF',cliente);st.session_state['log_msg']='Exportación registrada.'
    except Exception as e:st.session_state['log_msg']=f'No se pudo registrar la exportación: {e}'
if not st.session_state.get('pulv_autenticado'):
    st.title('Crack del Campo | Pulverizadoras')
    with st.form('acceso'):
        legajo=st.text_input('Legajo X',placeholder='X000000').strip().upper()
        entrar=st.form_submit_button('Ingresar',type='primary')
    if entrar:
        try:
            permitidos,_=leer_log('usuarios_permitidos.csv')
            if re.fullmatch(r'X[0-9]+',legajo) and legajo in set(permitidos['usuarios'].str.strip().str.upper()):
                st.session_state['pulv_autenticado']=True;st.session_state['pulv_usuario']=legajo
                try:registrar('Ingreso a crack del campo - pulverizadoras')
                except Exception as e:st.warning(f'Acceso autorizado, sin registro de ingreso: {e}')
                st.rerun()
            else:st.error('Legajo no autorizado.')
        except Exception as e:st.error(f'No se pudo validar el acceso: {e}')
    st.stop()
st.sidebar.caption('Usuario: '+st.session_state['pulv_usuario'])
if st.session_state.get('log_msg'):st.info(st.session_state.pop('log_msg'))
st.title('Crack del Campo | Pulverizadoras')
st.caption('Seguimiento de adopción tecnológica | Basic y Elite')
# Carga directa de datos
# Temporalmente sin caché para verificar las fuentes

try:
    df = cargar_datos()

except Exception as e:
    st.error(
        "No se pudieron cargar los datos del tablero."
    )

    with st.expander("Detalle técnico"):
        st.exception(e)

    st.stop()
except Exception as e:
    st.error('No se pudieron cargar los datos. Revisá la configuración de GitHub y la fuente tecnológica.')
    with st.expander('Detalle técnico'):st.exception(e)
    st.stop()
# La población del desafío es exclusivamente la base de inscriptos de GitHub.
# Nunca contamos todas las máquinas del histórico de Operations Center.
try:
    inscriptos_raw, _, _ = cargar_clientes_github()
    inscriptos = normalizar_encabezados(inscriptos_raw, COLUMN_MAPPING_CLIENTES)
    series_inscriptas = set(inscriptos['numero_serie'].dropna().map(normalizar_numero_serie_valor))
    series_inscriptas.discard('')
except Exception as exc:
    st.error(f'No se pudo validar la base de participantes: {exc}')
    st.stop()

def fecha_segura(col):
    # Conservar fechas ya convertidas por data_loader.
    if pd.api.types.is_datetime64_any_dtype(col):
        return col.dt.normalize()
    # Soporta fechas con hora de Operations Center y fechas ISO.
    texto = col.astype('string').str.strip()
    ddmmyyyy = texto.str.extract(r'^(\d{1,2}/\d{1,2}/\d{4})', expand=False)
    fecha_local = pd.to_datetime(ddmmyyyy, format='%d/%m/%Y', errors='coerce')
    fecha_iso = pd.to_datetime(texto.where(ddmmyyyy.isna()), errors='coerce', format='mixed')
    return fecha_local.fillna(fecha_iso).dt.normalize()

for c in ('fecha_inicio','fecha_fin'):
    df[c] = fecha_segura(df[c])
df['numero_serie'] = df['numero_serie'].map(normalizar_numero_serie_valor)
maquinas_historico = df['numero_serie'].nunique()
min_historico = df['fecha_inicio'].min()
max_historico = df['fecha_fin'].max()
df = df[df['numero_serie'].isin(series_inscriptas)].copy()
# Mantener los participantes aun si no tienen datos de tecnología.
if df.empty:
    st.error('No hubo coincidencias entre los números de serie de participantes y el histórico.')
    st.stop()

def consolidar(d):
    if d.empty:return d.copy()
    cols=list(dict.fromkeys(BASIC+ELITE+['ocio_controlable']))
    orden=d.sort_values('fecha_fin',ascending=False,na_position='last')
    desc=[c for c in ['categoria','organizacion','org_id','sucursal','cliente','operario','telefono_operario','telefono_cliente','pais','provincia','ciudad','maquina','modelo','tipo'] if c in d]
    agg={c:'mean' for c in cols if c in d};agg.update({c:'first' for c in desc});agg.update({'fecha_inicio':'min','fecha_fin':'max'})
    out=orden.groupby('numero_serie',as_index=False,dropna=False).agg(agg)
    return calcular_scores(out)
def fmt(x):return 'Sin datos' if pd.isna(x) else f'{x:.1f}%'
def scorefmt(x):return 'Sin datos' if pd.isna(x) else f'{x:.1f}'
def evolucion(d,cols):
    if d.empty:return pd.DataFrame()
    return d.dropna(subset=['fecha_fin']).groupby('fecha_fin')[cols].mean().sort_index()
minf=min_historico;maxf=max_historico
st.sidebar.header('Filtros')
suc=st.sidebar.selectbox('Sucursal',['Todas']+sorted(x for x in df.sucursal.fillna('').unique() if x and x!='N/A'))
orgs=sorted(x for x in (df[df.sucursal.eq(suc)] if suc!='Todas' else df).organizacion.fillna('').unique() if x)
org=st.sidebar.multiselect('Organización',orgs)
inter=st.sidebar.selectbox('Necesidad de intervención',['Todas','INTERVENCIÓN NECESARIA','INTERVENCIÓN MODERADA','NO REQUIERE INTERVENCIÓN','SIN DATOS'])
if pd.isna(minf) or pd.isna(maxf):

    st.error("No se pudieron determinar las fechas históricas.")

    st.subheader("Diagnóstico de fechas")

    st.write("Cantidad de registros:", len(df))

    st.write("Columnas disponibles:")
    st.write(df.columns.tolist())

    st.write("Tipo de dato de las fechas:")
    st.write(df[["fecha_inicio", "fecha_fin"]].dtypes)

    st.write("Fechas válidas:")
    st.write({
        "fecha_inicio": int(df["fecha_inicio"].notna().sum()),
        "fecha_fin": int(df["fecha_fin"].notna().sum())
    })

    st.write("Primeros registros:")
    st.dataframe(
        df[
            [
                "numero_serie",
                "fecha_inicio",
                "fecha_fin",
                "autotrac",
                "control_secciones"
            ]
        ].head(10)
    )

    st.stop()
periodo=st.sidebar.date_input('Período',value=(minf.date(),maxf.date()),min_value=minf.date(),max_value=maxf.date())
base=df.copy()
if suc!='Todas':base=base[base.sucursal.eq(suc)]
if org:base=base[base.organizacion.isin(org)]
if isinstance(periodo,(list,tuple)) and len(periodo)==2:base=base[(base.fecha_inicio<=pd.Timestamp(periodo[1]))&(base.fecha_fin>=pd.Timestamp(periodo[0]))]
periodo_df=consolidar(base)
if inter!='Todas':periodo_df=periodo_df[periodo_df.necesidad_intervencion.eq(inter)]
base=base[base.numero_serie.isin(periodo_df.numero_serie)]
st.sidebar.caption(f'{len(periodo_df)} máquinas seleccionadas')
with st.expander('Diagnóstico de datos y filtros'):
    st.write('Registros de máquinas y semanas cargados:', len(df))
    st.write('Máquinas distintas en histórico antes de filtrar:', maquinas_historico)
    st.write('Máquinas inscriptas en CSV:', len(series_inscriptas))
    st.write('Máquinas inscriptas presentes en histórico:', df['numero_serie'].nunique())
    st.write('Registros con AutoTrac:', df['autotrac'].notna().sum())
    st.write('Registros con control de secciones:', df['control_secciones'].notna().sum())
    st.write('Registros después de filtros:', len(base))
    st.write('Máquinas consolidadas:', len(periodo_df))
    st.write('Período de datos:', str(minf), 'a', str(maxf))
    st.write('Primeros registros:', df[['numero_serie','categoria','fecha_inicio','fecha_fin','autotrac','control_secciones']].head(8))

def informe_pdf(row,cat,serie_h,desde,hasta,recomendaciones,rank,total):
    from matplotlib.patches import FancyBboxPatch
    buffer=io.BytesIO();fig=plt.figure(figsize=(8.27,11.69),facecolor='white')
    def texto(x,y,s,size=9,color='#21392B',bold=False):fig.text(x,y,str(s),fontsize=size,color=color,fontweight='bold' if bold else 'normal',va='top')
    def caja(x,y,w,h,c):fig.add_artist(FancyBboxPatch((x,y),w,h,transform=fig.transFigure,boxstyle='round,pad=0.005,rounding_size=0.015',facecolor=c,linewidth=0))
    caja(.06,.90,.88,.075,'#14532D');texto(.09,.956,'CRACK DEL CAMPO | PULVERIZADORAS',15,'white',True);texto(.09,.926,'INFORME INDIVIDUAL | '+cat,9,'#D9F99D',True)
    caja(.06,.76,.88,.125,'#EDF7EF')
    for x,y,label,key in [(.08,.866,'Organización','organizacion'),(.53,.866,'Operario','operario'),(.08,.823,'Cliente','cliente'),(.53,.823,'Sucursal','sucursal')]:
        texto(x,y,label,7,'#166534',True);texto(x,y-.017,str(row.get(key,'') or 'Sin informar')[:38],9)
    texto(.08,.777,'Serie: '+str(row.get('numero_serie','')),8)
    texto(.53,.777,f'{desde:%d/%m/%Y} al {hasta:%d/%m/%Y}',8)
    clave='score_basic' if cat=='BASIC' else 'score_elite'
    caja(.06,.664,.88,.076,'#E0F3E6');texto(.08,.725,'SCORE '+cat,9,'#166534',True);texto(.08,.698,scorefmt(row.get(clave)),21,'#166534',True)
    texto(.54,.725,'POSICIÓN',9,'#166534',True);texto(.54,.699,f'{rank} / {total}' if rank else 'Sin posición',16,'#166534',True)
    cols=BASIC if cat=='BASIC' else ELITE+['ocio_controlable']
    nombres={'autotrac':'AutoTrac','control_secciones':'Control de secciones','autopath':'AutoPath','turn_automation':'Automatización de maniobras','pulsacion':'Pulsación','ocio_controlable':'Control de motivos ociosos'}
    texto(.07,.635,'INDICADORES DEL PERÍODO',11,'#166534',True)
    for i,c in enumerate(cols):
        # Indicadores compactos en Elite para separar el gráfico de las recomendaciones.
        yy = .608 - i * (.025 if cat == 'ELITE' else .029)
        letra = 8 if cat == 'ELITE' else 9
        texto(.09, yy, nombres[c], letra)
        texto(.64, yy, fmt(row.get(c)), letra, '#166534', True)

    # Gráfico elevado y leyenda situada dentro de un espacio reservado.
    # La última línea de recomendaciones comienza en y=.211.
    chart_y = .345 if cat == 'ELITE' else .365
    texto(.07, chart_y + .112, 'EVOLUCIÓN SEMANAL', 11, '#166534', True)
    ax = fig.add_axes([.12, chart_y, .77, .087])
    ev = evolucion(serie_h, cols)
    if not ev.empty and ev.notna().any().any():
        for c in cols:
            valores = ev[c].astype(float)
            if valores.notna().any():
                # Interpolación temporal SOLO entre semanas con datos.
                # No se extrapolan semanas anteriores o posteriores.
                interpolados = valores.interpolate(method='time', limit_area='inside')
                linea, = ax.plot(ev.index, interpolados, linewidth=1.25,
                                 label=nombres[c])
                # Los puntos representan únicamente mediciones reales.
                reales = valores.dropna()
                ax.scatter(reales.index, reales.values, s=8, zorder=3,
                           color=linea.get_color())
        ax.legend(fontsize=5.2, ncol=3, loc='upper center',
                  bbox_to_anchor=(.5, -.58), frameon=False,
                  columnspacing=.7, handlelength=1.2)
    else:
        ax.text(.5, .5, 'Sin datos semanales', ha='center', va='center', transform=ax.transAxes)
    ax.set_ylim(0, 100)
    ax.grid(alpha=.2)
    ax.tick_params(axis='both', labelsize=6)
    ax.tick_params(axis='x', labelrotation=20)
    texto(.07,.235,'RECOMENDACIONES',11,'#166534',True)
    import textwrap
    y=.211
    for i,rec in enumerate(recomendaciones[:4],1):
        for line in textwrap.wrap(f'{i}. {rec}',width=100):
            if y<.08:break
            texto(.09,y,line,8);y-=.016
        y-=.009
    for nombre,x in [('isg.png',.07),('john-deere-logo.png',.77)]:
        p=Path(__file__).resolve().parent/nombre
        if p.exists():
            axl=fig.add_axes([x,.018,.16,.045]);axl.imshow(plt.imread(p));axl.axis('off');axl.set_aspect('equal')
    texto(.38,.042,'Crack del Campo',8,'#166534',True)
    with PdfPages(buffer) as pdf:pdf.savefig(fig)
    plt.close(fig);return buffer.getvalue()

tab1,tab2,tab3=st.tabs(['Tablero General','Generación Informe','Datos Clientes'])
with tab1:
    t1,t2=st.tabs(['Basic','Elite'])
    for tab,cat in [(t1,'BASIC'),(t2,'ELITE')]:
        with tab:
            d=periodo_df[periodo_df.categoria.eq(cat)].copy();h=base[base.categoria.eq(cat)]
            clave='score_basic' if cat=='BASIC' else 'score_elite';cols=BASIC if cat=='BASIC' else ELITE+['ocio_controlable']
            st.subheader('Categoría '+cat.title())
            k=st.columns(4);k[0].metric('Participantes',len(d));k[1].metric('Clientes',d.organizacion.nunique());k[2].metric('Score promedio',scorefmt(d[clave].mean()));k[3].metric('AutoTrac promedio',fmt(d.autotrac.mean()))
            st.subheader('Indicadores tecnológicos')
            st.dataframe(pd.DataFrame({'Indicador':cols,'Promedio (%)':[d[c].mean() for c in cols]}),hide_index=True,use_container_width=True)
            st.subheader('Evolución semanal')
            ev = evolucion(h, cols + [clave])
            if not ev.empty and ev.notna().any().any():
                st.line_chart(ev)
            else:
                st.info('Sin evolución disponible para los filtros seleccionados.')
            st.subheader('Ranking '+cat.title())
            ranking=d[d[clave].notna()].sort_values(clave,ascending=False).copy();ranking.insert(0,'Posición',range(1,len(ranking)+1))
            mostrar=['Posición','organizacion','operario','numero_serie','sucursal',clave]+cols+['necesidad_intervencion']
            st.dataframe(ranking[mostrar],hide_index=True,use_container_width=True)
            if d[clave].isna().any():st.caption(f'{d[clave].isna().sum()} máquinas sin score, excluidas del ranking.')
with tab2:
    st.subheader('Informe individual')
    rango=st.date_input('Fechas del informe',value=(minf.date(),maxf.date()) if pd.notna(minf) and pd.notna(maxf) else (),key='informe_periodo')
    if not isinstance(rango,(list,tuple)) or len(rango)!=2:st.info('Seleccioná dos fechas.')
    else:
        desde,hasta=map(pd.Timestamp,rango);hist=df[(df.fecha_inicio<=hasta)&(df.fecha_fin>=desde)].copy();todos=consolidar(hist)
        busq=st.text_input('Buscar por cliente, organización, operario o número de serie').strip()
        if busq:
            mask=pd.Series(False,index=todos.index)
            for c in ['cliente','organizacion','operario','numero_serie']:mask|=todos[c].fillna('').astype(str).str.contains(busq,case=False,regex=False)
            res=todos[mask]
            if res.empty:st.warning('No se encontraron coincidencias.')
            else:
                ix=st.selectbox('Seleccionar participante',res.index,format_func=lambda i:f"{res.loc[i,'organizacion']} | {res.loc[i,'operario']} | {res.loc[i,'numero_serie']}")
                row=res.loc[ix];cat=row['categoria'];clave='score_basic' if cat=='BASIC' else 'score_elite'
                # Posición global dentro de la categoría: sin filtro de sucursal,
                # organización ni necesidad de intervención. Incluye a todos los
                # participantes de esa categoría en el denominador.
                pobl = todos[todos.categoria.eq(cat)].sort_values(
                    [clave, 'numero_serie'], ascending=[False, True], na_position='last'
                ).reset_index(drop=True)
                posiciones = pobl.index[pobl.numero_serie.eq(row.numero_serie)].tolist()
                rank = (posiciones[0] + 1) if posiciones and pd.notna(row[clave]) else None
                serie_h=hist[hist.numero_serie.eq(row.numero_serie)]
                st.metric('Score '+cat,scorefmt(row[clave]));st.metric('Posición general',f'{rank} de {len(pobl)}' if rank else 'Sin posición')
                cols=BASIC if cat=='BASIC' else ELITE+['ocio_controlable']
                st.dataframe(pd.DataFrame({'Indicador':cols,'Promedio (%)':[row[c] for c in cols]}),hide_index=True)
                sugeridas=[f'Revisar la utilización de {c.replace("_"," ")} y definir una meta para el próximo período.' for c in cols if pd.notna(row[c]) and row[c]<70][:3]
                if not sugeridas:sugeridas=['Mantener el seguimiento semanal y verificar la continuidad de los registros.']
                rec=st.text_area('Recomendaciones editables (una por línea)',value='\n'.join(sugeridas),height=135,key=f'rec_{row.numero_serie}_{desde.date()}_{hasta.date()}')
                pdf=informe_pdf(row,cat,serie_h,desde,hasta,[s.strip() for s in rec.splitlines() if s.strip()],rank,len(pobl))
                st.download_button('📄 Descargar informe PDF',pdf,file_name=f'crack_pulverizadoras_{row.numero_serie}.pdf',mime='application/pdf',type='primary',on_click=registrar_descarga,args=(str(row.organizacion),))
        else:st.info('Ingresá un dato para buscar participantes.')
with tab3:
    st.subheader('Administración de participantes')
    st.caption('Los cambios se guardan en el CSV del repositorio configurado en Streamlit secrets.')
    try:
        raw,sha,sep=cargar_clientes_github();ed=normalizar_encabezados(raw,COLUMN_MAPPING_CLIENTES)
        for c in ['numero_serie','organizacion','org_id','sucursal','operario','cliente','telefono_operario','telefono_cliente','pais','provincia','ciudad','categoria','maquina','tipo']:
            if c not in ed:ed[c]=''
        ed=ed.fillna('')
        edit,add,delete=st.tabs(['Editar','Agregar','Eliminar'])
        with edit:
            buscar=st.text_input('Buscar máquina por serie, organización u operario')
            coincid=ed[ed[['numero_serie','organizacion','operario']].astype(str).apply(lambda s:s.str.contains(buscar,case=False,regex=False)).any(axis=1)] if buscar else ed.iloc[:0]
            if not coincid.empty:
                ix=st.selectbox('Máquina',coincid.index,format_func=lambda i:f"{ed.loc[i,'numero_serie']} | {ed.loc[i,'organizacion']}")
                with st.form('editar'):
                    cambios={c:st.text_input(c,value=str(ed.loc[ix,c])) for c in ['numero_serie','organizacion','org_id','sucursal','operario','cliente','telefono_operario','telefono_cliente','pais','provincia','ciudad','maquina']}
                    cambios['categoria']=st.selectbox('Categoría',['BASIC','ELITE'],index=1 if str(ed.loc[ix,'categoria']).upper()=='ELITE' else 0)
                    ok=st.form_submit_button('Guardar cambios')
                if ok:
                    nueva=normalizar_numero_serie_valor(cambios['numero_serie'])
                    if not nueva or nueva in set(ed.drop(index=ix).numero_serie.map(normalizar_numero_serie_valor)):st.error('Serie vacía o duplicada')
                    else:
                        cambios['numero_serie']=nueva
                        for c,v in cambios.items():ed.loc[ix,c]=v
                        guardar_clientes_github(ed,sha,sep,'Actualiza pulverizadora '+nueva);cargar.clear();st.success('Guardado');st.rerun()
        with add:
            with st.form('agregar'):
                nuevo={c:st.text_input(c) for c in ['numero_serie','organizacion','org_id','sucursal','operario','cliente','telefono_operario','telefono_cliente','pais','provincia','ciudad','maquina']}
                nuevo['categoria']=st.selectbox('Categoría',['BASIC','ELITE']);ok=st.form_submit_button('Agregar máquina')
            if ok:
                serie=normalizar_numero_serie_valor(nuevo['numero_serie'])
                if not serie or serie in set(ed.numero_serie.map(normalizar_numero_serie_valor)):st.error('Serie vacía o duplicada')
                else:
                    nuevo['numero_serie']=serie;nuevo['tipo']='Pulverizadora'
                    ed=pd.concat([ed,pd.DataFrame([nuevo])],ignore_index=True);guardar_clientes_github(ed,sha,sep,'Agrega pulverizadora '+serie);cargar.clear();st.success('Agregada');st.rerun()
        with delete:
            serie=st.selectbox('Serie a eliminar',ed.numero_serie.tolist())
            confirmar=st.checkbox('Confirmo que quiero eliminar esta inscripción')
            if st.button('Eliminar máquina',disabled=not confirmar):
                ed=ed[ed.numero_serie.ne(serie)];guardar_clientes_github(ed,sha,sep,'Elimina pulverizadora '+serie);cargar.clear();st.success('Eliminada');st.rerun()
    except Exception as e:
        st.error('No se pudo administrar la base de participantes.')
        with st.expander('Detalle técnico'):st.exception(e)
