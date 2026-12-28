import pandas as pd

BASIC = ['autotrac', 'control_secciones']
ELITE = ['autotrac', 'control_secciones', 'autopath', 'turn_automation', 'pulsacion']

def promedio_disponible(df, columnas):
    valores = pd.DataFrame(index=df.index)
    for c in columnas:
        valores[c] = pd.to_numeric(df[c], errors='coerce').clip(0,100) if c in df else float('nan')
    return valores.mean(axis=1, skipna=True)

def clasificar(score, categoria):
    if pd.isna(score): return 'SIN DATOS'
    if categoria == 'BASIC':
        return 'NO REQUIERE INTERVENCIÓN' if score > 70 else ('INTERVENCIÓN MODERADA' if score >= 55 else 'INTERVENCIÓN NECESARIA')
    return 'NO REQUIERE INTERVENCIÓN' if score > 40 else ('INTERVENCIÓN MODERADA' if score >= 30 else 'INTERVENCIÓN NECESARIA')

def calcular_scores(df):
    d=df.copy()
    d['score_basic']=promedio_disponible(d,BASIC)
    d['score_elite']=promedio_disponible(d,ELITE + ['ocio_controlable'])
    d['necesidad_intervencion']=[clasificar(row['score_basic'] if str(row.get('categoria','')).upper()=='BASIC' else row['score_elite'],str(row.get('categoria','')).upper()) for _,row in d.iterrows()]
    return d
