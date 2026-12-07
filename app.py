"""Application Streamlit : besoins en eau des cultures sous scénario climatique."""
import io

import pandas as pd
import streamlit as st

import cwr
import geo

try:
    from streamlit_geolocation import streamlit_geolocation
except ImportError:  # le mode GPS est alors désactivé
    streamlit_geolocation = None

st.set_page_config(page_title="Besoins en eau des cultures", page_icon="💧",
                   layout="wide")

st.title("Besoins en eau des cultures")
st.caption("ETo FAO-56 Penman-Monteith, ETc, pluie efficace et irrigation, "
           "avec comparaison à un scénario climatique futur.")


# ---------- Position : état et callbacks ----------
for _k, _v in (("lat", -14.0), ("lon", 33.8), ("alt", 1100.0)):
    st.session_state.setdefault(_k, _v)


@st.cache_data(ttl=3600, show_spinner=False)
def search_cached(q):
    return geo.search_place(q)


def apply_position(la, lo, gps_alt=None):
    """Met à jour latitude, longitude et altitude (appelé par un bouton)."""
    a = geo.elevation(la, lo)
    src = "modèle de terrain"
    if a is None and gps_alt is not None:
        a, src = gps_alt, "capteur GPS"
    st.session_state["lat"], st.session_state["lon"] = float(la), float(lo)
    if a is not None:
        st.session_state["alt"] = float(round(a))
        st.session_state["geo_msg"] = f"Altitude obtenue : {a:.0f} m ({src})."
    else:
        st.session_state["geo_msg"] = ("Altitude non obtenue : saisissez-la "
                                       "manuellement.")


def fill_from_power():
    df = geo.power_climate(st.session_state["lat"], st.session_state["lon"])
    if df is None:
        st.session_state["power_msg"] = ("error", "NASA POWER indisponible : "
                                         "saisissez ou importez vos données.")
    else:
        st.session_state["clim"] = df
        st.session_state["power_msg"] = ("ok", "Climat rempli depuis NASA POWER "
                                         "(moyennes mensuelles).")


# ---------- Culture : préréglages ----------
def load_crop():
    c = cwr.CROPS[st.session_state["crop"]]
    for i, k in enumerate(("k1", "k2", "k3")):
        st.session_state[k] = c["kc"][i]
    for i, k in enumerate(("l1", "l2", "l3", "l4")):
        st.session_state[k] = c["stages"][i]


if "k1" not in st.session_state:
    st.session_state["crop"] = "Maïs"
    load_crop()

# ---------- Barre latérale ----------
with st.sidebar:
    st.header("Site")
    mode = st.radio("Position", ["Saisie manuelle", "Ma position (GPS)",
                                 "Rechercher un lieu"], label_visibility="collapsed")

    if mode == "Ma position (GPS)":
        if streamlit_geolocation is None:
            st.warning("Module streamlit-geolocation non installé.")
        else:
            st.caption("Cliquez sur l'icône, puis autorisez la localisation "
                       "dans le navigateur.")
            loc = streamlit_geolocation()
            if loc and loc.get("latitude") is not None:
                g_lat, g_lon = loc["latitude"], loc["longitude"]
                st.caption(f"Position détectée : {g_lat:.4f}, {g_lon:.4f} "
                           f"(précision ± {loc.get('accuracy') or 0:.0f} m)")
                st.button("Utiliser cette position", on_click=apply_position,
                          args=(g_lat, g_lon, loc.get("altitude")))
    elif mode == "Rechercher un lieu":
        q = st.text_input("Ville, village ou site", placeholder="ex. Lilongwe")
        places = search_cached(q) if q else []
        if q and not places:
            st.caption("Aucun résultat (ou service indisponible).")
        if places:
            i = st.selectbox("Résultats", range(len(places)),
                             format_func=lambda k: places[k]["label"])
            pl = places[i]
            st.button("Utiliser ce lieu", on_click=apply_position,
                      args=(pl["lat"], pl["lon"], pl["alt"]))

    if st.session_state.get("geo_msg"):
        st.info(st.session_state["geo_msg"])
    lat = st.number_input("Latitude (°, sud négatif)", -90.0, 90.0, key="lat",
                          step=0.01, format="%.4f")
    lon = st.number_input("Longitude (°)", -180.0, 180.0, key="lon",
                          step=0.01, format="%.4f")
    alt = st.number_input("Altitude (m)", -400.0, 6000.0, key="alt", step=10.0)
    st.caption("L'altitude GPS d'un téléphone est peu fiable : elle est "
               "remplacée par celle du modèle de terrain. Vous pouvez la corriger.")

    st.header("Culture")
    st.selectbox("Culture", list(cwr.CROPS), key="crop", on_change=load_crop)
    c1, c2, c3 = st.columns(3)
    k1 = c1.number_input("Kc ini", 0.0, 2.0, key="k1", step=0.05)
    k2 = c2.number_input("Kc mid", 0.0, 2.0, key="k2", step=0.05)
    k3 = c3.number_input("Kc fin", 0.0, 2.0, key="k3", step=0.05)
    l1 = st.number_input("Durée initiale (j)", 1, 200, key="l1")
    l2 = st.number_input("Durée développement (j)", 1, 200, key="l2")
    l3 = st.number_input("Durée mi-saison (j)", 1, 200, key="l3")
    l4 = st.number_input("Durée fin de saison (j)", 1, 200, key="l4")
    pm = st.selectbox("Mois de semis", range(12), index=10,
                      format_func=lambda i: cwr.MONTHS[i])
    pd_ = st.number_input("Jour de semis", 1, cwr.DAYS[pm], min(15, cwr.DAYS[pm]))
    eff = st.slider("Efficacité d'irrigation (%)", 20, 100, 60)

    st.header("Scénario futur")
    d_t = st.slider("Hausse de température (°C)", 0.0, 6.0, 2.0, 0.1)
    d_p = st.slider("Variation des pluies (%)", -40, 40, -10)

with st.expander("Position du site", expanded=False):
    st.map(pd.DataFrame({"lat": [lat], "lon": [lon]}), zoom=6)
    st.caption(f"Latitude {lat:.4f}, longitude {lon:.4f}, altitude {alt:.0f} m")

# ---------- Climat ----------
st.subheader("1. Climat mensuel de référence")
up = st.file_uploader("Importer un CSV (12 lignes, colonnes du modèle)", type="csv")
if up is not None:
    try:
        df_in = pd.read_csv(up, index_col=0)
        missing = [c for c in cwr.COLS if c not in df_in.columns]
        if missing or len(df_in) != 12:
            raise ValueError(f"Colonnes manquantes : {missing}" if missing
                             else "Le fichier doit contenir exactement 12 lignes.")
        df_in = df_in[cwr.COLS]
        df_in.index = cwr.MONTHS
        st.session_state["clim"] = df_in
    except Exception as e:
        st.error(f"Import impossible : {e}")
if "clim" not in st.session_state:
    st.session_state["clim"] = cwr.example_climate()

st.button("Remplir depuis NASA POWER (position du site)", on_click=fill_from_power)
if "power_msg" in st.session_state:
    kind, txt = st.session_state["power_msg"]
    (st.success if kind == "ok" else st.error)(txt)
clim = st.data_editor(st.session_state["clim"], width="stretch",
                      num_rows="fixed")
st.download_button("Télécharger le modèle CSV",
                   cwr.example_climate().to_csv().encode("utf-8"),
                   "modele_climat.csv", "text/csv")
st.caption("Valeurs d'exemple au départ. Les données NASA POWER sont des moyennes "
           "satellitaires à faible résolution (surtout pour la pluie) : préférez vos "
           "données de station si vous en avez. Vent à 2 m ; l'insolation NASA est "
           "déduite du rayonnement.")

# ---------- Validation ----------
problems = []
if clim.isna().any().any():
    problems.append("Des cellules du climat sont vides.")
else:
    if (clim["T max (°C)"] < clim["T min (°C)"]).any():
        problems.append("T max doit être supérieure ou égale à T min.")
    if not clim["HR (%)"].between(0, 100).all():
        problems.append("L'humidité relative doit être comprise entre 0 et 100 %.")
    if (clim[["Vent (km/j)", "Insolation (h/j)", "Pluie (mm)"]] < 0).any().any():
        problems.append("Vent, insolation et pluie ne peuvent pas être négatifs.")
if problems:
    for p in problems:
        st.error(p)
    st.stop()

# ---------- Calculs ----------
args = dict(climate=clim, lat=lat, alt=alt, kc=(k1, k2, k3),
            stages=(l1, l2, l3, l4), plant_month=pm, plant_day=int(pd_),
            efficiency=eff / 100)
base = cwr.compute(**args)
fut = cwr.compute(**args, d_temp=d_t, d_rain_pct=d_p)


def change(a, b):
    return f"{(b - a) / a * 100:+.0f} %" if a > 0 else "n/a"


st.subheader("2. Résultats de la saison")
tb, tf = base.sum(), fut.sum()
m = st.columns(4)
m[0].metric("ETc, référence", f"{tb['ETc (mm)']:.0f} mm")
m[1].metric("ETc, futur", f"{tf['ETc (mm)']:.0f} mm",
            change(tb["ETc (mm)"], tf["ETc (mm)"]), delta_color="off")
m[2].metric("Irrigation brute, référence", f"{tb['Besoin brut (mm)']:.0f} mm")
m[3].metric("Irrigation brute, futur", f"{tf['Besoin brut (mm)']:.0f} mm",
            change(tb["Besoin brut (mm)"], tf["Besoin brut (mm)"]),
            delta_color="inverse")

d_gross = tf["Besoin brut (mm)"] - tb["Besoin brut (mm)"]
st.info(f"Avec +{d_t:.1f} °C et {d_p:+d} % de pluie, l'ETo annuelle passe de "
        f"{tb['ETo (mm/j)'] / 12 * 365:.0f} à {tf['ETo (mm/j)'] / 12 * 365:.0f} mm "
        f"et le besoin brut en irrigation varie de {d_gross:+.0f} mm "
        f"({change(tb['Besoin brut (mm)'], tf['Besoin brut (mm)'])}) sur la saison.")

st.subheader("3. Graphiques mensuels (mm)")
def pair(col):
    return pd.DataFrame({"Référence": base[col], "Futur": fut[col]}).reindex(cwr.MONTHS)


t1, t2, t3 = st.tabs(["Irrigation nette", "ETc et pluie efficace", "ETo"])
colors = ["#1f6f8b", "#b7791f"]
t1.bar_chart(pair("Besoin net (mm)"), color=colors)
t2.bar_chart(pair("ETc (mm)"), color=colors)
t2.bar_chart(pair("Pluie efficace (mm)"), color=colors)
t3.line_chart(pair("ETo (mm/j)"), color=colors)

st.subheader("4. Détail mensuel")
detail = pd.concat({"Référence": base, "Futur": fut}, axis=1)
st.dataframe(detail.style.format("{:.1f}"), width="stretch")
buf = io.StringIO()
detail.to_csv(buf)
st.download_button("Télécharger les résultats (CSV)", buf.getvalue().encode("utf-8"),
                   "resultats_cwr.csv", "text/csv")

st.caption("Pluie efficace : USDA SCS mensuelle. Besoin net = max(0, ETc − pluie "
           "efficace). Besoin brut = besoin net ÷ efficacité. Bilan mensuel "
           "simplifié, sans réserve en eau du sol : pour un calendrier détaillé, "
           "utilisez CROPWAT ; pour le rendement, AquaCrop. Le scénario par deltas "
           "ne remplace pas des projections CMIP6 corrigées du biais.")
