import os, re, unicodedata
from pathlib import Path
import pandas as pd
from utils.github_clientes import cargar_clientes_github
from utils.metrics import calcular_scores, BASIC, ELITE
BASE=Path(__file__).resolve().parent.parent
USO_URL='https://raw.githubusercontent.com/s-dagatti/uso-tec-v2/main/datos_consolidados_conci.csv'
COLUMN_MAPPING_CLIENTES={'numero_de_serie':'numero_serie','numero_de_serie_de_la_maquina':'numero_serie','identificador_de_organizacion':'org_id'}
MAP_TEC={'numero_de_serie_de_la_maquina':'numero_serie','identificador_de_organizacion':'org_id','fecha_de_inicio':'fecha_inicio','fecha_de_terminacion':'fecha_fin','autotractm_activo':'autotrac','autotrac_activo':'autotrac','autopathtm_activo':'autopath','autopath_activo':'autopath','automatizacion_de_maniobras_autotractm_activo':'turn_automation','automatizacion_de_maniobras_autotrac_activo':'turn_automation','pulsacion_activo':'pulsacion','tiempo_de_control_de_secciones_activo':'control_secciones'}
MAP_OCIO={'numero_de_serie_de_la_maquina':'numero_serie','fecha_de_inicio':'fecha_inicio','fecha_de_terminacion':'fecha_fin','cancelada_periodo':'cancelada','sin_definir_periodo':'sin_definir','ignorada_periodo':'ignorada'}
def norm(s):
    s=''.join(c for c in unicodedata.normalize('NFKD',str(s)) if not unicodedata.combining(c)).lower()
    return re.sub('_+','_',re.sub('[^a-z0-9]+','_',s)).strip('_')
def normalizar_encabezados(df,mapping):
    d=df.copy();d.columns=[mapping.get(norm(c),norm(c)) for c in d.columns];return d
def serial(s):return re.sub('[^A-Z0-9]','',str(s).strip().upper())
def fechas(df):
    df = df.copy()

    for columna in ["fecha_inicio", "fecha_fin"]:
        if columna not in df.columns:
            continue

        valores = df[columna].astype("string").str.strip()

        # Extraer fechas de Operations Center: DD/MM/AAAA
        fechas_locales = valores.str.extract(
            r"^(\d{1,2}/\d{1,2}/\d{4})",
            expand=False
        )

        fechas_convertidas = pd.to_datetime(
            fechas_locales,
            format="%d/%m/%Y",
            errors="coerce"
        )

        # Admitir también fechas ISO ya normalizadas
        fechas_iso = pd.to_datetime(
            valores.where(fechas_locales.isna()),
            format="mixed",
            errors="coerce"
        )

        df[columna] = (
            fechas_convertidas
            .fillna(fechas_iso)
            .dt.normalize()
        )

    return df
def num(s):
    return pd.to_numeric(s.astype('string').str.replace('%','',regex=False).str.replace(',','.',regex=False).str.strip(),errors='coerce').clip(0,100)
def cargar_datos():
    try:
        clientes,_,_=cargar_clientes_github()
    except Exception:
        if os.getenv('CLIENTES_LOCAL')=='1': clientes=pd.read_csv(BASE/'data/base_de_clientes.csv',sep=';',dtype=str,keep_default_na=False)
        else:raise
    clientes=normalizar_encabezados(clientes,COLUMN_MAPPING_CLIENTES)
    if 'numero_serie' not in clientes:raise ValueError('Falta numero_serie en participantes')
    clientes['numero_serie']=clientes['numero_serie'].map(serial)
    clientes=clientes[clientes.numero_serie.ne('')].drop_duplicates('numero_serie')
    clientes['categoria']=clientes['categoria'].fillna('').str.strip().str.upper()
    fuente=os.getenv('USO_TEC_CSV',USO_URL)
    tec=pd.read_csv(fuente,sep=',',encoding='utf-8-sig',low_memory=False,dtype=str)
    tec=normalizar_encabezados(tec,MAP_TEC)
    tec=tec[tec['tipo'].fillna('').str.strip().str.casefold().eq('pulverizadora')].copy()
    for c in ['numero_serie','fecha_inicio','fecha_fin']+BASIC+ELITE:
        if c not in tec:tec[c]=pd.NA
    tec['numero_serie']=tec.numero_serie.map(serial);tec=fechas(tec)
    for c in set(BASIC+ELITE):tec[c]=num(tec[c])
    tec=tec.groupby(['numero_serie','fecha_inicio','fecha_fin'],dropna=False,as_index=False)[list(dict.fromkeys(BASIC+ELITE))].mean()
    oc=pd.read_csv(BASE/'data/motivos_ociosos.csv',sep=';',encoding='latin1',dtype=str)
    oc=normalizar_encabezados(oc,MAP_OCIO)
    for c in ('numero_serie','fecha_inicio','fecha_fin','cancelada','sin_definir','ignorada'):
        if c not in oc:oc[c]=pd.NA
    oc['numero_serie']=oc.numero_serie.map(serial);oc=fechas(oc)
    # Motivos ociosos vienen expresados en horas, NO porcentajes.
    for c in ('cancelada','sin_definir','ignorada'):
        oc[c]=pd.to_numeric(oc[c].astype('string').str.replace(',','.',regex=False),errors='coerce')
    oc=oc.groupby(['numero_serie','fecha_inicio','fecha_fin'],dropna=False,as_index=False)[['cancelada','sin_definir','ignorada']].sum(min_count=1)
    total=oc[['cancelada','sin_definir','ignorada']].sum(axis=1,min_count=1)
    oc['ocio_controlable']=(oc['cancelada']/total*100).where(total.gt(0)).clip(0,100)
    d=clientes.merge(tec,on='numero_serie',how='left')
    d=d.merge(oc[['numero_serie','fecha_inicio','fecha_fin','ocio_controlable']],on=['numero_serie','fecha_inicio','fecha_fin'],how='left',validate='many_to_one')
    for c in ['organizacion','sucursal','operario','cliente','maquina','modelo','tipo','org_id']:
        if c not in d:d[c]=''
    return calcular_scores(d)
