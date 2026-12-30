from pathlib import Path
import pandas as pd
import plotly.express as px
import streamlit as st

CARTELLA_PROGETTO = Path(__file__).resolve().parent
CARTELLA_DATI = CARTELLA_PROGETTO / "DATI_PUBBLICAZIONE"

FILE_DATI = CARTELLA_DATI / "DATI_METEO.parquet"
FILE_PIXEL = CARTELLA_DATI / "PIXEL.parquet"
FILE_GRIGLIA = CARTELLA_DATI / "GRIGLIA.parquet"
FILE_INVENTARIO = CARTELLA_DATI / "INVENTARIO.parquet"

st.set_page_config(
    page_title="Control Room - Meteo ICON-IT",
    page_icon="🌦️",
    layout="wide"
)

st.title("🌦️ CONTROL ROOM — MONITORAGGIO METEO ICON-IT")
st.caption("Consultazione delle previsioni meteorologiche sui punti di interesse")

file_mancanti = [
    p.name for p in (FILE_DATI, FILE_PIXEL, FILE_GRIGLIA)
    if not p.exists()
]
if file_mancanti:
    st.error(
        "Non trovo questi file nella cartella DATI_PUBBLICAZIONE: "
        + ", ".join(file_mancanti)
    )
    st.stop()


@st.cache_data(show_spinner="Caricamento dei dati meteorologici...")
def carica(percorso_dati, percorso_pixel, percorso_griglia, percorso_inventario):
    dati = pd.read_parquet(percorso_dati)
    pixel = pd.read_parquet(percorso_pixel)
    griglia = pd.read_parquet(percorso_griglia)

    if Path(percorso_inventario).exists():
        inventario = pd.read_parquet(percorso_inventario)
    else:
        colonne_strutturali = {
            "LOCALITA", "localita", "ID_PIXEL", "pixel_id",
            "RUN", "STEP_ORE", "DATA_VALIDITA"
        }
        variabili = [c for c in dati.columns if c not in colonne_strutturali]
        inventario = pd.DataFrame({
            "VARIABILE": variabili,
            "DESCRIZIONE": variabili,
            "UNITA": ["" for _ in variabili]
        })

    pixel = pixel.merge(
        griglia[["IDPIXEL", "LATITUDE", "LONGITUDE"]].rename(
            columns={"IDPIXEL": "ID_PIXEL"}
        ),
        on="ID_PIXEL",
        how="left"
    )

    dati["RUN"] = pd.to_datetime(dati["RUN"], errors="coerce")
    dati["DATA_VALIDITA"] = pd.to_datetime(
        dati["DATA_VALIDITA"], errors="coerce"
    )
    dati["pixel_id"] = pd.to_numeric(dati["pixel_id"], errors="coerce")
    pixel["ID_PIXEL"] = pd.to_numeric(pixel["ID_PIXEL"], errors="coerce")

    return dati, pixel, inventario


try:
    dati, pixel, inventario = carica(
        str(FILE_DATI),
        str(FILE_PIXEL),
        str(FILE_GRIGLIA),
        str(FILE_INVENTARIO)
    )
except Exception as errore:
    st.error(f"Errore durante il caricamento dei dati: {errore}")
    st.stop()

st.sidebar.success("Dati caricati")

runs = sorted(dati["RUN"].dropna().unique(), reverse=True)
if not runs:
    st.error("Nessun run disponibile nei dati.")
    st.stop()

run_scelto = st.sidebar.selectbox(
    "Run previsionale",
    runs,
    format_func=lambda x: pd.Timestamp(x).strftime("%d/%m/%Y %H:%M")
)

pixel = pixel.dropna(subset=["ID_PIXEL"]).copy()
pixel["ID_PIXEL"] = pixel["ID_PIXEL"].astype(int)
pixel = pixel.sort_values("LOCALITA")

etichette = {
    int(r.ID_PIXEL): (
        f"{str(r.LOCALITA)[:90]} (pixel {int(r.ID_PIXEL)})"
    )
    for r in pixel.itertuples()
}
ids = pixel["ID_PIXEL"].drop_duplicates().tolist()

pixel_scelto = st.sidebar.selectbox(
    "Punto di interesse / pixel",
    ids,
    format_func=lambda x: etichette.get(x, str(x))
)

dati_run = dati[dati["RUN"] == pd.Timestamp(run_scelto)]
dati_punto = dati_run[
    dati_run["pixel_id"] == pixel_scelto
].sort_values("DATA_VALIDITA")

if dati_punto.empty:
    st.warning("Nessun dato per la selezione effettuata.")
    st.stop()

st.header("Quadro generale")
c1, c2, c3, c4 = st.columns(4)
c1.metric(
    "Run selezionato",
    pd.Timestamp(run_scelto).strftime("%d/%m/%Y %H:%M")
)
c2.metric("Punti/pixel monitorati", f"{len(pixel):,}".replace(",", "."))
c3.metric("Step disponibili", int(dati_punto["STEP_ORE"].nunique()))

ultima = dati_punto["DATA_VALIDITA"].max()
c4.metric(
    "Ultima validità",
    ultima.strftime("%d/%m/%Y %H:%M") if pd.notna(ultima) else "N/D"
)

riga = pixel[pixel["ID_PIXEL"] == pixel_scelto].iloc[0]
st.subheader("Punto selezionato")
st.write(
    f"**Località associate:** {riga['LOCALITA']}  \n"
    f"**ID pixel:** {pixel_scelto}"
)

st.header("Andamento previsionale")
variabili = [
    v for v in inventario["VARIABILE"].dropna().astype(str)
    if v in dati_punto.columns
]

if variabili:
    indice = variabili.index("t2m") if "t2m" in variabili else 0
    variabile = st.selectbox(
        "Parametro meteorologico",
        variabili,
        index=indice
    )

    info = inventario[inventario["VARIABILE"] == variabile]
    unita = (
        str(info.iloc[0]["UNITA"])
        if not info.empty and "UNITA" in info.columns
        and pd.notna(info.iloc[0]["UNITA"])
        else ""
    )
    descrizione = (
        str(info.iloc[0]["DESCRIZIONE"])
        if not info.empty and "DESCRIZIONE" in info.columns
        and pd.notna(info.iloc[0]["DESCRIZIONE"])
        else variabile
    )

    grafico = dati_punto[["DATA_VALIDITA", variabile]].copy()
    grafico[variabile] = pd.to_numeric(grafico[variabile], errors="coerce")
    grafico = grafico.dropna(subset=[variabile])

    st.caption(
        f"{descrizione} | Unità originale: "
        f"{unita or 'non specificata'}. Nessuna conversione applicata."
    )

    if grafico.empty:
        st.info("Nessun valore disponibile per il parametro selezionato.")
    else:
        fig = px.line(
            grafico,
            x="DATA_VALIDITA",
            y=variabile,
            markers=True,
            labels={
                "DATA_VALIDITA": "Data e ora di validità",
                variabile: f"{variabile} ({unita})" if unita else variabile
            }
        )
        fig.update_layout(
            hovermode="x unified",
            margin=dict(l=20, r=20, t=30, b=20)
        )
        st.plotly_chart(fig, use_container_width=True)
else:
    st.info("Nessuna variabile meteorologica disponibile.")

with st.expander("Tabella completa del punto selezionato"):
    st.dataframe(dati_punto, use_container_width=True, hide_index=True)

st.header("Mappa dei punti di interesse")
mappa = pixel.dropna(subset=["LATITUDE", "LONGITUDE"])

if mappa.empty:
    st.warning("Coordinate geografiche non disponibili.")
else:
    fig_mappa = px.scatter_map(
        mappa,
        lat="LATITUDE",
        lon="LONGITUDE",
        hover_name="LOCALITA",
        hover_data={
            "ID_PIXEL": True,
            "LATITUDE": False,
            "LONGITUDE": False
        },
        zoom=6,
        height=560
    )
    fig_mappa.update_layout(
        map_style="open-street-map",
        margin=dict(l=0, r=0, t=0, b=0)
    )
    st.plotly_chart(fig_mappa, use_container_width=True)

with st.expander("Inventario dei parametri meteorologici"):
    st.dataframe(inventario, use_container_width=True, hide_index=True)

st.caption(
    "Fonte: archivio previsionale ICON-IT. "
    "Valori mostrati nelle unità originali del GRIB2."
)
