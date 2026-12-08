"""Application Streamlit : besoins en eau des cultures sous scénario climatique."""
import datetime
import io

import altair as alt
import pandas as pd
import streamlit as st

import advanced_ui
import cwr
import geo
import report
import science

try:
    from streamlit_geolocation import streamlit_geolocation
except ImportError:  # le mode GPS est alors désactivé
    streamlit_geolocation = None

st.set_page_config(page_title="Besoins en eau des cultures", page_icon="💧",
                   layout="wide")

SYSTEMS = {"Goutte à goutte (environ 90 %)": 90, "Aspersion (environ 75 %)": 75,
           "Sillons ou irrigation de surface (environ 60 %)": 60,
           "Arrosage manuel ou canal en terre (environ 50 %)": 50}
# Dose habituelle par arrosage (mm d'eau qui atteint les racines), selon le système
DOSES = {"Goutte à goutte (environ 90 %)": 12, "Aspersion (environ 75 %)": 30,
         "Sillons ou irrigation de surface (environ 60 %)": 60,
         "Arrosage manuel ou canal en terre (environ 50 %)": 40}
SCENARIOS = {"Climat actuel (aucun changement)": (0.0, 0),
             "Réchauffement modéré (+1,5 °C, -5 % de pluie)": (1.5, -5),
             "Réchauffement fort (+3 °C, -15 % de pluie)": (3.0, -15),
             "Personnalisé (réglez les curseurs)": None}
LAB = {"ETo (mm/j)": "Évaporation de référence (mm/j)",
       "ETc (mm)": "Eau consommée par la culture (mm)",
       "Pluie (mm)": "Pluie (mm)", "Pluie efficace (mm)": "Pluie utile (mm)",
       "Besoin net (mm)": "Eau à apporter, nette (mm)",
       "Besoin brut (mm)": "Eau à prélever, brute (mm)"}

AB = ["Jan", "Fév", "Mar", "Avr", "Mai", "Jun",
      "Jul", "Aoû", "Sep", "Oct", "Nov", "Déc"]
NOW, FUT = "Aujourd'hui", "Futur"
C_NOW, C_FUT, C_RAIN, C_ETC, C_HOT = "#1f6f8b", "#b7791f", "#2b8cbe", "#d95f0e", "#c0392b"
SC = alt.Scale(domain=[NOW, FUT], range=[C_NOW, C_FUT])
RENAME = {"ETo (mm/j)": "ETo", "ETc (mm)": "ETc", "Pluie (mm)": "Pluie",
          "Pluie efficace (mm)": "PluieUtile", "Besoin net (mm)": "Net",
          "Besoin brut (mm)": "Brut"}


# ---------- État et callbacks ----------
for _k, _v in (("lat", -14.0), ("lon", 33.8), ("alt", 1100.0), ("eff", 60), ("max_dose", 60),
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
    cp = science.CROP_PARAMS[st.session_state["crop"]]
    st.session_state["zr"], st.session_state["p_dep"], st.session_state["ky"] = (
        cp["zr"], cp["p"], cp["ky"])


def set_system():
    st.session_state["eff"] = SYSTEMS[st.session_state["system"]]
    st.session_state["max_dose"] = DOSES[st.session_state["system"]]


def set_scenario():
    v = SCENARIOS[st.session_state["scenario"]]
    if v:
        st.session_state["d_t"], st.session_state["d_p"] = v


if "crop" not in st.session_state:
    st.session_state["crop"] = "Maïs"
if "k1" not in st.session_state or "zr" not in st.session_state:
    load_crop()

# ---------- En-tête ----------
st.title("Combien d'eau faut-il à mes cultures, et quand arroser ?")
st.write("Cet outil répond à trois questions : **faut-il irriguer ?**, **quand ?** et "
         "**avec quelle quantité d'eau ?** Remplissez les 5 étapes dans la barre de gauche "
         "(lieu, culture, système d'arrosage, climat futur, sol). La réponse s'affiche "
         "juste en dessous et se met à jour toute seule.")
with st.expander("Comment utiliser cet outil ? Et que signifient les mots ?"):
    st.markdown("""
**5 étapes (barre de gauche)** : 1. Où est le champ ? 2. Quelle culture, quelle date de semis, quelle surface ?
3. Comment arrosez-vous ? 4. Quel climat futur voulez-vous tester ? 5. Quel type de sol ?
Ensuite, vérifiez le climat de la zone (rempli automatiquement) et lisez **la réponse en clair**.

**Petit lexique**
- **mm d'eau** : une hauteur d'eau. **1 mm = 1 litre par m² = 10 m³ par hectare**. 1 m³ = 1 000 litres.
- **Pluie utile** : la part de la pluie que la plante peut vraiment utiliser (le reste ruisselle ou s'enfonce trop profondément).
- **Évaporation de référence** : l'eau que l'air « boit » sur un gazon bien arrosé. C'est la base du calcul.
- **Eau consommée par la culture** : cette évaporation ajustée à votre culture et à son âge.
- **Eau à apporter / à puiser** : ce qui manque après la pluie, puis ce qu'il faut réellement pomper, car le système d'arrosage perd une partie de l'eau.
- **Réservoir du sol** : l'eau que le sol peut garder pour les racines. Quand il se vide trop, la plante a soif.
- **Climat futur** : un scénario « et si c'était plus chaud et moins pluvieux ? ». Ce n'est pas une prévision.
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
        alt_m = st.number_input("Altitude (m)", -400.0, 6000.0, key="alt", step=10.0,
                                help="Trouvée automatiquement avec la recherche ou le GPS.")

    st.header("2. Quelle culture ?")
    st.selectbox("Culture", list(cwr.CROPS), key="crop", on_change=load_crop)
    sow = st.date_input("Date de semis", value=datetime.date(2026, 11, 15),
                        min_value=datetime.date(2026, 1, 1),
                        max_value=datetime.date(2026, 12, 31), format="DD/MM/YYYY",
                        help="Seuls le jour et le mois comptent, pas l'année.")
    pm, pd_ = sow.month - 1, sow.day
    area_ha = st.number_input("Surface du champ (hectares)", 0.01, 1000.0, 1.0, 0.05,
                              format="%.2f",
                              help="1 hectare = 10 000 m². Exemple : 0,25 ha = 2 500 m².")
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
        max_dose = st.slider("Quantité maximale par arrosage (mm)", 5, 120, key="max_dose",
                             step=5, help="Eau qui atteint les racines à chaque arrosage. "
                                          "Goutte à goutte : petites doses fréquentes ; "
                                          "sillons : grosses doses espacées.")

    st.header("4. Quel climat futur ?")
    st.selectbox("Scénario", list(SCENARIOS), index=1, key="scenario",
                 on_change=set_scenario)
    with st.expander("Ajuster le scénario"):
        d_t = st.slider("Hausse de température (°C)", 0.0, 6.0, key="d_t", step=0.1)
        d_p = st.slider("Variation des pluies (%)", -40, 40, key="d_p")
    st.caption("Scénarios illustratifs, pas des prévisions pour votre site.")

    st.header("5. Sol et conduite de l'eau")
    soil_name = st.selectbox("Type de sol", list(science.SOILS) + ["Personnalisé"], index=2,
                             help="Détermine la réserve d'eau que le sol peut stocker.")
    soil_fc, soil_wp = science.SOILS.get(soil_name, (0.25, 0.12))
    if soil_name == "Personnalisé":
        soil_fc = st.number_input("Capacité au champ (m³/m³)", 0.05, 0.60, 0.25, 0.01)
        soil_wp = st.number_input("Point de flétrissement (m³/m³)", 0.01, 0.50, 0.12, 0.01)
    else:
        st.caption(f"Réserve utile : {1000 * (soil_fc - soil_wp):.0f} mm par mètre de sol.")
    strat_label = st.selectbox("Stratégie d'irrigation", list(science.STRATEGIES.values()),
                               index=1, key="strategy_label")
    strategy = {v: k for k, v in science.STRATEGIES.items()}[strat_label]
    tolerance = 0.5
    if strategy == "deficit":
        tolerance = st.slider("Tolérance au manque d'eau (%)", 10, 90, 50, 5,
                              help="0 % = on irrigue dès le premier stress ; 100 % = on "
                                   "attend que le sol soit presque sec. Plus la tolérance "
                                   "est forte, plus on économise d'eau, mais plus le "
                                   "rendement baisse.") / 100
    with st.expander("Réglages avancés : racines, stress, rendement"):
        zr_max = st.number_input("Profondeur racinaire maximale (m)", 0.2, 3.0, key="zr",
                                 step=0.1)
        p_dep = st.number_input("Fraction d'eau utilisable sans stress (p)", 0.10, 0.80,
                                key="p_dep", step=0.05,
                                help="Part de la réserve utile que la plante peut puiser "
                                     "avant de souffrir.")
        ky = st.number_input("Sensibilité du rendement à l'eau (Ky)", 0.2, 1.8, key="ky",
                             step=0.05, help="Plus Ky est grand, plus le rendement chute "
                                             "quand l'eau manque (FAO-33).")
        init_frac = st.slider("Sol rempli au semis (% de la réserve utile)", 0, 100, 100,
                              5) / 100
        rof = st.slider("Part de la pluie perdue par ruissellement (%)", 0, 40, 5, 1) / 100

alt_ = alt_m  # altitude (évite le conflit de nom avec la bibliothèque altair)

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
args = dict(climate=clim, lat=lat, alt=alt_, kc=(k1, k2, k3), stages=(l1, l2, l3, l4),
            plant_month=pm, plant_day=int(pd_), efficiency=eff / 100)
base = cwr.compute(**args)
fut = cwr.compute(**args, d_temp=d_t, d_rain_pct=d_p)
inp = dict(lat=lat, lon=lon, alt=alt_, crop=st.session_state["crop"], kc=(k1, k2, k3),
           stages=(l1, l2, l3, l4), plant_month=pm, plant_day=int(pd_), eff=eff,
           d_t=d_t, d_p=d_p)
season = base["ETc (mm)"] > 0
tb, tf = base[season].sum(), fut[season].sum()
gb, gf = tb["Besoin brut (mm)"], tf["Besoin brut (mm)"]


def change(a, b):
    return f"{(b - a) / a * 100:+.0f} %" if a > 0 else "n/a"


# ---------- Modèle détaillé (utilisé pour la réponse en clair) ----------
setup = None
try:
    setup = science.Setup(
        lat=float(lat), alt=float(alt_), kc=(float(k1), float(k2), float(k3)),
        stages=(int(l1), int(l2), int(l3), int(l4)),
        plant_doy=int(cwr.CUM[pm] + int(pd_) - 1), zr_max=float(zr_max), p=float(p_dep),
        ky=float(ky), theta_fc=float(soil_fc), theta_wp=float(soil_wp),
        init_frac=float(init_frac), rof=float(rof), eff=eff / 100, strategy=strategy,
        tolerance=float(tolerance), max_dose=float(max_dose))
    if setup.theta_fc <= setup.theta_wp:
        st.error("La capacité au champ doit être supérieure au point de flétrissement.")
        setup = None
except Exception as e:
    st.error(f"Paramètres du modèle détaillé invalides : {e}")
    setup = None

st.header("La réponse en clair")
if setup is not None:
    try:
        advanced_ui.plain_top(clim, inp, setup, d_t, d_p, area_ha)
    except Exception as e:
        st.error(f"La réponse en clair n'a pas pu être calculée : {e}")
inp["area_ha"] = float(area_ha)

# ---------- Résultats ----------
st.header("Résultats chiffrés (méthode rapide, mois par mois)")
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

# =====================================================================
# GRAPHIQUES (style ggplot2 / R)
# =====================================================================
st.header("Graphiques mois par mois")
st.caption("Passez la souris sur un graphique pour lire les valeurs. "
           "Bleu = aujourd'hui, orange = futur.")


def gg(chart, title="", h=300):
    """Applique un thème proche de ggplot2 (theme_minimal)."""
    return (chart.properties(height=h, title=title)
            .configure(background="white")
            .configure_view(strokeWidth=0)
            .configure_axis(gridColor="#e5e5e5", domainColor="#888", tickColor="#888",
                            labelColor="#333", titleColor="#333",
                            labelFontSize=11, titleFontSize=12)
            .configure_title(fontSize=14, anchor="start", color="#222")
            .configure_legend(orient="top", title=None, labelColor="#333",
                              labelFontSize=12))


def show(container, chart):
    container.altair_chart(chart, width="stretch", theme=None)


def tidy():
    parts = []
    for name, d in ((NOW, base), (FUT, fut)):
        x = d.rename(columns=RENAME).copy()
        x.index = AB
        x.index.name = "Mois"
        x = x.reset_index()
        x["Scénario"] = name
        parts.append(x)
    return pd.concat(parts, ignore_index=True)


T = tidy()
X_MOIS = alt.X("Mois:O", sort=AB, title=None, axis=alt.Axis(labelAngle=0))
COL_SC = alt.Color("Scénario:N", scale=SC)

cl = clim[cwr.COLS].copy().reset_index(drop=True)
cl.columns = ["Tmin", "Tmax", "HR", "Vent", "Soleil", "Pluie"]
cl["Mois"] = AB
cl["Tmoy"] = (cl["Tmin"] + cl["Tmax"]) / 2
cl["EToJ"] = base["ETo (mm/j)"].values


def bars_grouped(col, ytitle, title):
    ch = alt.Chart(T).mark_bar().encode(
        x=alt.X("Mois:N", sort=AB, title=None, axis=alt.Axis(labelAngle=0)),
        xOffset="Scénario:N",
        y=alt.Y(f"{col}:Q", title=ytitle),
        color=COL_SC,
        tooltip=["Mois", "Scénario", alt.Tooltip(f"{col}:Q", format=".1f")])
    return gg(ch, title)


def lines_sc(col, ytitle, title, zero=True):
    ch = alt.Chart(T).mark_line(strokeWidth=2.5, point=True).encode(
        x=X_MOIS,
        y=alt.Y(f"{col}:Q", title=ytitle, scale=alt.Scale(zero=zero)),
        color=COL_SC,
        strokeDash=alt.StrokeDash("Scénario:N", legend=None, scale=alt.Scale(
            domain=[NOW, FUT], range=[[1, 0], [6, 3]])),
        tooltip=["Mois", "Scénario", alt.Tooltip(f"{col}:Q", format=".1f")])
    return gg(ch, title)


def donut(tot, title):
    etc, net, brut = tot["ETc (mm)"], tot["Besoin net (mm)"], tot["Besoin brut (mm)"]
    df = pd.DataFrame({"Part": ["Couvert par la pluie", "À apporter (net)",
                                "Pertes du système"],
                       "mm": [max(etc - net, 0), net, max(brut - net, 0)]})
    ch = alt.Chart(df).mark_arc(innerRadius=55).encode(
        theta="mm:Q",
        color=alt.Color("Part:N", scale=alt.Scale(
            domain=["Couvert par la pluie", "À apporter (net)", "Pertes du système"],
            range=[C_RAIN, C_FUT, "#bdbdbd"])),
        tooltip=["Part", alt.Tooltip("mm:Q", format=".0f")])
    return gg(ch, title, 280)


def bilan(name):
    d = T[T["Scénario"] == name]
    dl = d.melt("Mois", value_vars=["PluieUtile", "ETc"], var_name="Variable",
                value_name="mm")
    dl["Variable"] = dl["Variable"].map({"PluieUtile": "Pluie utile",
                                         "ETc": "Eau consommée"})
    col = alt.Color("Variable:N", scale=alt.Scale(
        domain=["Pluie utile", "Eau consommée"], range=[C_RAIN, C_ETC]))
    enc = dict(x=X_MOIS, y=alt.Y("mm:Q", title="mm par mois"), color=col,
               tooltip=["Mois", "Variable", alt.Tooltip("mm:Q", format=".0f")])
    a = (alt.Chart(dl).transform_filter(alt.datum.Variable == "Pluie utile")
         .mark_area(opacity=0.35, line=True).encode(**enc))
    ln = (alt.Chart(dl).transform_filter(alt.datum.Variable == "Eau consommée")
          .mark_line(strokeWidth=3, point=True).encode(**enc))
    return gg(alt.layer(a, ln), f"Bilan hydrique : {name.lower()}")


tab_names = ["Eau à apporter", "Bilan hydrique", "Cycle de la culture", "Climat",
             "Scénarios et irrigation"]
tA, tB, tC, tD, tE = st.tabs(tab_names)

# ---------- A. Eau à apporter ----------
with tA:
    a, b = st.columns(2)
    show(a, bars_grouped("Net", "mm par mois", "Eau à apporter chaque mois"))
    diff = pd.DataFrame({"Mois": AB, "Écart": (fut["Besoin net (mm)"].values
                                               - base["Besoin net (mm)"].values)})
    ch = alt.Chart(diff).mark_bar().encode(
        x=alt.X("Mois:N", sort=AB, title=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y("Écart:Q", title="mm par mois (futur - aujourd'hui)"),
        color=alt.condition(alt.datum["Écart"] > 0, alt.value(C_FUT), alt.value(C_NOW)),
        tooltip=["Mois", alt.Tooltip("Écart:Q", format="+.1f")])
    show(b, gg(ch, "Écart du futur par rapport à aujourd'hui"))

    a, b = st.columns(2)
    cum = T.copy()
    cum["Cumul"] = cum.groupby("Scénario")["Brut"].cumsum()
    ch = alt.Chart(cum).mark_line(strokeWidth=2.5, point=True).encode(
        x=X_MOIS, y=alt.Y("Cumul:Q", title="mm cumulés"), color=COL_SC,
        tooltip=["Mois", "Scénario", alt.Tooltip("Cumul:Q", format=".0f")])
    show(a, gg(ch, "Eau à prélever : total cumulé sur l'année"))
    show(b, bars_grouped("Brut", "mm par mois", "Eau à prélever chaque mois (avec pertes)"))

    a, b = st.columns(2)
    if tb["ETc (mm)"] > 0:
        show(a, donut(tb, "D'où vient l'eau ? Aujourd'hui"))
        show(b, donut(tf, "D'où vient l'eau ? Futur"))
    else:
        st.info("Aucune culture en place dans ce calendrier.")

# ---------- B. Bilan hydrique ----------
with tB:
    a, b = st.columns(2)
    show(a, bilan(NOW))
    show(b, bilan(FUT))
    st.caption("Quand la ligne orange (eau consommée) passe au-dessus de l'aire bleue "
               "(pluie utile), la pluie ne suffit pas : il faut irriguer.")
    a, b = st.columns(2)
    show(a, bars_grouped("ETc", "mm par mois", "Eau consommée par la culture"))
    show(b, bars_grouped("PluieUtile", "mm par mois", "Pluie utile"))

# ---------- C. Cycle de la culture ----------
with tC:
    total = l1 + l2 + l3 + l4
    plant_doy = cwr.CUM[pm] + int(pd_) - 1
    rows = []
    for d in range(total):
        doy = (plant_doy + d) % 365
        mi = sum(1 for c in cwr.CUM if c <= doy) - 1
        kc_ = cwr.kc_at(d, (k1, k2, k3), (l1, l2, l3, l4))
        rows.append({"Jour": d, "Kc": kc_,
                     NOW: kc_ * base["ETo (mm/j)"].iloc[mi],
                     FUT: kc_ * fut["ETo (mm/j)"].iloc[mi]})
    cy = pd.DataFrame(rows)
    ends = [l1, l1 + l2, l1 + l2 + l3, total]
    bands = pd.DataFrame({"Stade": ["Initial", "Développement", "Pleine croissance",
                                    "Fin de cycle"],
                          "Début": [0] + ends[:-1], "Fin": ends})
    band_color = alt.Color("Stade:N", scale=alt.Scale(
        domain=list(bands["Stade"]),
        range=["#a5d6a7", "#81c784", "#43a047", "#d7b377"]))
    rect = alt.Chart(bands).mark_rect(opacity=0.25).encode(
        x=alt.X("Début:Q", title="Jours après le semis"), x2="Fin:Q", color=band_color)

    a, b = st.columns(2)
    kc_line = alt.Chart(cy).mark_line(strokeWidth=3, color="#2e7d32").encode(
        x=alt.X("Jour:Q", title="Jours après le semis"),
        y=alt.Y("Kc:Q", title="Kc", scale=alt.Scale(zero=True)),
        tooltip=["Jour", alt.Tooltip("Kc:Q", format=".2f")])
    show(a, gg(alt.layer(rect, kc_line), "Coefficient cultural (Kc) selon l'âge de la culture"))

    cyl = cy.melt("Jour", value_vars=[NOW, FUT], var_name="Scénario", value_name="ETc_j")
    cyl["ETc_cum"] = cyl.groupby("Scénario")["ETc_j"].cumsum()
    ch = alt.Chart(cyl).mark_line(strokeWidth=2.5).encode(
        x=alt.X("Jour:Q", title="Jours après le semis"),
        y=alt.Y("ETc_j:Q", title="mm par jour"), color=COL_SC,
        tooltip=["Jour", "Scénario", alt.Tooltip("ETc_j:Q", format=".2f")])
    show(b, gg(alt.layer(rect, ch), "Eau consommée par la culture, jour par jour"))

    a, b = st.columns(2)
    ch = alt.Chart(cyl).mark_area(opacity=0.25, line=True).encode(
        x=alt.X("Jour:Q", title="Jours après le semis"),
        y=alt.Y("ETc_cum:Q", title="mm cumulés", stack=None), color=COL_SC,
        tooltip=["Jour", "Scénario", alt.Tooltip("ETc_cum:Q", format=".0f")])
    show(a, gg(ch, "Eau consommée cumulée sur le cycle"))
    show(b, bars_grouped("ETc", "mm par mois", "Eau consommée par la culture, par mois"))

# ---------- D. Climat ----------
with tD:
    a, b = st.columns(2)
    clf = cl.assign(Tmin=cl["Tmin"] + d_t, Tmax=cl["Tmax"] + d_t)
    ysc = alt.Scale(zero=False)
    band = alt.Chart(cl).mark_area(opacity=0.2, color=C_NOW).encode(
        x=X_MOIS, y=alt.Y("Tmin:Q", title="°C", scale=ysc), y2="Tmax:Q")
    tmax = alt.Chart(cl).mark_line(color=C_HOT, strokeWidth=2.5, point=True).encode(
        x=X_MOIS, y=alt.Y("Tmax:Q", title="°C", scale=ysc),
        tooltip=["Mois", alt.Tooltip("Tmax:Q", format=".1f")])
    tmin = alt.Chart(cl).mark_line(color=C_NOW, strokeWidth=2.5, point=True).encode(
        x=X_MOIS, y=alt.Y("Tmin:Q", title="°C", scale=ysc),
        tooltip=["Mois", alt.Tooltip("Tmin:Q", format=".1f")])
    fmax = alt.Chart(clf).mark_line(color=C_HOT, strokeDash=[6, 3], strokeWidth=2).encode(
        x=X_MOIS, y=alt.Y("Tmax:Q", title="°C", scale=ysc))
    fmin = alt.Chart(clf).mark_line(color=C_NOW, strokeDash=[6, 3], strokeWidth=2).encode(
        x=X_MOIS, y=alt.Y("Tmin:Q", title="°C", scale=ysc))
    show(a, gg(alt.layer(band, tmax, tmin, fmax, fmin),
               "Températures (trait plein = aujourd'hui, pointillé = futur)"))

    om = cl[["Mois", "Pluie"]].copy()
    om["EToA"] = base["ETo (mm/j)"].values * cwr.DAYS
    om["EToF"] = fut["ETo (mm/j)"].values * cwr.DAYS
    bars = alt.Chart(om).mark_bar(color=C_RAIN, opacity=0.6).encode(
        x=X_MOIS, y=alt.Y("Pluie:Q", title="mm par mois"),
        tooltip=["Mois", alt.Tooltip("Pluie:Q", format=".0f")])
    la = alt.Chart(om).mark_line(color=C_ETC, strokeWidth=3, point=True).encode(
        x=X_MOIS, y=alt.Y("EToA:Q", title="mm par mois"),
        tooltip=["Mois", alt.Tooltip("EToA:Q", format=".0f")])
    lf = alt.Chart(om).mark_line(color=C_HOT, strokeWidth=2.5, strokeDash=[6, 3]).encode(
        x=X_MOIS, y=alt.Y("EToF:Q", title="mm par mois"))
    show(b, gg(alt.layer(bars, la, lf),
               "Pluie (barres) contre évaporation (orange = aujourd'hui, rouge = futur)"))

    a, b = st.columns(2)
    show(a, lines_sc("ETo", "mm par jour", "Évaporation de référence (ETo)", zero=False))
    pl = alt.Chart(cl).mark_bar(color=C_RAIN).encode(
        x=X_MOIS, y=alt.Y("Pluie:Q", title="mm par mois"),
        tooltip=["Mois", alt.Tooltip("Pluie:Q", format=".0f")])
    show(b, gg(pl, "Pluie mensuelle (climat de départ)"))

    c1_, c2_, c3_ = st.columns(3)
    for cont, field, ttl, unit, colr in (
            (c1_, "HR", "Humidité de l'air", "%", "#6a51a3"),
            (c2_, "Vent", "Vent", "km par jour", "#636363"),
            (c3_, "Soleil", "Insolation", "heures par jour", "#e6a100")):
        ch = alt.Chart(cl).mark_line(color=colr, strokeWidth=2.5, point=True).encode(
            x=X_MOIS, y=alt.Y(f"{field}:Q", title=unit, scale=alt.Scale(zero=False)),
            tooltip=["Mois", alt.Tooltip(f"{field}:Q", format=".1f")])
        show(cont, gg(ch, ttl, 240))

    a, b = st.columns(2)
    sc_pts = alt.Chart(cl).mark_point(filled=True, size=90, color=C_ETC).encode(
        x=alt.X("Tmoy:Q", title="Température moyenne (°C)", scale=alt.Scale(zero=False)),
        y=alt.Y("EToJ:Q", title="ETo (mm par jour)", scale=alt.Scale(zero=False)),
        tooltip=["Mois", alt.Tooltip("Tmoy:Q", format=".1f"), alt.Tooltip("EToJ:Q", format=".1f")])
    sc_txt = alt.Chart(cl).mark_text(dy=-12, fontSize=11).encode(
        x="Tmoy:Q", y="EToJ:Q", text="Mois:N")
    show(a, gg(alt.layer(sc_pts, sc_txt), "Évaporation selon la température"))
    hm_cl = cl.melt("Mois", value_vars=["Tmax", "Tmin"], var_name="Mesure", value_name="°C")
    ch = alt.Chart(hm_cl).mark_rect().encode(
        x=X_MOIS, y=alt.Y("Mesure:N", title=None),
        color=alt.Color("°C:Q", scale=alt.Scale(scheme="redyellowblue", reverse=True),
                        legend=alt.Legend(orient="right", title="°C")),
        tooltip=["Mois", "Mesure", alt.Tooltip("°C:Q", format=".1f")])
    txt = alt.Chart(hm_cl).mark_text(fontSize=11).encode(
        x=X_MOIS, y="Mesure:N", text=alt.Text("°C:Q", format=".0f"))
    show(b, gg(alt.layer(ch, txt), "Carte de chaleur des températures", 140))

# ---------- E. Scénarios et irrigation ----------
with tE:
    TS = [0, 1, 2, 3, 4, 5, 6]
    PS = [-40, -30, -20, -10, 0, 10, 20, 30, 40]
    srows = []
    for ti in TS:
        for pj in PS:
            r = cwr.compute(**args, d_temp=float(ti), d_rain_pct=float(pj))
            srows.append({"Hausse": ti, "Pluie": pj,
                          "Brut": float(r.loc[season.values, "Besoin brut (mm)"].sum())})
    sens = pd.DataFrame(srows)
    mid = (sens["Brut"].min() + sens["Brut"].max()) / 2

    a, b = st.columns(2)
    hm = alt.Chart(sens).mark_rect().encode(
        x=alt.X("Pluie:O", title="Variation des pluies (%)"),
        y=alt.Y("Hausse:O", sort="descending", title="Hausse de température (°C)"),
        color=alt.Color("Brut:Q", scale=alt.Scale(scheme="yelloworangered"),
                        legend=alt.Legend(orient="right", title="mm")),
        tooltip=["Hausse", "Pluie", alt.Tooltip("Brut:Q", format=".0f")])
    tx = alt.Chart(sens).mark_text(fontSize=11).encode(
        x="Pluie:O", y=alt.Y("Hausse:O", sort="descending"),
        text=alt.Text("Brut:Q", format=".0f"),
        color=alt.condition(alt.datum.Brut > mid, alt.value("white"), alt.value("black")))
    show(a, gg(alt.layer(hm, tx), "Eau à prélever (mm) selon le climat futur", 340))

    sl = sens[sens["Pluie"].isin([-20, 0, 20])].copy()
    sl["Pluies"] = sl["Pluie"].map(lambda v: f"{v:+d} % de pluie")
    ch = alt.Chart(sl).mark_line(strokeWidth=2.5, point=True).encode(
        x=alt.X("Hausse:Q", title="Hausse de température (°C)"),
        y=alt.Y("Brut:Q", title="Eau à prélever (mm)"),
        color=alt.Color("Pluies:N", scale=alt.Scale(scheme="set1")),
        tooltip=["Pluies", "Hausse", alt.Tooltip("Brut:Q", format=".0f")])
    show(b, gg(ch, "Effet de la chaleur, pour trois niveaux de pluie", 340))

    a, b = st.columns(2)
    sysrows = []
    for nm, ef in SYSTEMS.items():
        short = nm.split(" (")[0]
        sysrows.append({"Système": short, "Scénario": NOW,
                        "mm": tb["Besoin net (mm)"] / (ef / 100)})
        sysrows.append({"Système": short, "Scénario": FUT,
                        "mm": tf["Besoin net (mm)"] / (ef / 100)})
    sysdf = pd.DataFrame(sysrows)
    order = [nm.split(" (")[0] for nm in SYSTEMS]
    ch = alt.Chart(sysdf).mark_bar().encode(
        y=alt.Y("Système:N", sort=order, title=None, axis=alt.Axis(labelLimit=260)),
        yOffset="Scénario:N",
        x=alt.X("mm:Q", title="Eau à prélever (mm)"), color=COL_SC,
        tooltip=["Système", "Scénario", alt.Tooltip("mm:Q", format=".0f")])
    show(a, gg(ch, "Eau à prélever selon le système d'irrigation", 300))

    effs = list(range(30, 101, 10))
    erows = []
    for ef in effs:
        erows.append({"Efficacité": ef, "Scénario": NOW,
                      "mm": tb["Besoin net (mm)"] / (ef / 100)})
        erows.append({"Efficacité": ef, "Scénario": FUT,
                      "mm": tf["Besoin net (mm)"] / (ef / 100)})
    ch = alt.Chart(pd.DataFrame(erows)).mark_line(strokeWidth=2.5, point=True).encode(
        x=alt.X("Efficacité:Q", title="Efficacité d'irrigation (%)"),
        y=alt.Y("mm:Q", title="Eau à prélever (mm)"), color=COL_SC,
        tooltip=["Efficacité", "Scénario", alt.Tooltip("mm:Q", format=".0f")])
    show(b, gg(ch, "Gagner en efficacité réduit le prélèvement", 300))

    cal = T[["Mois", "Scénario", "Net"]]
    ch = alt.Chart(cal).mark_rect().encode(
        x=X_MOIS, y=alt.Y("Scénario:N", title=None, sort=[NOW, FUT]),
        color=alt.Color("Net:Q", scale=alt.Scale(scheme="yelloworangered"),
                        legend=alt.Legend(orient="right", title="mm")),
        tooltip=["Mois", "Scénario", alt.Tooltip("Net:Q", format=".0f")])
    tx = alt.Chart(cal).mark_text(fontSize=11).encode(
        x=X_MOIS, y=alt.Y("Scénario:N", sort=[NOW, FUT]),
        text=alt.Text("Net:Q", format=".0f"),
        color=alt.condition(alt.datum.Net > max(cal["Net"].max() / 2, 1e-9),
                            alt.value("white"), alt.value("black")))
    st.altair_chart(gg(alt.layer(ch, tx), "Calendrier d'irrigation : eau à apporter (mm)", 120),
                    width="stretch", theme=None)

# ---------- Analyse avancée ----------
adv = None
if setup is not None:
    try:
        adv = advanced_ui.render(clim, base, fut, inp, setup, d_t, d_p, area_ha)
    except Exception as e:  # l'analyse avancée ne doit jamais bloquer le reste de l'application
        st.error(f"L'analyse détaillée n'a pas pu être calculée : {e}")

with st.expander("Voir le tableau détaillé"):
    detail = pd.concat({NOW: base.rename(columns=LAB),
                        FUT: fut.rename(columns=LAB)}, axis=1)
    st.dataframe(detail.style.format("{:.1f}"), width="stretch")
    buf = io.StringIO()
    detail.to_csv(buf)
    st.download_button("Télécharger le tableau (CSV)", buf.getvalue().encode("utf-8"),
                       "resultats_cwr.csv", "text/csv")

# ---------- Rapport PDF ----------
st.subheader("Rapport PDF à télécharger")
st.write("Un document en langage simple : réponse en clair (faut-il irriguer ?), calendrier d'irrigation daté avec les quantités d'eau, conseils pratiques, puis graphiques commentés et une annexe technique pour les spécialistes.")
r1, r2 = st.columns(2)
rep_title = r1.text_input("Titre du rapport", "Besoins en eau des cultures")
rep_author = r2.text_input("Auteur ou site (facultatif)")
try:
    pdf_bytes = report.build_pdf(dict(inp, title=rep_title, author=rep_author), clim, base, fut,
                                 adv=adv)
    st.download_button("Télécharger le rapport PDF", pdf_bytes,
                       "rapport_besoins_eau.pdf", "application/pdf", type="primary")
except Exception as e:
    st.error(f"Génération du PDF impossible : {e}")

st.caption("Estimation simplifiée, calculée mois par mois avec la méthode FAO-56. Elle ne "
           "remplace pas une étude détaillée (CROPWAT pour le calendrier d'irrigation, "
           "AquaCrop pour le rendement). Les scénarios sont des hypothèses, pas des prévisions.")
