"""Application Streamlit : besoins en eau des cultures sous scénario climatique."""
import datetime
import io

import pandas as pd
import streamlit as st

import cwr
import geo
import report

try:
    from streamlit_geolocation import streamlit_geolocation
except ImportError:  # le mode GPS est alors désactivé
    streamlit_geolocation = None

st.set_page_config(page_title="Besoins en eau des cultures", page_icon="💧",
                   layout="wide")

SYSTEMS = {"Goutte à goutte (environ 90 %)": 90, "Aspersion (environ 75 %)": 75,
           "Sillons ou irrigation de surface (environ 60 %)": 60,
           "Arrosage manuel ou canal en terre (environ 50 %)": 50}
SCENARIOS = {"Climat actuel (aucun changement)": (0.0, 0),
             "Réchauffement modéré (+1,5 °C, -5 % de pluie)": (1.5, -5),
             "Réchauffement fort (+3 °C, -15 % de pluie)": (3.0, -15),
             "Personnalisé (réglez les curseurs)": None}
LAB = {"ETo (mm/j)": "Évaporation de référence (mm/j)",
       "ETc (mm)": "Eau consommée par la culture (mm)",
       "Pluie (mm)": "Pluie (mm)", "Pluie efficace (mm)": "Pluie utile (mm)",
       "Besoin net (mm)": "Eau à apporter, nette (mm)",
       "Besoin brut (mm)": "Eau à prélever, brute (mm)"}


# ---------- État et callbacks ----------
for _k, _v in (("lat", -14.0), ("lon", 33.8), ("alt", 1100.0), ("eff", 60),
               ("d_t", 1.5), ("d_p", -5), ("clim_src", "exemple")):
    st.session_state.setdefault(_k, _v)


@st.cache_data(ttl=3600, show_spinner=False)
def search_cached(q):
    return geo.search_place(q)


def apply_position(la, lo, gps_alt=None):
    a = geo.elevation(la, lo)
    src = "modèle de terrain"
    if a is None and gps_alt is not None:
        a, src = gps_alt, "capteur GPS"
    st.session_state["lat"], st.session_state["lon"] = float(la), float(lo)
    if a is not None:
        st.session_state["alt"] = float(round(a))
        st.session_state["geo_msg"] = f"Position enregistrée. Altitude : {a:.0f} m ({src})."
    else:
        st.session_state["geo_msg"] = ("Position enregistrée, mais l'altitude n'a pas pu être "
                                       "trouvée : indiquez-la dans « Coordonnées ».")
    fill_from_power()  # le climat du lieu est chargé automatiquement


def fill_from_power():
    df = geo.power_climate(st.session_state["lat"], st.session_state["lon"])
    if df is None:
        st.session_state["power_msg"] = ("error", "NASA POWER ne répond pas. Réessayez, ou "
                                         "importez/saisissez vos données.")
    else:
        st.session_state["clim"] = df
        st.session_state["clim_src"] = "NASA POWER"
        st.session_state["power_msg"] = ("ok", "Climat rempli depuis NASA POWER.")


def load_crop():
    c = cwr.CROPS[st.session_state["crop"]]
    for i, k in enumerate(("k1", "k2", "k3")):
        st.session_state[k] = c["kc"][i]
    for i, k in enumerate(("l1", "l2", "l3", "l4")):
        st.session_state[k] = c["stages"][i]


def set_system():
    st.session_state["eff"] = SYSTEMS[st.session_state["system"]]


def set_scenario():
    v = SCENARIOS[st.session_state["scenario"]]
    if v:
        st.session_state["d_t"], st.session_state["d_p"] = v


if "k1" not in st.session_state:
    st.session_state["crop"] = "Maïs"
    load_crop()

# ---------- En-tête ----------
st.title("Combien d'eau faut-il à mes cultures ?")
st.write("Estimez l'eau que consomme une culture et la quantité à irriguer, "
         "aujourd'hui et dans un climat plus chaud. Réglez les 4 étapes à gauche : "
         "les résultats se mettent à jour tout seuls.")
with st.expander("Comment utiliser cet outil ? Et que signifient les mots ?"):
    st.markdown("""
**4 étapes (barre de gauche)** : 1. Où ? 2. Quelle culture ? 3. Quel système d'irrigation ? 4. Quel climat futur ?
Ensuite, indiquez le climat de la zone (étape ci-dessous) et lisez les résultats.

**Petit lexique**
- **Évaporation de référence** : eau perdue par un gazon bien arrosé selon le climat. C'est la base du calcul.
- **Eau consommée par la culture** : cette évaporation ajustée à votre culture et à son âge.
- **Pluie utile** : part de la pluie que la plante peut vraiment utiliser (le reste ruisselle ou s'infiltre trop profondément).
- **Eau à apporter (nette)** : ce qui manque après la pluie utile. **Eau à prélever (brute)** : ce qu'il faut puiser, car le système d'irrigation perd une partie de l'eau.
- **Repère** : 1 mm = 1 litre par m² = 10 m³ par hectare.
""")

# ---------- Barre latérale ----------
with st.sidebar:
    st.header("1. Où se trouve le champ ?")
    mode = st.radio("Position", ["Rechercher un lieu", "Ma position (GPS)",
                                 "Saisir les coordonnées"], label_visibility="collapsed")
    if mode == "Rechercher un lieu":
        q = st.text_input("Ville, village ou site", placeholder="ex. Lilongwe")
        places = search_cached(q) if q else []
        if q and not places:
            st.caption("Aucun résultat (ou service indisponible).")
        if places:
            i = st.selectbox("Résultats", range(len(places)),
                             format_func=lambda k: places[k]["label"])
            st.button("Utiliser ce lieu", on_click=apply_position,
                      args=(places[i]["lat"], places[i]["lon"], places[i]["alt"]))
    elif mode == "Ma position (GPS)":
        if streamlit_geolocation is None:
            st.warning("Module GPS non installé.")
        else:
            st.caption("Cliquez sur l'icône, puis autorisez la localisation.")
            loc = streamlit_geolocation()
            if loc and loc.get("latitude") is not None:
                st.caption(f"Position détectée : {loc['latitude']:.4f}, {loc['longitude']:.4f}")
                st.button("Utiliser cette position", on_click=apply_position,
                          args=(loc["latitude"], loc["longitude"], loc.get("altitude")))
    if st.session_state.get("geo_msg"):
        st.info(st.session_state["geo_msg"])
    with st.expander("Coordonnées (modifiables)", expanded=(mode == "Saisir les coordonnées")):
        lat = st.number_input("Latitude (°, sud négatif)", -90.0, 90.0, key="lat",
                              step=0.01, format="%.4f")
        lon = st.number_input("Longitude (°)", -180.0, 180.0, key="lon",
                              step=0.01, format="%.4f")
        alt = st.number_input("Altitude (m)", -400.0, 6000.0, key="alt", step=10.0,
                              help="Trouvée automatiquement avec la recherche ou le GPS.")

    st.header("2. Quelle culture ?")
    st.selectbox("Culture", list(cwr.CROPS), key="crop", on_change=load_crop)
    sow = st.date_input("Date de semis", value=datetime.date(2026, 11, 15),
                        min_value=datetime.date(2026, 1, 1),
                        max_value=datetime.date(2026, 12, 31), format="DD/MM/YYYY",
                        help="Seuls le jour et le mois comptent, pas l'année.")
    pm, pd_ = sow.month - 1, sow.day
    with st.expander("Réglages avancés de la culture"):
        st.caption("Préréglés pour la culture choisie. Modifiez-les seulement si vous "
                   "connaissez vos variétés.")
        c1, c2, c3 = st.columns(3)
        k1 = c1.number_input("Kc ini", 0.0, 2.0, key="k1", step=0.05,
                             help="Coefficient cultural au semis")
        k2 = c2.number_input("Kc mid", 0.0, 2.0, key="k2", step=0.05,
                             help="Coefficient cultural à pleine croissance")
        k3 = c3.number_input("Kc fin", 0.0, 2.0, key="k3", step=0.05,
                             help="Coefficient cultural en fin de cycle")
        l1 = st.number_input("Durée initiale (jours)", 1, 200, key="l1")
        l2 = st.number_input("Durée développement (jours)", 1, 200, key="l2")
        l3 = st.number_input("Durée pleine croissance (jours)", 1, 200, key="l3")
        l4 = st.number_input("Durée fin de cycle (jours)", 1, 200, key="l4")

    st.header("3. Comment irrigue-t-on ?")
    st.selectbox("Système d'irrigation", list(SYSTEMS), index=2, key="system",
                 on_change=set_system,
                 help="Le pourcentage indique la part de l'eau puisée qui atteint la plante.")
    with st.expander("Efficacité exacte"):
        eff = st.slider("Efficacité d'irrigation (%)", 20, 100, key="eff")

    st.header("4. Quel climat futur ?")
    st.selectbox("Scénario", list(SCENARIOS), index=1, key="scenario",
                 on_change=set_scenario)
    with st.expander("Ajuster le scénario"):
        d_t = st.slider("Hausse de température (°C)", 0.0, 6.0, key="d_t", step=0.1)
        d_p = st.slider("Variation des pluies (%)", -40, 40, key="d_p")
    st.caption("Scénarios illustratifs, pas des prévisions pour votre site.")

# ---------- Climat ----------
st.subheader("Climat de la zone")
if st.session_state["clim_src"] == "exemple":
    st.warning("Vous utilisez des données d'exemple (Malawi central). Choisissez votre lieu à "
               "gauche (le climat se charge tout seul), ou importez vos propres mesures.")
else:
    st.success(f"Données climatiques : {st.session_state['clim_src']}.")
st.button("Recharger le climat du lieu (NASA POWER)",
          on_click=fill_from_power, type="primary")
if "power_msg" in st.session_state:
    kind, txt = st.session_state["power_msg"]
    (st.success if kind == "ok" else st.error)(txt)

with st.expander("Voir, modifier ou importer les données climatiques"):
    up = st.file_uploader("Importer un fichier CSV (12 mois)", type="csv")
    if up is not None and st.session_state.get("up_name") != up.name:
        try:
            df_in = pd.read_csv(up, index_col=0)
            missing = [c for c in cwr.COLS if c not in df_in.columns]
            if missing or len(df_in) != 12:
                raise ValueError(f"Colonnes manquantes : {missing}" if missing
                                 else "Le fichier doit contenir 12 lignes.")
            df_in = df_in[cwr.COLS]
            df_in.index = cwr.MONTHS
            st.session_state["clim"] = df_in
            st.session_state["clim_src"] = f"fichier importé ({up.name})"
            st.session_state["up_name"] = up.name
            st.rerun()
        except Exception as e:
            st.error(f"Import impossible : {e}")
    if "clim" not in st.session_state:
        st.session_state["clim"] = cwr.example_climate()
    clim = st.data_editor(st.session_state["clim"], width="stretch", num_rows="fixed")
    st.download_button("Télécharger un modèle de fichier CSV",
                       cwr.example_climate().to_csv().encode("utf-8"),
                       "modele_climat.csv", "text/csv")
    st.caption("Les données NASA POWER sont des moyennes satellitaires peu précises, surtout "
               "pour la pluie : préférez vos mesures de station si vous en avez.")

problems = []
if clim.isna().any().any():
    problems.append("Des cellules du climat sont vides.")
else:
    if (clim["T max (°C)"] < clim["T min (°C)"]).any():
        problems.append("La température maximale doit être supérieure ou égale à la minimale.")
    if not clim["HR (%)"].between(0, 100).all():
        problems.append("L'humidité relative doit être comprise entre 0 et 100 %.")
    if (clim[["Vent (km/j)", "Insolation (h/j)", "Pluie (mm)"]] < 0).any().any():
        problems.append("Vent, insolation et pluie ne peuvent pas être négatifs.")
if problems:
    for p in problems:
        st.error(p)
    st.stop()

# ---------- Calculs ----------
args = dict(climate=clim, lat=lat, alt=alt, kc=(k1, k2, k3), stages=(l1, l2, l3, l4),
            plant_month=pm, plant_day=int(pd_), efficiency=eff / 100)
base = cwr.compute(**args)
fut = cwr.compute(**args, d_temp=d_t, d_rain_pct=d_p)
inp = dict(lat=lat, lon=lon, alt=alt, crop=st.session_state["crop"], kc=(k1, k2, k3),
           stages=(l1, l2, l3, l4), plant_month=pm, plant_day=int(pd_), eff=eff,
           d_t=d_t, d_p=d_p)
season = base["ETc (mm)"] > 0
tb, tf = base[season].sum(), fut[season].sum()
gb, gf = tb["Besoin brut (mm)"], tf["Besoin brut (mm)"]


def change(a, b):
    return f"{(b - a) / a * 100:+.0f} %" if a > 0 else "n/a"


# ---------- Résultats ----------
st.header("Résultats")
if gb < 1:
    st.success("Dans le climat actuel, la pluie suffit pour cette culture : "
               "aucune irrigation n'est nécessaire.")
else:
    st.info(f"Dans le climat actuel, il faut prélever environ **{gb:.0f} mm d'eau** sur la "
            f"saison, soit {gb:.0f} litres par m² ou **{round(gb) * 10} m³ par hectare**.")
if gf > gb + 1:
    st.warning(f"Dans le scénario futur choisi, il faudrait **{gf:.0f} mm** "
               f"({gf - gb:+.0f} mm, {change(gb, gf)}), soit {round(gf) * 10} m³ par hectare.")
elif gf < gb - 1:
    st.success(f"Dans le scénario futur choisi, le besoin baisserait à {gf:.0f} mm "
               f"({gf - gb:+.0f} mm).")
else:
    st.success("Dans le scénario futur choisi, le besoin en irrigation change peu.")

with st.expander("Que faire ?", expanded=True):
    for t in report.interpret(base, fut, inp)[1]:
        st.markdown("- " + t)

m = st.columns(4)
m[0].metric("Eau consommée par la culture, aujourd'hui", f"{tb['ETc (mm)']:.0f} mm")
m[1].metric("Eau consommée par la culture, futur", f"{tf['ETc (mm)']:.0f} mm",
            change(tb["ETc (mm)"], tf["ETc (mm)"]), delta_color="off")
m[2].metric("Eau à prélever, aujourd'hui", f"{gb:.0f} mm")
m[3].metric("Eau à prélever, futur", f"{gf:.0f} mm", change(gb, gf), delta_color="inverse")

st.subheader("Mois par mois")


def pair(col):
    return pd.DataFrame({"Aujourd'hui": base[col], "Futur": fut[col]}).reindex(cwr.MONTHS)


t1, t2, t3 = st.tabs(["Eau à apporter", "Eau consommée et pluie utile",
                      "Évaporation de référence"])
colors = ["#1f6f8b", "#b7791f"]
t1.caption("Eau manquante après la pluie utile, en mm par mois. Les mois à 0 n'ont pas besoin d'irrigation.")
t1.bar_chart(pair("Besoin net (mm)"), color=colors)
t2.caption("Eau consommée par la culture (mm par mois), puis pluie utile (mm par mois).")
t2.bar_chart(pair("ETc (mm)"), color=colors)
t2.bar_chart(pair("Pluie efficace (mm)"), color=colors)
t3.caption("Évaporation de référence en mm par jour : plus elle est élevée, plus l'air est asséchant.")
t3.line_chart(pair("ETo (mm/j)"), color=colors)

with st.expander("Voir le tableau détaillé"):
    detail = pd.concat({"Aujourd'hui": base.rename(columns=LAB),
                        "Futur": fut.rename(columns=LAB)}, axis=1)
    st.dataframe(detail.style.format("{:.1f}"), width="stretch")
    buf = io.StringIO()
    detail.to_csv(buf)
    st.download_button("Télécharger le tableau (CSV)", buf.getvalue().encode("utf-8"),
                       "resultats_cwr.csv", "text/csv")

# ---------- Rapport PDF ----------
st.subheader("Rapport PDF à télécharger")
st.write("Un document de 3 à 4 pages en langage simple : résumé, calendrier d'irrigation, graphiques, conseils et lexique.")
r1, r2 = st.columns(2)
rep_title = r1.text_input("Titre du rapport", "Besoins en eau des cultures")
rep_author = r2.text_input("Auteur ou site (facultatif)")
try:
    pdf_bytes = report.build_pdf(dict(inp, title=rep_title, author=rep_author), clim, base, fut)
    st.download_button("Télécharger le rapport PDF", pdf_bytes,
                       "rapport_besoins_eau.pdf", "application/pdf", type="primary")
except Exception as e:
    st.error(f"Génération du PDF impossible : {e}")

st.caption("Estimation simplifiée, calculée mois par mois avec la méthode FAO-56. Elle ne "
           "remplace pas une étude détaillée (CROPWAT pour le calendrier d'irrigation, "
           "AquaCrop pour le rendement). Les scénarios sont des hypothèses, pas des prévisions.")
