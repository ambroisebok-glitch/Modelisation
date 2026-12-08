"""Interface « analyse avancée » : bilan hydrique journalier, rendement, incertitude,
date de semis, sensibilité, validation de l'ETo, méthodes et références."""
from dataclasses import replace

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

import cwr
import science as sc

NOW, FUT = "Aujourd'hui", "Futur"
C_NOW, C_FUT = "#1f6f8b", "#b7791f"
C_RAIN, C_ETC, C_HOT, C_GREEN = "#2b8cbe", "#d95f0e", "#c0392b", "#2e7d32"
SC = alt.Scale(domain=[NOW, FUT], range=[C_NOW, C_FUT])
COL_SC = alt.Color("Scénario:N", scale=SC)
AB = sc.AB


def gg(chart, title="", h=None):
    """Thème proche de ggplot2 (theme_minimal)."""
    if h is not None:
        chart = chart.properties(height=h)
    if title:
        chart = chart.properties(title=title)
    return (chart.configure(background="white")
            .configure_view(strokeWidth=0)
            .configure_axis(gridColor="#e5e5e5", domainColor="#888", tickColor="#888",
                            labelColor="#333", titleColor="#333",
                            labelFontSize=11, titleFontSize=12)
            .configure_title(fontSize=14, anchor="start", color="#222")
            .configure_legend(orient="top", title=None, labelColor="#333",
                              labelFontSize=12))


def show(container, chart):
    container.altair_chart(chart, width="stretch", theme=None)


def safe(container, fn, *a):
    """Un graphique en erreur n'empêche pas les autres de s'afficher."""
    try:
        fn(container, *a)
    except Exception as e:  # noqa: BLE001
        container.error(f"Ce graphique n'a pas pu être construit : {e}")


# ---------------------------------------------------------------------------
# Calculs en cache
# ---------------------------------------------------------------------------
@st.cache_data(show_spinner=False)
def _weather(clim, setup, d_t, d_p):
    return sc.make_weather(clim, setup, d_t, d_p)


@st.cache_data(show_spinner=False)
def _daily(setup, weather):
    return sc.simulate(setup, weather, daily=True)


@st.cache_data(show_spinner="Simulation Monte-Carlo en cours…")
def _mc(setup, clim, d_t, d_p, n, rain_cv, eto_cv, kc_cv):
    return sc.monte_carlo(setup, clim, d_t, d_p, n=n, rain_cv=rain_cv, eto_cv=eto_cv,
                          kc_cv=kc_cv)


@st.cache_data(show_spinner=False)
def _scan(setup, weather, step):
    return sc.sowing_scan(setup, weather, step)


@st.cache_data(show_spinner="Analyse de sensibilité…")
def _sens(setup, clim, d_t, d_p):
    return sc.sensitivity(setup, clim, d_t, d_p)


def fmt_ha(x):
    return f"{x:g}".replace(".", ",")


def fmt_date(d):
    return f"{d.day} {AB[d.month - 1].lower()}"


# ---------------------------------------------------------------------------
# Graphiques
# ---------------------------------------------------------------------------
def chart_depletion(c, df, title):
    d = df.copy()
    x = alt.X("Date:T", title=None, axis=alt.Axis(format="%d/%m"))
    area = alt.Chart(d).mark_area(opacity=0.35, color=C_RAIN, line={"color": C_RAIN}).encode(
        x=x, y=alt.Y("Dr:Q", title="Épuisement de l'eau du sol (mm)"),
        tooltip=[alt.Tooltip("Date:T", format="%d/%m"), alt.Tooltip("Dr:Q", format=".1f")])
    raw = alt.Chart(d).mark_line(color=C_ETC, strokeDash=[6, 3], strokeWidth=2).encode(
        x=x, y="RAW:Q")
    taw = alt.Chart(d).mark_line(color=C_HOT, strokeWidth=2).encode(x=x, y="TAW:Q")
    top = alt.layer(area, raw, taw).properties(height=230)
    ev = d.melt("Date", value_vars=["Pluie", "Irrigation"], var_name="Apport",
                value_name="mm")
    ev = ev[ev["mm"] > 0.05]
    bars = alt.Chart(ev).mark_bar(size=4).encode(
        x=x, y=alt.Y("mm:Q", title="Apports (mm/j)"),
        color=alt.Color("Apport:N", scale=alt.Scale(domain=["Pluie", "Irrigation"],
                                                    range=[C_RAIN, C_FUT])),
        tooltip=[alt.Tooltip("Date:T", format="%d/%m"), "Apport",
                 alt.Tooltip("mm:Q", format=".1f")]).properties(height=110)
    ch = alt.vconcat(top, bars).properties(title=title)
    show(c, gg(ch))
    c.caption("Orange pointillé = seuil de stress (RAW), rouge = réserve utile totale (TAW). "
              "Quand l'aire bleue dépasse le seuil orange, la plante manque d'eau.")


def chart_eta(c, df, title):
    long = df.melt("Date", value_vars=["ETc", "ETa"], var_name="Variable", value_name="mm/j")
    long["Variable"] = long["Variable"].map({"ETc": "Besoin (ETc)", "ETa": "Eau réellement consommée (ETa)"})
    ch = alt.Chart(long).mark_line(strokeWidth=2.5).encode(
        x=alt.X("Date:T", title=None, axis=alt.Axis(format="%d/%m")),
        y=alt.Y("mm/j:Q", title="mm par jour"),
        color=alt.Color("Variable:N", scale=alt.Scale(
            domain=["Besoin (ETc)", "Eau réellement consommée (ETa)"], range=[C_ETC, C_GREEN])),
        tooltip=[alt.Tooltip("Date:T", format="%d/%m"), "Variable",
                 alt.Tooltip("mm/j:Q", format=".2f")])
    show(c, gg(ch, title, 260))


def chart_ks(c, df, title):
    ch = alt.Chart(df).mark_area(opacity=0.3, color=C_GREEN, line={"color": C_GREEN}).encode(
        x=alt.X("Date:T", title=None, axis=alt.Axis(format="%d/%m")),
        y=alt.Y("Ks:Q", title="Coefficient de stress Ks", scale=alt.Scale(domain=[0, 1])),
        tooltip=[alt.Tooltip("Date:T", format="%d/%m"), alt.Tooltip("Ks:Q", format=".2f")])
    show(c, gg(ch, title, 260))


def chart_cumul(c, df_now, df_fut):
    parts = []
    for name, d in ((NOW, df_now), (FUT, df_fut)):
        x = d[["Jour", "ETc", "ETa"]].copy()
        x["ETc"], x["ETa"] = x["ETc"].cumsum(), x["ETa"].cumsum()
        x["Scénario"] = name
        parts.append(x)
    cum = pd.concat(parts)
    long = cum.melt(["Jour", "Scénario"], value_vars=["ETc", "ETa"], var_name="Variable",
                    value_name="mm")
    ch = alt.Chart(long).mark_line(strokeWidth=2.5).encode(
        x=alt.X("Jour:Q", title="Jours après le semis"),
        y=alt.Y("mm:Q", title="mm cumulés"), color=COL_SC,
        strokeDash=alt.StrokeDash("Variable:N", scale=alt.Scale(
            domain=["ETc", "ETa"], range=[[1, 0], [6, 3]]), legend=alt.Legend(
            title=None, labelExpr="datum.value == 'ETc' ? 'Besoin (ETc)' : 'Consommé (ETa)'")),
        tooltip=["Scénario", "Variable", "Jour", alt.Tooltip("mm:Q", format=".0f")])
    show(c, gg(ch, "Besoin et consommation cumulés sur le cycle", 260))


def chart_flows(c, res_now, res_fut):
    rows = []
    for name, r in ((NOW, res_now), (FUT, res_fut)):
        for lab, key in (("Pluie nette", "Pluie nette"), ("Irrigation nette", "I_net"),
                         ("Drainage perdu", "Drainage"), ("Ruissellement", "Ruissellement")):
            rows.append({"Scénario": name, "Flux": lab, "mm": float(r[key])})
    df = pd.DataFrame(rows)
    ch = alt.Chart(df).mark_bar().encode(
        x=alt.X("Flux:N", sort=["Pluie nette", "Irrigation nette", "Drainage perdu",
                                "Ruissellement"], title=None, axis=alt.Axis(labelAngle=0)),
        xOffset="Scénario:N", y=alt.Y("mm:Q", title="mm sur le cycle"), color=COL_SC,
        tooltip=["Scénario", "Flux", alt.Tooltip("mm:Q", format=".0f")])
    show(c, gg(ch, "Où va l'eau pendant le cycle ?", 260))


def chart_hist(c, mc_now, mc_fut, col, xtitle, title):
    d = pd.concat([mc_now[[col]].assign(Scénario=NOW), mc_fut[[col]].assign(Scénario=FUT)])
    ch = alt.Chart(d).mark_bar(opacity=0.55, binSpacing=0).encode(
        x=alt.X(f"{col}:Q", bin=alt.Bin(maxbins=25), title=xtitle),
        y=alt.Y("count()", title="Nombre de simulations", stack=None), color=COL_SC)
    show(c, gg(ch, title, 260))


def chart_ecdf(c, mc_now, mc_fut, col, xtitle, title):
    parts = []
    for name, m in ((NOW, mc_now), (FUT, mc_fut)):
        v = np.sort(m[col].to_numpy())
        parts.append(pd.DataFrame({"x": v, "Probabilité": np.arange(1, len(v) + 1) / len(v),
                                   "Scénario": name}))
    d = pd.concat(parts)
    ch = alt.Chart(d).mark_line(interpolate="step-after", strokeWidth=2.5).encode(
        x=alt.X("x:Q", title=xtitle),
        y=alt.Y("Probabilité:Q", title="Probabilité de ne pas dépasser", scale=alt.Scale(domain=[0, 1])),
        color=COL_SC, tooltip=["Scénario", alt.Tooltip("x:Q", format=".2f"),
                               alt.Tooltip("Probabilité:Q", format=".0%")])
    show(c, gg(ch, title, 260))


def chart_sow(c, scan_now, scan_fut, col, ytitle, title, sow_doy):
    d = pd.concat([scan_now.assign(Scénario=NOW), scan_fut.assign(Scénario=FUT)])
    base = alt.Chart(d).encode(
        x=alt.X("Semis (jour):Q", title="Date de semis (jour de l'année)",
                scale=alt.Scale(domain=[0, 365])),
        y=alt.Y(f"{col}:Q", title=ytitle), color=COL_SC,
        tooltip=["Scénario", "Date", alt.Tooltip(f"{col}:Q", format=".2f")])
    line = base.mark_line(strokeWidth=2.5, point=True)
    rule = alt.Chart(pd.DataFrame({"x": [sow_doy]})).mark_rule(
        color="#555", strokeDash=[4, 3]).encode(x="x:Q")
    show(c, gg(alt.layer(line, rule), title, 280))


def chart_tornado(c, df, kind, title):
    if kind == "eau":
        lo, hi, ref, unit = "Eau bas", "Eau haut", "Eau réf", "mm"
        order = df.sort_values("Amplitude eau", ascending=False)["Paramètre"].tolist()
    else:
        lo, hi, ref, unit = "Rend bas", "Rend haut", "Rend réf", "points de rendement"
        order = df.sort_values("Amplitude rend", ascending=False)["Paramètre"].tolist()
    rows = []
    for _, r in df.iterrows():
        k = 100 if kind != "eau" else 1
        rows.append({"Paramètre": r["Paramètre"], "Sens": "Valeur basse",
                     "Écart": (r[lo] - r[ref]) * k})
        rows.append({"Paramètre": r["Paramètre"], "Sens": "Valeur haute",
                     "Écart": (r[hi] - r[ref]) * k})
    d = pd.DataFrame(rows)
    ch = alt.Chart(d).mark_bar().encode(
        y=alt.Y("Paramètre:N", sort=order, title=None, axis=alt.Axis(labelLimit=280)),
        x=alt.X("Écart:Q", title=f"Écart par rapport à la référence ({unit})"),
        color=alt.Color("Sens:N", scale=alt.Scale(domain=["Valeur basse", "Valeur haute"],
                                                  range=[C_NOW, C_FUT])),
        tooltip=["Paramètre", "Sens", alt.Tooltip("Écart:Q", format="+.1f")])
    show(c, gg(ch, title, 330))


def chart_eto_valid(c, pm_m, pm_d, harg):
    d = pd.DataFrame({"Mois": AB, "PM mensuel (réf.)": pm_m, "PM journalier": pm_d,
                      "Hargreaves-Samani": harg})
    long = d.melt("Mois", var_name="Méthode", value_name="mm/j")
    ch = alt.Chart(long).mark_line(strokeWidth=2.5, point=True).encode(
        x=alt.X("Mois:O", sort=AB, title=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y("mm/j:Q", title="ETo (mm par jour)", scale=alt.Scale(zero=False)),
        color=alt.Color("Méthode:N", scale=alt.Scale(
            domain=["PM mensuel (réf.)", "PM journalier", "Hargreaves-Samani"],
            range=[C_NOW, C_GREEN, C_FUT])),
        tooltip=["Mois", "Méthode", alt.Tooltip("mm/j:Q", format=".2f")])
    show(c, gg(ch, "Trois estimations de l'évaporation de référence", 300))


def chart_eto_scatter(c, pm_m, harg):
    d = pd.DataFrame({"PM": pm_m, "Hargreaves": harg, "Mois": AB})
    lim = float(max(d["PM"].max(), d["Hargreaves"].max()) * 1.1)
    pts = alt.Chart(d).mark_point(filled=True, size=80, color=C_FUT).encode(
        x=alt.X("PM:Q", title="Penman-Monteith (mm/j)", scale=alt.Scale(domain=[0, lim])),
        y=alt.Y("Hargreaves:Q", title="Hargreaves-Samani (mm/j)", scale=alt.Scale(domain=[0, lim])),
        tooltip=["Mois", alt.Tooltip("PM:Q", format=".2f"), alt.Tooltip("Hargreaves:Q", format=".2f")])
    one = alt.Chart(pd.DataFrame({"x": [0, lim], "y": [0, lim]})).mark_line(
        color="#888", strokeDash=[4, 3]).encode(x="x:Q", y="y:Q")
    show(c, gg(alt.layer(one, pts), "Accord entre méthodes (ligne = égalité parfaite)", 300))


# ---------------------------------------------------------------------------
# Figures « quand irriguer »
# ---------------------------------------------------------------------------
STAGE_COL = alt.Scale(domain=sc.STAGE_NAMES, range=["#dcedc8", "#aed581", "#81c784", "#e6ce9a"])


@st.cache_data(show_spinner=False)
def _wy(setup, weather):
    """Eau à prélever et rendement pour des conduites de plus en plus économes."""
    rows = []
    r = sc.simulate(replace(setup, strategy="none"), weather)
    rows.append({"Eau": r["I_brute"], "Rendement": r["Rendement relatif"], "Conduite": "Sans irrigation"})
    for tol in (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9):
        r = sc.simulate(replace(setup, strategy="deficit", tolerance=tol), weather)
        rows.append({"Eau": r["I_brute"], "Rendement": r["Rendement relatif"],
                     "Conduite": f"Tolérance {tol:.0%}"})
    return pd.DataFrame(rows)


def explain(c, text):
    c.markdown(f"> **En clair :** {text}")


def chart_when(c, sched, df, stages, title):
    bands = df.assign(Stade=[sc.STAGE_NAMES[sc.stage_of(int(j), stages)] for j in df["Jour"]])
    bands = bands.groupby("Stade").agg(Debut=("Date", "min"), Fin=("Date", "max")).reset_index()
    rect = alt.Chart(bands).mark_rect(opacity=0.55).encode(
        x=alt.X("Debut:T", title=None, axis=alt.Axis(format="%d/%m")), x2="Fin:T",
        color=alt.Color("Stade:N", scale=STAGE_COL, legend=alt.Legend(orient="bottom", title=None)))
    bars = alt.Chart(sched).mark_bar(size=9, color=C_NOW).encode(
        x=alt.X("Date:T", title=None), y=alt.Y("Eau à prélever (mm):Q", title="Eau à prélever (mm)"),
        tooltip=["N°", alt.Tooltip("Date:T", format="%d/%m/%Y"), "Stade",
                 alt.Tooltip("Eau à prélever (mm):Q", format=".0f")])
    show(c, gg(alt.layer(rect, bars), title, 300))


def chart_tank(c, df, title):
    d = df.copy()
    d["Remplissage"] = 100 * (1 - d["Dr"] / d["TAW"].clip(lower=1e-6))
    d["Seuil"] = 100 * (1 - d["RAW"] / d["TAW"].clip(lower=1e-6))
    x = alt.X("Date:T", title=None, axis=alt.Axis(format="%d/%m"))
    area = alt.Chart(d).mark_area(opacity=0.35, color=C_RAIN, line={"color": C_RAIN}).encode(
        x=x, y=alt.Y("Remplissage:Q", title="Eau disponible dans le sol (%)",
                     scale=alt.Scale(domain=[0, 100])),
        tooltip=[alt.Tooltip("Date:T", format="%d/%m"), alt.Tooltip("Remplissage:Q", format=".0f")])
    thr = alt.Chart(d).mark_line(color=C_ETC, strokeDash=[6, 3], strokeWidth=2).encode(
        x=x, y="Seuil:Q")
    layers = [area, thr]
    ev = d[d["Irrigation"] > 0.05]
    if len(ev):
        layers.append(alt.Chart(ev).mark_rule(color=C_FUT, strokeWidth=2.5).encode(x=x))
    show(c, gg(alt.layer(*layers), title, 300))


def chart_periods(c, per_now, per_fut):
    d = pd.concat([per_now.assign(Scénario=NOW), per_fut.assign(Scénario=FUT)])
    order = list(per_now["Libellé"])
    ch = alt.Chart(d).mark_bar().encode(
        x=alt.X("Libellé:N", sort=order, title="Début de chaque tranche de 10 jours (jour/mois)",
                axis=alt.Axis(labelAngle=-45)),
        xOffset="Scénario:N", y=alt.Y("Eau à prélever (mm):Q", title="Eau à prélever (mm)"),
        color=COL_SC, tooltip=["Scénario", "Libellé", alt.Tooltip("Eau à prélever (mm):Q", format=".0f")])
    show(c, gg(ch, "Eau à prélever, par tranche de 10 jours", 300))


def chart_cum_irr(c, df_now, df_fut, eff):
    parts = []
    for name, d in ((NOW, df_now), (FUT, df_fut)):
        parts.append(pd.DataFrame({"Date": d["Date"], "mm": d["Irrigation"].cumsum() / eff,
                                   "Scénario": name}))
    ch = alt.Chart(pd.concat(parts)).mark_line(strokeWidth=2.5, interpolate="step-after").encode(
        x=alt.X("Date:T", title=None, axis=alt.Axis(format="%d/%m")),
        y=alt.Y("mm:Q", title="Eau à prélever, cumulée (mm)"), color=COL_SC,
        tooltip=["Scénario", alt.Tooltip("Date:T", format="%d/%m"), alt.Tooltip("mm:Q", format=".0f")])
    show(c, gg(ch, "Eau puisée depuis le semis (cumul)", 300))


def chart_water_yield(c, wy_now, wy_fut):
    d = pd.concat([wy_now.assign(Scénario=NOW), wy_fut.assign(Scénario=FUT)])
    base = alt.Chart(d).encode(
        x=alt.X("Eau:Q", title="Eau à prélever (mm)"),
        y=alt.Y("Rendement:Q", title="Récolte (1 = récolte maximale)", scale=alt.Scale(domain=[0, 1.05]),
                axis=alt.Axis(format="%")),
        color=COL_SC, tooltip=["Scénario", "Conduite", alt.Tooltip("Eau:Q", format=".0f"),
                               alt.Tooltip("Rendement:Q", format=".0%")])
    show(c, gg(alt.layer(base.mark_line(strokeWidth=2.5), base.mark_point(filled=True, size=70)),
               "Quelle récolte pour quelle quantité d'eau ?", 320))


def sched_for(setup, weather):
    """Calendrier : si l'utilisateur a choisi « sans irrigation », on montre l'irrigation complète."""
    s2 = setup if setup.strategy != "none" else replace(setup, strategy="full")
    res, df = _daily(s2, weather)
    return s2, res, df, sc.schedule(df, s2)


def plain_top(clim, inp, setup, d_t, d_p, area_ha):
    """Réponse en clair, tout en haut de la page."""
    w_now = _weather(clim, setup, 0.0, 0.0)
    w_fut = _weather(clim, setup, float(d_t), float(d_p))
    rp, rf = sc.run_strategies(setup, w_now)
    rpf, rff = sc.run_strategies(setup, w_fut)
    code, title, text = sc.verdict(rp, rf)
    bg, bd = {"non": ("#e8f5e9", "#2e7d32"), "parfois": ("#fff8e1", "#f9a825"),
              "oui": ("#e3f2fd", "#1565c0")}[code]
    st.markdown(
        f'<div style="background:{bg};border-left:8px solid {bd};padding:14px 18px;'
        f'border-radius:6px;color:#222"><div style="font-size:0.85rem;color:#555">'
        f'Faut-il irriguer cette culture ?</div><div style="font-size:1.5rem;font-weight:700">'
        f'{title}</div><div style="margin-top:6px">{text}</div></div>', unsafe_allow_html=True)

    s2, res, df, sched = sched_for(setup, w_now)
    s2f, resf, dff, schedf = sched_for(setup, w_fut)
    k = st.columns(4)
    k[0].metric("Eau à puiser sur tout le cycle", f"{res['I_brute']:.0f} mm",
                f"{res['I_brute']:.0f} litres par m²", delta_color="off")
    k[1].metric(f"Pour votre champ ({fmt_ha(area_ha)} ha)", f"{res['I_brute'] * 10 * area_ha:,.0f} m³".replace(",", " "),
                sc.water_equiv(res['I_brute'] * 10 * area_ha),
                delta_color="off")
    if len(sched):
        itv = sc.usual_interval(sched)
        k[2].metric("Premier arrosage", fmt_date(sched["Date"].iloc[0]),
                    f"{len(sched)} arrosages en tout", delta_color="off")
        k[3].metric("Rythme habituel", f"tous les {itv:.0f} jours" if itv else "un seul apport",
                    f"environ {sched['Eau à prélever (mm)'].median():.0f} mm à chaque fois",
                    delta_color="off")
    else:
        k[2].metric("Premier arrosage", "aucun", "la pluie suffit", delta_color="off")
        k[3].metric("Rythme habituel", "sans objet", delta_color="off")
    diff = resf["I_brute"] - res["I_brute"]
    if abs(diff) >= 1:
        st.caption(f"Dans le climat futur choisi, il faudrait {resf['I_brute']:.0f} mm "
                   f"({diff:+.0f} mm) et {len(schedf)} arrosages. "
                   + ("Calendrier calculé pour une irrigation complète." if setup.strategy == "none"
                      else ""))
    if inp["crop"] == "Riz":
        st.warning("Le riz de bas-fond cultivé en eau stagnante a besoin d'une lame d'eau "
                   "permanente : ce modèle ne la prend pas en compte (il suppose un sol "
                   "non inondé). Lisez le résultat comme un ordre de grandeur.")
    st.caption("Détail et figures plus bas, dans « Analyse détaillée ». Ce sont des estimations : "
               "vérifiez toujours l'humidité réelle du sol avant d'arroser.")


# ---------------------------------------------------------------------------
# Rendu principal
# ---------------------------------------------------------------------------
def render(clim, base, fut, inp, setup, d_t, d_p, area_ha=1.0):
    """Affiche l'analyse avancée et renvoie un dictionnaire de résultats pour le PDF."""
    st.header("Analyse détaillée : quand irriguer, combien d'eau, quels risques")
    st.caption("Chaque onglet répond à une question simple. Sous chaque graphique, la phrase "
               "« En clair » explique comment le lire. Les mots techniques sont expliqués dans "
               "l'onglet « Méthodes et références ».")

    with st.expander("Réglages de l'analyse (nombre de simulations, variabilité des pluies)"):
        c1, c2, c3, c4 = st.columns(4)
        n_mc = c1.slider("Nombre de simulations", 100, 1000, 300, 50,
                         help="Plus il est grand, plus le résultat est stable (mais plus lent).")
        rain_cv = c2.slider("Irrégularité des pluies (%)", 10, 60, 30, 5,
                            help="Plus la valeur est forte, plus les pluies varient d'une année à l'autre.") / 100
        eto_cv = c3.slider("Incertitude sur l'évaporation (%)", 0, 20, 8, 1) / 100
        kc_cv = c4.slider("Incertitude sur la plante (%)", 0, 20, 8, 1) / 100

    w_now = _weather(clim, setup, 0.0, 0.0)
    w_fut = _weather(clim, setup, float(d_t), float(d_p))
    res_now, df_now = _daily(setup, w_now)
    res_fut, df_fut = _daily(setup, w_fut)
    rp_now, rf_now = sc.run_strategies(setup, w_now)
    rp_fut, rf_fut = sc.run_strategies(setup, w_fut)
    label = sc.STRATEGIES[setup.strategy]
    s2, res_c_now, df_c_now, sch_now = sched_for(setup, w_now)
    _, res_c_fut, df_c_fut, sch_fut = sched_for(setup, w_fut)
    per_now, per_fut = sc.periods(df_c_now, s2), sc.periods(df_c_fut, s2)

    eto_a_now, eto_a_fut = float(w_now.eto.sum()), float(w_fut.eto.sum())
    ai_now, cl_now = sc.aridity_index(clim, eto_a_now)
    clim_fut = clim.assign(**{"Pluie (mm)": clim["Pluie (mm)"] * (1 + d_p / 100)})
    ai_fut, cl_fut = sc.aridity_index(clim_fut, eto_a_fut)

    mc_now = _mc(setup, clim, 0.0, 0.0, n_mc, rain_cv, eto_cv, kc_cv)
    mc_fut = _mc(setup, clim, float(d_t), float(d_p), n_mc, rain_cv, eto_cv, kc_cv)

    start_label = fmt_date(sc.start_date(setup))
    code, vtitle, vtext = sc.verdict(rp_now, rf_now)
    out = {"label": label, "start": start_label, "area_ha": float(area_ha),
           "daily": {NOW: df_now, FUT: df_fut},
           "verdict": {"code": code, "title": vtitle, "text": vtext},
           "schedule": {NOW: sch_now, FUT: sch_fut},
           "sched_label": sc.STRATEGIES[s2.strategy],
           "interval": sc.usual_interval(sch_now),
           "eau_now": float(res_c_now["I_brute"]), "eau_fut": float(res_c_fut["I_brute"]),
           "periods": {NOW: per_now, FUT: per_fut}, "stages": setup.stages}

    (t_when, t_water, t_soil, t_yield, t_risk, t_sow, t_sens, t_check,
     t_meth) = st.tabs(["Quand irriguer ?", "Combien d'eau ?", "Eau du sol",
                        "Récolte attendue", "Et si l'année est sèche ?", "Quand semer ?",
                        "Ce qui compte le plus", "Contrôle des calculs",
                        "Méthodes et références"])

    # ---------- Quand irriguer ? ----------
    with t_when:
        which = st.radio("Climat à afficher", [NOW, FUT], horizontal=True, key="adv_when")
        sch = sch_now if which == NOW else sch_fut
        dfx = df_c_now if which == NOW else df_c_fut
        st.caption(f"Calendrier calculé pour : {sc.STRATEGIES[s2.strategy].lower()}. "
                   f"Semis le {start_label}.")
        if sch.empty:
            st.success("Aucun arrosage nécessaire dans ce scénario : la pluie et l'eau déjà "
                       "présente dans le sol suffisent.")
        else:
            itv = sc.usual_interval(sch)
            tot = float(sch["Eau à prélever (mm)"].sum())
            m = st.columns(4)
            m[0].metric("Premier arrosage", fmt_date(sch["Date"].iloc[0]))
            m[1].metric("Dernier arrosage", fmt_date(sch["Date"].iloc[-1]))
            m[2].metric("Nombre d'arrosages", f"{len(sch)}")
            m[3].metric("Eau totale à puiser", f"{tot:.0f} mm",
                        f"{tot * 10 * area_ha:,.0f} m³ pour {fmt_ha(area_ha)} ha".replace(",", " "),
                        delta_color="off")
            explain(st, "chaque barre du premier graphique est un arrosage : sa date, et la "
                        "quantité d'eau à puiser. Les couleurs de fond montrent le stade de la "
                        "culture. Les arrosages tombent surtout en pleine croissance, quand la "
                        "plante boit le plus.")
            a, b = st.columns(2)
            safe(a, chart_when, sch, dfx, setup.stages, "Les arrosages, date par date")
            safe(b, chart_tank, dfx, "Le « réservoir » d'eau du sol")
            explain(b, "la zone bleue est l'eau disponible pour la plante. Quand elle descend "
                       "sous la ligne orange, la plante souffre de la soif : on arrose (trait "
                       "orange vertical) pour remplir le réservoir.")
            a, b = st.columns(2)
            safe(a, chart_periods, per_now, per_fut)
            safe(b, chart_cum_irr, df_c_now, df_c_fut, s2.eff)
            explain(a, "pour s'organiser : combien d'eau prévoir dans chaque période de 10 jours. "
                       "Les périodes sans barre sont celles où la pluie suffit.")

            st.subheader("Le calendrier, ligne par ligne")
            tab = sch.copy()
            tab["Date"] = tab["Date"].dt.strftime("%d/%m/%Y")
            tab[f"Pour {fmt_ha(area_ha)} ha (m³)"] = sch["m³ par hectare"] * area_ha
            cols = ["N°", "Date", "Stade", "Eau à prélever (mm)", "m³ par hectare",
                    f"Pour {fmt_ha(area_ha)} ha (m³)", "Eau restante dans le sol avant (%)"]
            st.dataframe(tab[cols].round(1), width="stretch", hide_index=True)
            st.download_button("Télécharger le calendrier (CSV)",
                               tab[cols].round(2).to_csv(index=False).encode("utf-8"),
                               "calendrier_irrigation.csv", "text/csv")
            dose = float(sch["Eau à prélever (mm)"].median())
            rule = (f"arrosez environ tous les **{itv:.0f} jours** en pleine saison, avec "
                    f"**{dose:.0f} litres par m²** (= {dose:.0f} mm) à chaque fois. "
                    if itv else f"un seul apport d'environ **{dose:.0f} litres par m²** suffit. ")
            st.info("**Règle simple à retenir :** " + rule +
                    "Si une grosse pluie tombe (plus de 10 mm), repoussez l'arrosage de quelques "
                    "jours. Avant d'arroser, vérifiez avec les doigts : si la terre est encore "
                    "fraîche à 10 cm de profondeur, attendez.")
            st.caption("1 mm d'eau = 1 litre par m² = 10 m³ par hectare. 1 m³ = 1 000 litres = "
                       "50 bidons de 20 litres.")

    # ---------- Combien d'eau ? ----------
    with t_water:
        k = st.columns(4)
        k[0].metric("Indice d'aridité, aujourd'hui", f"{ai_now:.2f}", cl_now, delta_color="off")
        k[1].metric("Indice d'aridité, futur", f"{ai_fut:.2f}", cl_fut, delta_color="off")
        k[2].metric("Récolte sans irrigation, aujourd'hui", f"{rp_now['Rendement relatif']:.0%}")
        k[3].metric("Récolte sans irrigation, futur", f"{rp_fut['Rendement relatif']:.0%}",
                    f"{(rp_fut['Rendement relatif'] - rp_now['Rendement relatif']) * 100:+.0f} points",
                    delta_color="normal")
        explain(st, "l'indice d'aridité compare la pluie de l'année à l'eau que l'air peut "
                    "évaporer. Plus il est bas, plus le climat est sec. « Récolte » = part de la "
                    "récolte maximale obtenue (100 % = aucun manque d'eau).")
        rows = [
            ("Besoin de la culture (mm)", res_now["ETc"], res_fut["ETc"]),
            ("Eau réellement consommée sans irrigation (mm)", rp_now["ETa"], rp_fut["ETa"]),
            ("Part du besoin couvert sans irrigation", rp_now["ETa/ETc"], rp_fut["ETa/ETc"]),
            ("Jours où la plante a soif, sans irrigation", rp_now["Jours de stress"],
             rp_fut["Jours de stress"]),
            ("Récolte sans irrigation (% du maximum)", rp_now["Rendement relatif"],
             rp_fut["Rendement relatif"]),
            ("Eau à faire arriver aux racines, irrigation complète (mm)", rf_now["I_net"], rf_fut["I_net"]),
            ("Eau à puiser, irrigation complète (mm)", rf_now["I_brute"], rf_fut["I_brute"]),
            ("Eau à puiser, stratégie choisie (mm)", res_now["I_brute"], res_fut["I_brute"]),
            ("Récolte, stratégie choisie (% du maximum)", res_now["Rendement relatif"],
             res_fut["Rendement relatif"]),
            ("Eau perdue en profondeur (mm)", rp_now["Drainage"], rp_fut["Drainage"]),
        ]
        tab = pd.DataFrame(rows, columns=["Indicateur", NOW, FUT]).set_index("Indicateur")
        st.dataframe(tab.style.format("{:.2f}"), width="stretch")
        out["summary"] = tab
        cmp_rows = pd.DataFrame({
            "Modèle": ["Rapide (mois par mois)", "Détaillé (jour par jour)"],
            NOW: [float(base["Besoin brut (mm)"][base["ETc (mm)"] > 0].sum()), rf_now["I_brute"]],
            FUT: [float(fut["Besoin brut (mm)"][fut["ETc (mm)"] > 0].sum()), rf_fut["I_brute"]],
        }).set_index("Modèle")
        st.subheader("Les deux méthodes donnent-elles le même ordre de grandeur ?")
        st.dataframe(cmp_rows.style.format("{:.0f}"), width="stretch")
        explain(st, "la méthode rapide ignore l'eau déjà stockée dans le sol et le moment des "
                    "pluies. Si les deux chiffres sont proches, le résultat est solide ; s'ils "
                    "sont très différents, fiez-vous à la méthode détaillée.")
        if inp["crop"] in sc.KY_UNCERTAIN:
            st.warning("La sensibilité au manque d'eau de cette culture est mal documentée : "
                       "lisez la récolte attendue comme un ordre de grandeur.")

    # ---------- Eau du sol ----------
    with t_soil:
        which2 = st.radio("Climat à afficher", [NOW, FUT], horizontal=True, key="adv_which")
        dfx = df_now if which2 == NOW else df_fut
        st.caption(f"Conduite : {label}. Semis le {start_label}. Les pluies du mois sont "
                   "réparties en journées de pluie (voir Méthodes).")
        a, b = st.columns(2)
        safe(a, chart_depletion, dfx, f"Eau manquante dans le sol ({which2.lower()})")
        safe(b, chart_eta, dfx, "Ce que la plante voudrait boire et ce qu'elle boit")
        explain(a, "plus la zone bleue est haute, plus le sol est sec. Au-dessus de la ligne "
                   "orange, la plante manque d'eau.")
        explain(b, "l'écart entre les deux courbes, c'est le manque d'eau : la plante ferme ses "
                   "pores pour économiser l'eau, ce qui freine sa croissance.")
        a, b = st.columns(2)
        safe(a, chart_ks, dfx, "Confort hydrique de la plante (1 = tout va bien)")
        safe(b, chart_flows, res_now, res_fut)
        explain(a, "1 = la plante a assez d'eau ; plus la courbe descend, plus elle souffre.")
        explain(b, "d'où vient l'eau et où elle va : la pluie, l'irrigation, et ce qui est perdu "
                   "(drainage en profondeur, ruissellement).")
        safe(st, chart_cumul, df_now, df_fut)
        with st.expander("Voir le tableau jour par jour"):
            show_df = dfx.drop(columns=["Jour"]).copy()
            show_df["Date"] = show_df["Date"].dt.strftime("%d/%m/%Y")
            st.dataframe(show_df.round(2), width="stretch")
            st.download_button("Télécharger le bilan jour par jour (CSV)",
                               show_df.round(3).to_csv(index=False).encode("utf-8"),
                               "bilan_journalier.csv", "text/csv")

    # ---------- Récolte attendue ----------
    with t_yield:
        st.write("La « récolte attendue » est exprimée en part de la récolte maximale (celle "
                 "d'une culture qui ne manque jamais d'eau). Elle suit la relation de la FAO : "
                 "plus la plante manque d'eau, plus la récolte baisse, au rythme de "
                 f"**Ky = {setup.ky:.2f}** pour {inp['crop']}.")
        yd = pd.DataFrame({
            "Scénario": [NOW, FUT, NOW, FUT, NOW, FUT],
            "Conduite": ["Sans irrigation"] * 2 + ["Irrigation complète"] * 2 + [label] * 2,
            "Rendement relatif": [rp_now["Rendement relatif"], rp_fut["Rendement relatif"],
                                  rf_now["Rendement relatif"], rf_fut["Rendement relatif"],
                                  res_now["Rendement relatif"], res_fut["Rendement relatif"]]})
        yd = yd.drop_duplicates(["Scénario", "Conduite"])

        def chart_yield(c):
            ch = alt.Chart(yd).mark_bar().encode(
                x=alt.X("Conduite:N", title=None, axis=alt.Axis(labelAngle=0, labelLimit=220)),
                xOffset="Scénario:N",
                y=alt.Y("Rendement relatif:Q", title="Récolte (% du maximum)",
                        scale=alt.Scale(domain=[0, 1.05]), axis=alt.Axis(format="%")),
                color=COL_SC, tooltip=["Scénario", "Conduite",
                                       alt.Tooltip("Rendement relatif:Q", format=".0%")])
            show(c, gg(ch, "Récolte attendue selon la conduite de l'eau", 320))

        a, b = st.columns(2)
        safe(a, chart_yield)
        ks_long = pd.concat([df_now[["Jour", "Ks"]].assign(Scénario=NOW),
                             df_fut[["Jour", "Ks"]].assign(Scénario=FUT)])

        def chart_ks_cycle(c):
            ch = alt.Chart(ks_long).mark_line(strokeWidth=2.5).encode(
                x=alt.X("Jour:Q", title="Jours après le semis"),
                y=alt.Y("Ks:Q", title="Confort hydrique", scale=alt.Scale(domain=[0, 1])),
                color=COL_SC, tooltip=["Scénario", "Jour", alt.Tooltip("Ks:Q", format=".2f")])
            show(c, gg(ch, "La plante a-t-elle soif ? (conduite choisie)", 320))
        safe(b, chart_ks_cycle)
        explain(a, "sans irrigation, la récolte peut chuter ; avec une irrigation complète elle "
                   "reste proche du maximum.")
        wy_now, wy_fut = _wy(setup, w_now), _wy(setup, w_fut)
        safe(st, chart_water_yield, wy_now, wy_fut)
        explain(st, "chaque point est une façon de conduire l'eau, de « aucune irrigation » (à "
                    "gauche) à « irrigation complète » (à droite). La courbe aide à choisir : "
                    "si elle devient presque plate vers la droite, l'eau supplémentaire apporte "
                    "peu de récolte en plus.")
        st.caption("Sensibilité Ky d'après la FAO (1979), valeur moyenne sur le cycle entier. "
                   "Une sensibilité plus forte à la floraison n'est pas modélisée.")

    # ---------- Et si l'année est sèche ? ----------
    with t_risk:
        st.write(f"Nous simulons {n_mc} années différentes pour chaque climat, avec des pluies "
                 f"plus ou moins irrégulières (irrégularité {rain_cv:.0%}), et une incertitude "
                 f"sur l'évaporation ({eto_cv:.0%}) et sur la plante ({kc_cv:.0%}). Les mêmes "
                 "années tirées au hasard servent aux deux climats pour une comparaison juste.")
        rows = []
        for name, m in ((NOW, mc_now), (FUT, mc_fut)):
            pi = sc.percentiles(m["I_brute"])
            py = sc.percentiles(m["Rendement pluvial"])
            rows.append({"Climat": name,
                         "Année favorable : eau à puiser (mm)": pi["P10"],
                         "Année moyenne": pi["P50"], "Année défavorable": pi["P90"],
                         "Récolte sans irrigation, année favorable": py["P90"],
                         "Récolte, année moyenne": py["P50"],
                         "Récolte, année défavorable": py["P10"],
                         "Chance qu'il faille irriguer": float((m["I_brute"] > 20).mean()),
                         "Chance de perdre plus de 10 % de récolte sans irriguer":
                             float((m["Rendement pluvial"] < 0.9).mean())})
        mc_tab = pd.DataFrame(rows).set_index("Climat")
        st.dataframe(mc_tab.style.format("{:.2f}"), width="stretch")
        out["mc"] = mc_tab
        a, b = st.columns(2)
        safe(a, chart_hist, mc_now, mc_fut, "I_brute", "Eau à puiser (mm)",
             "Quelle quantité d'eau selon les années ?")
        safe(b, chart_ecdf, mc_now, mc_fut, "I_brute", "Eau à puiser (mm)",
             "Probabilité de ne pas dépasser une quantité d'eau")
        explain(a, "chaque barre compte les années où il a fallu cette quantité d'eau. Plus "
                   "l'histogramme est étalé, plus l'incertitude est grande.")
        explain(b, "lisez : « une fois sur N, la quantité d'eau ne dépasse pas telle valeur ». "
                   "Pour être tranquille 9 années sur 10, prévoyez la valeur lue à 90 %.")
        a, b = st.columns(2)
        safe(a, chart_hist, mc_now, mc_fut, "Rendement pluvial", "Récolte (1 = maximum)",
             "Quelle récolte sans irrigation selon les années ?")
        safe(b, chart_ecdf, mc_now, mc_fut, "Rendement pluvial", "Récolte (1 = maximum)",
             "Probabilité d'obtenir au plus telle récolte")
        explain(st, "pour dimensionner une réserve d'eau ou une pompe, ne vous basez pas sur "
                    "l'année moyenne : prenez l'année défavorable.")

    # ---------- Quand semer ? ----------
    with t_sow:
        step = st.select_slider("Pas de calcul (jours)", options=[5, 7, 10, 15, 20], value=10,
                                key="adv_step")
        scan_now = _scan(setup, w_now, step)
        scan_fut = _scan(setup, w_fut, step)
        best_n = scan_now.loc[scan_now["Rendement pluvial"].idxmax()]
        best_f = scan_fut.loc[scan_fut["Rendement pluvial"].idxmax()]
        low_n = scan_now.loc[scan_now["Eau à prélever"].idxmin()]
        low_f = scan_fut.loc[scan_fut["Eau à prélever"].idxmin()]
        m = st.columns(4)
        m[0].metric("Meilleure date sans irrigation, aujourd'hui", best_n["Date"],
                    f"récolte {best_n['Rendement pluvial']:.0%}", delta_color="off")
        m[1].metric("Meilleure date sans irrigation, futur", best_f["Date"],
                    f"récolte {best_f['Rendement pluvial']:.0%}", delta_color="off")
        m[2].metric("Date qui économise le plus d'eau, aujourd'hui", low_n["Date"],
                    f"{low_n['Eau à prélever']:.0f} mm à puiser", delta_color="off")
        m[3].metric("Date qui économise le plus d'eau, futur", low_f["Date"],
                    f"{low_f['Eau à prélever']:.0f} mm à puiser", delta_color="off")
        out["sow"] = {"best_now": best_n["Date"], "best_fut": best_f["Date"],
                      "low_now": low_n["Date"], "low_fut": low_f["Date"],
                      "y_now": float(best_n["Rendement pluvial"]),
                      "y_fut": float(best_f["Rendement pluvial"])}
        a, b = st.columns(2)
        safe(a, chart_sow, scan_now, scan_fut, "Rendement pluvial", "Récolte (1 = maximum)",
             "Récolte sans irrigation selon la date de semis", setup.plant_doy)
        safe(b, chart_sow, scan_now, scan_fut, "Eau à prélever", "Eau à puiser (mm)",
             "Eau à puiser selon la date de semis", setup.plant_doy)
        explain(st, "chaque point est une date de semis possible. Cherchez les dates où la "
                    "courbe de récolte est haute et celle de l'eau à puiser est basse. Le trait "
                    "vertical gris est votre date actuelle. Le calcul utilise une année "
                    "« moyenne » : voir l'onglet sur l'année sèche pour le risque.")

    # ---------- Ce qui compte le plus ----------
    with t_sens:
        sens = _sens(setup, clim, float(d_t), float(d_p))
        st.write("On fait varier chaque paramètre un par un (dans une plage réaliste) pour voir "
                 "lesquels changent le plus le résultat, dans le climat futur choisi.")
        if sens["Amplitude eau"].max() < 1 and sens["Amplitude rend"].max() < 0.005:
            st.info("Aucune sensibilité visible : la pluie couvre largement les besoins à cette "
                    "date de semis. Essayez un semis en saison sèche.")
        a, b = st.columns(2)
        safe(a, chart_tornado, sens, "eau", "Ce qui change la quantité d'eau à puiser")
        safe(b, chart_tornado, sens, "rend", "Ce qui change la récolte sans irrigation")
        explain(st, "plus une barre est longue, plus ce paramètre pèse sur le résultat. Bleu = "
                    "valeur basse du paramètre, orange = valeur haute. Concentrez-vous sur les "
                    "barres les plus longues : ce sont celles qu'il faut mesurer ou piloter "
                    "avec soin.")
        out["sens"] = sens

    # ---------- Contrôle des calculs ----------
    with t_check:
        pm_m = np.array([cwr.eto_daily(setup.lat, setup.alt, i,
                                       *[float(x) for x in clim.iloc[i][cwr.COLS[:5]]])
                         for i in range(12)])
        pm_d = np.array([w_now.eto[cwr.CUM[i]:cwr.CUM[i] + cwr.DAYS[i]].mean()
                         for i in range(12)])
        harg = sc.eto_hargreaves_monthly(clim, setup.lat)
        ag_d, ag_h = sc.agreement(pm_m, pm_d), sc.agreement(pm_m, harg)
        a, b = st.columns(2)
        safe(a, chart_eto_valid, pm_m, pm_d, harg)
        safe(b, chart_eto_scatter, pm_m, harg)
        explain(st, "pour vérifier que les calculs tiennent la route, on estime l'évaporation de "
                    "l'air de trois façons. Si les courbes se suivent, les données météo sont "
                    "plausibles ; un grand écart signale une donnée à revérifier.")
        met = pd.DataFrame({"Calcul jour par jour comparé au calcul mensuel": ag_d,
                            "Formule simple (température seule) comparée au calcul mensuel": ag_h})
        st.dataframe(met.style.format("{:.3f}"), width="stretch")
        out["eto_check"] = {"rmse_day": ag_d["RMSE (mm/j)"], "r2_day": ag_d["R²"],
                            "rmse_harg": ag_h["RMSE (mm/j)"], "r2_harg": ag_h["R²"],
                            "bias_harg": ag_h["Biais (mm/j)"]}

    with t_meth:
        render_methods(setup)

    out["aridity"] = {"now": (ai_now, cl_now), "fut": (ai_fut, cl_fut)}
    out["n_mc"] = n_mc
    return out


def render_methods(setup):
    st.subheader("Chaîne de calcul")
    st.markdown("**1. Évaporation de référence.** FAO-56 Penman-Monteith, calculée chaque jour "
                "à partir du climat mensuel interpolé linéairement entre les milieux de mois.")
    st.latex(r"ET_o=\frac{0{,}408\,\Delta\,(R_n-G)+\gamma\,\frac{900}{T+273}\,u_2\,(e_s-e_a)}"
             r"{\Delta+\gamma\,(1+0{,}34\,u_2)}")
    st.markdown("**2. Besoin de la culture.** Coefficient cultural simple par stades.")
    st.latex(r"ET_c=K_c\,ET_o")
    st.markdown("**3. Bilan hydrique de la zone racinaire** (FAO-56, chap. 8). La profondeur "
                "racinaire croît linéairement jusqu'à la fin du développement ; la fraction "
                "épuisable est corrigée selon le besoin (p = p₀ + 0,04 (5 − ETc)).")
    st.latex(r"D_{r,i}=D_{r,i-1}-(P_i-RO_i)-I_i+ET_{a,i}+DP_i,\qquad 0\le D_r\le TAW")
    st.latex(r"TAW=1000\,(\theta_{FC}-\theta_{WP})\,Z_r,\qquad RAW=p\,TAW")
    st.latex(r"K_s=\begin{cases}1 & D_r\le RAW\\[2pt]\dfrac{TAW-D_r}{(1-p)\,TAW} & D_r>RAW\end{cases}"
             r"\qquad ET_a=K_s\,K_c\,ET_o")
    st.markdown("**4. Rendement.** Relation linéaire de Doorenbos et Kassam (FAO-33).")
    st.latex(r"1-\frac{Y_a}{Y_m}=K_y\left(1-\frac{ET_a}{ET_c}\right)")
    st.markdown("**5. Incertitude.** Monte-Carlo : facteur de pluie mensuel de loi gamma "
                "(moyenne 1, coefficient de variation réglable), jours et hauteurs de pluie "
                "tirés au hasard à somme mensuelle conservée, erreur lognormale sur l'ETo, "
                "erreur normale sur le Kc. Graine fixe : résultats reproductibles.")
    st.markdown("**6. Sensibilité.** Variation d'un paramètre à la fois autour de la référence.")
    st.markdown("**7. Scénarios climatiques.** Méthode des différences (delta change) : une "
                "hausse de température et une variation relative de pluie appliquées à tous "
                "les mois. Ce ne sont pas des projections régionales.")

    st.subheader("Hypothèses importantes")
    st.markdown(
        "- Les pluies mensuelles sont découpées en événements journaliers synthétiques (hauteur "
        "moyenne d'un jour de pluie : 8 mm). Les résultats « moyens » utilisent des événements "
        "réguliers ; l'onglet Incertitude utilise des événements aléatoires.\n"
        "- Le sol est homogène ; le ruissellement est une part fixe de la pluie "
        f"({setup.rof:.0%} ici) ; la remontée capillaire est ignorée.\n"
        "- Kc simple : l'évaporation du sol nu après une pluie n'est pas séparée de la "
        "transpiration (le Kc initial en tient compte en moyenne).\n"
        "- Pas d'effet du CO₂, de la salinité, de la fertilité, des maladies ni de la "
        "température sur le développement de la plante : la durée du cycle est fixe.\n"
        "- Le facteur Ky est une moyenne sur le cycle ; il ne distingue pas les périodes "
        "sensibles (floraison). La relation est linéaire et approximative pour les "
        "déficits forts.\n"
        "- Une irrigation est déclenchée dès que l'épuisement atteint le seuil, sans limite de "
        "débit ni d'intervalle minimal entre apports.")

    st.subheader("Ce que la validation montre, et ce qu'elle ne montre pas")
    st.markdown(
        "Le calcul journalier est comparé au calcul mensuel (contrôle interne) et la "
        "formule de Hargreaves-Samani sert de test de plausibilité de l'ETo. **Aucune "
        "comparaison avec des mesures de terrain** (humidité du sol, rendement observé) "
        "n'est faite : sans calibration locale, il faut lire les résultats comme des ordres "
        "de grandeur raisonnés, pas comme des prévisions.")

    st.subheader("Références")
    st.markdown(
        "- Allen, R.G., Pereira, L.S., Raes, D., Smith, M. (1998). *Crop evapotranspiration: "
        "guidelines for computing crop water requirements.* FAO Irrigation and Drainage Paper 56.\n"
        "- Doorenbos, J., Kassam, A.H. (1979). *Yield response to water.* FAO Irrigation and "
        "Drainage Paper 33.\n"
        "- Steduto, P., Hsiao, T.C., Fereres, E., Raes, D. (2012). *Crop yield response to "
        "water.* FAO Irrigation and Drainage Paper 66 (modèle AquaCrop).\n"
        "- Hargreaves, G.H., Samani, Z.A. (1985). Reference crop evapotranspiration from "
        "temperature. *Applied Engineering in Agriculture* 1(2): 96-99.\n"
        "- Saltelli, A. et al. (2008). *Global Sensitivity Analysis: The Primer.* Wiley "
        "(pour aller au-delà de l'analyse un paramètre à la fois).\n"
        "- Données climatiques : NASA POWER (https://power.larc.nasa.gov).")
