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
# Rendu principal
# ---------------------------------------------------------------------------
def render(clim, base, fut, inp, setup, d_t, d_p):
    """Affiche l'analyse avancée et renvoie un dictionnaire de résultats pour le PDF."""
    st.header("Analyse avancée (niveau recherche)")
    st.caption("Modèle journalier du bilan hydrique du sol (FAO-56), réponse du rendement à "
               "l'eau (FAO-33), incertitude, sensibilité et validation. Les méthodes et leurs "
               "limites sont décrites dans l'onglet « Méthodes et références ».")

    with st.expander("Réglages de l'analyse (incertitude, taille de l'échantillon)"):
        c1, c2, c3, c4 = st.columns(4)
        n_mc = c1.slider("Simulations Monte-Carlo", 100, 1000, 300, 50)
        rain_cv = c2.slider("Variabilité des pluies (CV, %)", 10, 60, 30, 5) / 100
        eto_cv = c3.slider("Incertitude sur l'ETo (%)", 0, 20, 8, 1) / 100
        kc_cv = c4.slider("Incertitude sur le Kc (%)", 0, 20, 8, 1) / 100

    w_now = _weather(clim, setup, 0.0, 0.0)
    w_fut = _weather(clim, setup, float(d_t), float(d_p))
    res_now, df_now = _daily(setup, w_now)
    res_fut, df_fut = _daily(setup, w_fut)
    rp_now, rf_now = sc.run_strategies(setup, w_now)
    rp_fut, rf_fut = sc.run_strategies(setup, w_fut)
    label = sc.STRATEGIES[setup.strategy]

    eto_a_now, eto_a_fut = float(w_now.eto.sum()), float(w_fut.eto.sum())
    ai_now, cl_now = sc.aridity_index(clim, eto_a_now)
    clim_fut = clim.assign(**{"Pluie (mm)": clim["Pluie (mm)"] * (1 + d_p / 100)})
    ai_fut, cl_fut = sc.aridity_index(clim_fut, eto_a_fut)

    mc_now = _mc(setup, clim, 0.0, 0.0, n_mc, rain_cv, eto_cv, kc_cv)
    mc_fut = _mc(setup, clim, float(d_t), float(d_p), n_mc, rain_cv, eto_cv, kc_cv)

    start_doy_label = fmt_date(sc.start_date(setup))
    out = {"label": label, "start": start_doy_label,
           "daily": {NOW: df_now, FUT: df_fut}}

    tabs = st.tabs(["Synthèse", "Bilan journalier", "Rendement", "Incertitude",
                    "Date de semis", "Sensibilité", "ETo et validation",
                    "Méthodes et références"])

    # ---------- Synthèse ----------
    with tabs[0]:
        k = st.columns(4)
        k[0].metric("Indice d'aridité, aujourd'hui", f"{ai_now:.2f}", cl_now, delta_color="off")
        k[1].metric("Indice d'aridité, futur", f"{ai_fut:.2f}", cl_fut, delta_color="off")
        k[2].metric("Rendement relatif (pluvial), aujourd'hui", f"{rp_now['Rendement relatif']:.0%}")
        k[3].metric("Rendement relatif (pluvial), futur", f"{rp_fut['Rendement relatif']:.0%}",
                    f"{(rp_fut['Rendement relatif'] - rp_now['Rendement relatif']) * 100:+.0f} points",
                    delta_color="normal")
        rows = [
            ("Besoin de la culture ETc (mm)", res_now["ETc"], res_fut["ETc"]),
            ("Eau consommée ETa, sans irrigation (mm)", rp_now["ETa"], rp_fut["ETa"]),
            ("ETa / ETc, sans irrigation", rp_now["ETa/ETc"], rp_fut["ETa/ETc"]),
            ("Jours de stress hydrique, sans irrigation", rp_now["Jours de stress"],
             rp_fut["Jours de stress"]),
            ("Rendement relatif, sans irrigation", rp_now["Rendement relatif"],
             rp_fut["Rendement relatif"]),
            ("Eau nette à apporter, irrigation complète (mm)", rf_now["I_net"], rf_fut["I_net"]),
            ("Eau à prélever, irrigation complète (mm)", rf_now["I_brute"], rf_fut["I_brute"]),
            (f"Eau à prélever, stratégie choisie (mm)", res_now["I_brute"], res_fut["I_brute"]),
            (f"Rendement relatif, stratégie choisie", res_now["Rendement relatif"],
             res_fut["Rendement relatif"]),
            ("Drainage profond perdu (mm)", rp_now["Drainage"], rp_fut["Drainage"]),
        ]
        tab = pd.DataFrame(rows, columns=["Indicateur", NOW, FUT]).set_index("Indicateur")
        st.dataframe(tab.style.format("{:.2f}"), width="stretch")
        out["summary"] = tab

        cmp_rows = pd.DataFrame({
            "Modèle": ["Mensuel simplifié (pluie efficace SCS)", "Journalier (bilan du sol)"],
            NOW: [float(base["Besoin brut (mm)"][base["ETc (mm)"] > 0].sum()), rf_now["I_brute"]],
            FUT: [float(fut["Besoin brut (mm)"][fut["ETc (mm)"] > 0].sum()), rf_fut["I_brute"]],
        }).set_index("Modèle")
        st.subheader("Comparaison des deux modèles : eau à prélever (mm)")
        st.dataframe(cmp_rows.style.format("{:.0f}"), width="stretch")
        st.caption("Le modèle mensuel ignore la réserve d'eau du sol et la distribution de la "
                   "pluie dans le temps ; l'écart mesure ce que ces deux effets changent. Si les "
                   "deux modèles donnent le même ordre de grandeur, le résultat est robuste.")

        if rf_now["I_brute"] < 1 and rf_fut["I_brute"] < 1:
            st.success("Dans ces hypothèses, la pluie et la réserve d'eau du sol suffisent : "
                       "aucune irrigation n'est nécessaire, aujourd'hui comme dans le futur.")
        else:
            st.info(f"Stratégie étudiée : **{label}**. Eau à prélever : "
                    f"**{res_now['I_brute']:.0f} mm** aujourd'hui, **{res_fut['I_brute']:.0f} mm** "
                    f"dans le futur, soit {res_now['I_brute'] * 10:.0f} et "
                    f"{res_fut['I_brute'] * 10:.0f} m³ par hectare.")
        if inp["crop"] in sc.KY_UNCERTAIN:
            st.warning("Le facteur Ky de cette culture est mal documenté : lisez le rendement "
                       "relatif comme un ordre de grandeur.")

    # ---------- Bilan journalier ----------
    with tabs[1]:
        which = st.radio("Scénario à afficher", [NOW, FUT], horizontal=True, key="adv_which")
        dfx = df_now if which == NOW else df_fut
        st.caption(f"Stratégie : {label}. Semis le {start_doy_label}. "
                   "Les pluies sont réparties en événements journaliers (voir Méthodes).")
        a, b = st.columns(2)
        safe(a, chart_depletion, dfx, f"Réserve d'eau du sol : {which.lower()}")
        safe(b, chart_eta, dfx, "Besoin et consommation réelle de la culture")
        a, b = st.columns(2)
        safe(a, chart_ks, dfx, "Stress hydrique (1 = aucun stress)")
        safe(b, chart_flows, res_now, res_fut)
        safe(st, chart_cumul, df_now, df_fut)
        with st.expander("Voir le tableau journalier"):
            show_df = dfx.drop(columns=["Jour"]).copy()
            show_df["Date"] = show_df["Date"].dt.strftime("%d/%m/%Y")
            st.dataframe(show_df.round(2), width="stretch")
            st.download_button("Télécharger le bilan journalier (CSV)",
                               show_df.round(3).to_csv(index=False).encode("utf-8"),
                               "bilan_journalier.csv", "text/csv")

    # ---------- Rendement ----------
    with tabs[2]:
        st.write("Le rendement relatif compare le rendement obtenu à celui d'une culture sans "
                 "manque d'eau (1 = rendement potentiel). Il suit la relation de la FAO "
                 f"1 − Ya/Ym = Ky × (1 − ETa/ETc), avec **Ky = {setup.ky:.2f}** pour {inp['crop']}.")
        yd = pd.DataFrame({
            "Scénario": [NOW, FUT, NOW, FUT, NOW, FUT],
            "Conduite": ["Pluvial"] * 2 + ["Irrigation complète"] * 2 + [label] * 2,
            "Rendement relatif": [rp_now["Rendement relatif"], rp_fut["Rendement relatif"],
                                  rf_now["Rendement relatif"], rf_fut["Rendement relatif"],
                                  res_now["Rendement relatif"], res_fut["Rendement relatif"]]})
        yd = yd.drop_duplicates(["Scénario", "Conduite"])

        def chart_yield(c):
            ch = alt.Chart(yd).mark_bar().encode(
                x=alt.X("Conduite:N", title=None, axis=alt.Axis(labelAngle=0, labelLimit=220)),
                xOffset="Scénario:N",
                y=alt.Y("Rendement relatif:Q", title="Rendement relatif",
                        scale=alt.Scale(domain=[0, 1.05]), axis=alt.Axis(format="%")),
                color=COL_SC, tooltip=["Scénario", "Conduite",
                                       alt.Tooltip("Rendement relatif:Q", format=".0%")])
            show(c, gg(ch, "Rendement relatif selon la conduite de l'eau", 320))

        a, b = st.columns(2)
        safe(a, chart_yield)
        ks_long = pd.concat([df_now[["Jour", "Ks"]].assign(Scénario=NOW),
                             df_fut[["Jour", "Ks"]].assign(Scénario=FUT)])

        def chart_ks_cycle(c):
            ch = alt.Chart(ks_long).mark_line(strokeWidth=2.5).encode(
                x=alt.X("Jour:Q", title="Jours après le semis"),
                y=alt.Y("Ks:Q", title="Ks", scale=alt.Scale(domain=[0, 1])), color=COL_SC,
                tooltip=["Scénario", "Jour", alt.Tooltip("Ks:Q", format=".2f")])
            show(c, gg(ch, "Stress au fil du cycle (stratégie choisie)", 320))
        safe(b, chart_ks_cycle)
        st.caption("Ky indicatif (FAO-33, éd. 1979) : valeur moyenne sur le cycle entier. "
                   "Une sensibilité plus forte à la floraison n'est pas modélisée ici.")

    # ---------- Incertitude ----------
    with tabs[3]:
        st.write(f"{n_mc} simulations par scénario. Trois sources d'incertitude sont propagées : "
                 f"la variabilité des pluies (CV {rain_cv:.0%}), l'erreur sur l'ETo "
                 f"({eto_cv:.0%}) et sur le Kc ({kc_cv:.0%}). Les mêmes tirages aléatoires "
                 "servent aux deux scénarios, ce qui rend la comparaison plus fiable.")
        rows = []
        for name, m in ((NOW, mc_now), (FUT, mc_fut)):
            pi = sc.percentiles(m["I_brute"])
            py = sc.percentiles(m["Rendement pluvial"])
            rows.append({"Scénario": name,
                         "Eau à prélever P10 (mm)": pi["P10"], "P50": pi["P50"], "P90": pi["P90"],
                         "Rendement pluvial P10": py["P10"], "Rdt P50": py["P50"],
                         "Rdt P90": py["P90"],
                         "Prob. d'irriguer (> 20 mm)": float((m["I_brute"] > 20).mean()),
                         "Prob. de perdre > 10 % de rdt (pluvial)":
                             float((m["Rendement pluvial"] < 0.9).mean())})
        mc_tab = pd.DataFrame(rows).set_index("Scénario")
        st.dataframe(mc_tab.style.format("{:.2f}"), width="stretch")
        out["mc"] = mc_tab
        a, b = st.columns(2)
        safe(a, chart_hist, mc_now, mc_fut, "I_brute", "Eau à prélever (mm)",
             "Distribution de l'eau à prélever (irrigation complète)")
        safe(b, chart_ecdf, mc_now, mc_fut, "I_brute", "Eau à prélever (mm)",
             "Probabilité cumulée de l'eau à prélever")
        a, b = st.columns(2)
        safe(a, chart_hist, mc_now, mc_fut, "Rendement pluvial", "Rendement relatif",
             "Distribution du rendement sans irrigation")
        safe(b, chart_ecdf, mc_now, mc_fut, "Rendement pluvial", "Rendement relatif",
             "Probabilité cumulée du rendement sans irrigation")
        st.caption("Lecture : P10 = une année sur dix est plus favorable, P90 = une année sur "
                   "dix est plus défavorable. Pour dimensionner un système d'irrigation, "
                   "on se base plutôt sur P75 ou P90 que sur la valeur moyenne.")

    # ---------- Date de semis ----------
    with tabs[4]:
        step = st.select_slider("Pas de calcul (jours)", options=[5, 7, 10, 15, 20], value=10,
                                key="adv_step")
        scan_now = _scan(setup, w_now, step)
        scan_fut = _scan(setup, w_fut, step)
        best_n = scan_now.loc[scan_now["Rendement pluvial"].idxmax()]
        best_f = scan_fut.loc[scan_fut["Rendement pluvial"].idxmax()]
        low_n = scan_now.loc[scan_now["Eau à prélever"].idxmin()]
        low_f = scan_fut.loc[scan_fut["Eau à prélever"].idxmin()]
        m = st.columns(4)
        m[0].metric("Meilleur semis pluvial, aujourd'hui", best_n["Date"],
                    f"rendement {best_n['Rendement pluvial']:.0%}", delta_color="off")
        m[1].metric("Meilleur semis pluvial, futur", best_f["Date"],
                    f"rendement {best_f['Rendement pluvial']:.0%}", delta_color="off")
        m[2].metric("Semis le plus économe en eau, aujourd'hui", low_n["Date"],
                    f"{low_n['Eau à prélever']:.0f} mm à prélever", delta_color="off")
        m[3].metric("Semis le plus économe en eau, futur", low_f["Date"],
                    f"{low_f['Eau à prélever']:.0f} mm à prélever", delta_color="off")
        out["sow"] = {"best_now": best_n["Date"], "best_fut": best_f["Date"],
                      "low_now": low_n["Date"], "low_fut": low_f["Date"],
                      "y_now": float(best_n["Rendement pluvial"]),
                      "y_fut": float(best_f["Rendement pluvial"])}
        a, b = st.columns(2)
        safe(a, chart_sow, scan_now, scan_fut, "Rendement pluvial", "Rendement relatif",
             "Rendement sans irrigation selon la date de semis", setup.plant_doy)
        safe(b, chart_sow, scan_now, scan_fut, "Eau à prélever", "mm à prélever",
             "Eau à prélever selon la date de semis", setup.plant_doy)
        st.caption("Le trait vertical gris marque votre date de semis. Le calcul utilise la "
                   "pluie « moyenne » (événements réguliers) : il compare les dates entre elles "
                   "mais ne dit rien sur le risque d'une année sèche (voir l'onglet Incertitude).")

    # ---------- Sensibilité ----------
    with tabs[5]:
        sens = _sens(setup, clim, float(d_t), float(d_p))
        st.write("Effet d'une variation plausible de chaque paramètre, les autres restant "
                 "fixes, dans le scénario futur choisi. Plus la barre est longue, plus le "
                 "résultat dépend de ce paramètre.")
        if sens["Amplitude eau"].max() < 1 and sens["Amplitude rend"].max() < 0.005:
            st.info("Aucune sensibilité visible : la pluie couvre largement les besoins à "
                    "cette date de semis. Essayez un semis en saison sèche.")
        a, b = st.columns(2)
        safe(a, chart_tornado, sens, "eau", "Eau à prélever (irrigation complète)")
        safe(b, chart_tornado, sens, "rend", "Rendement sans irrigation")
        out["sens"] = sens
        st.caption("Analyse « un paramètre à la fois » : elle classe les paramètres mais ne "
                   "capte pas leurs interactions (voir les limites dans Méthodes).")

    # ---------- ETo et validation ----------
    with tabs[6]:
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
        met = pd.DataFrame({"PM journalier vs PM mensuel": ag_d,
                            "Hargreaves-Samani vs PM mensuel": ag_h})
        st.dataframe(met.style.format("{:.3f}"), width="stretch")
        st.caption("Le modèle journalier interpole le climat mensuel ; il doit rester très "
                   "proche du modèle mensuel (contrôle interne). Hargreaves n'utilise que la "
                   "température : un écart important signale un climat où l'humidité, le vent "
                   "ou l'insolation jouent beaucoup, et c'est un test de plausibilité des "
                   "données d'entrée.")
        out["eto_check"] = {"rmse_day": ag_d["RMSE (mm/j)"], "r2_day": ag_d["R²"],
                            "rmse_harg": ag_h["RMSE (mm/j)"], "r2_harg": ag_h["R²"],
                            "bias_harg": ag_h["Biais (mm/j)"]}

    # ---------- Méthodes ----------
    with tabs[7]:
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
