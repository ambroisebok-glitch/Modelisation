"""Moteur scientifique : bilan hydrique journalier du sol (FAO-56), réponse du rendement
à l'eau (FAO-33), incertitude (Monte-Carlo), sensibilité, date de semis, validation de l'ETo.

Aucune dépendance à Streamlit : tout est testable seul.

Références
- Allen, Pereira, Raes, Smith (1998). FAO Irrigation and Drainage Paper 56.
- Doorenbos, Kassam (1979). Yield response to water. FAO Irrigation and Drainage Paper 33.
- Hargreaves, Samani (1985). Appl. Eng. Agric. 1(2): 96-99.
"""
from __future__ import annotations

import datetime
from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

import cwr

AB = ["Jan", "Fév", "Mar", "Avr", "Mai", "Jun", "Jul", "Aoû", "Sep", "Oct", "Nov", "Déc"]

# Capacité au champ et point de flétrissement (m3/m3), valeurs moyennes indicatives (FAO-56, tab. 19)
SOILS = {
    "Sableux": (0.12, 0.045),
    "Limon sableux": (0.23, 0.11),
    "Limon": (0.25, 0.12),
    "Limon argileux": (0.335, 0.205),
    "Argileux": (0.36, 0.22),
}

# Profondeur racinaire max (m), fraction épuisable p (FAO-56, tab. 22) et facteur de réponse
# du rendement Ky (FAO-33). Valeurs de référence modifiables dans l'application.
CROP_PARAMS = {
    "Maïs": dict(zr=1.0, p=0.55, ky=1.25),
    "Haricot sec": dict(zr=0.7, p=0.45, ky=1.15),
    "Soja": dict(zr=0.8, p=0.50, ky=0.85),
    "Arachide": dict(zr=0.7, p=0.50, ky=0.70),
    "Sorgho": dict(zr=1.2, p=0.55, ky=0.90),
    "Tournesol": dict(zr=1.0, p=0.45, ky=0.95),
    "Blé de printemps": dict(zr=1.2, p=0.55, ky=1.15),
    "Riz": dict(zr=0.5, p=0.20, ky=1.09),
    "Coton": dict(zr=1.2, p=0.65, ky=0.85),
    "Pomme de terre": dict(zr=0.5, p=0.35, ky=1.10),
    "Patate douce": dict(zr=1.0, p=0.65, ky=0.85),
    "Tomate": dict(zr=0.9, p=0.40, ky=1.05),
    "Oignon sec": dict(zr=0.4, p=0.30, ky=1.10),
    "Chou": dict(zr=0.5, p=0.45, ky=0.95),
    "Poivron": dict(zr=0.7, p=0.30, ky=1.10),
    "Concombre": dict(zr=0.7, p=0.50, ky=1.00),
}
KY_UNCERTAIN = {"Patate douce", "Concombre"}  # Ky non tabulé de façon fiable : à confirmer

STRATEGIES = {"none": "Pluvial (sans irrigation)",
              "full": "Irrigation complète (au seuil de stress)",
              "deficit": "Irrigation déficitaire"}


# ---------------------------------------------------------------------------
# Structures
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Setup:
    lat: float
    alt: float
    kc: tuple
    stages: tuple
    plant_doy: int           # jour de l'année du semis (0-364)
    zr_max: float = 1.0      # profondeur racinaire maximale (m)
    p: float = 0.5           # fraction épuisable sans stress
    ky: float = 1.0          # facteur de réponse du rendement
    theta_fc: float = 0.25   # capacité au champ (m3/m3)
    theta_wp: float = 0.12   # point de flétrissement (m3/m3)
    zr_min: float = 0.25     # profondeur racinaire au semis (m)
    init_frac: float = 1.0   # remplissage initial de la réserve utile (0-1)
    rof: float = 0.05        # part de la pluie perdue par ruissellement
    eff: float = 0.6         # efficacité d'irrigation (0-1]
    strategy: str = "full"   # none | full | deficit
    trigger: float = 1.0     # irrigue quand l'épuisement atteint trigger x RAW
    refill: float = 1.0      # part de l'épuisement rattrapée à chaque irrigation
    tolerance: float = 0.5   # irrigation déficitaire : 0 = seuil RAW, 1 = point de flétrissement
    max_dose: float = 0.0    # dose maximale par arrosage (mm à la racine), 0 = pas de limite


@dataclass(frozen=True)
class Weather:
    eto: np.ndarray          # 365 valeurs, mm/j
    rain: np.ndarray         # 365 valeurs, mm/j


# ---------------------------------------------------------------------------
# Climat journalier
# ---------------------------------------------------------------------------
_MID = np.array([cwr.CUM[i] + cwr.DAYS[i] / 2 for i in range(12)])


def _interp12(v):
    """Interpole 12 valeurs mensuelles (au milieu du mois) en 365 valeurs, de façon cyclique."""
    v = np.asarray(v, float)
    x = np.concatenate([_MID - 365, _MID, _MID + 365])
    y = np.concatenate([v, v, v])
    return np.interp(np.arange(365) + 0.5, x, y)


def ra_mj(lat, doy):
    """Rayonnement extraterrestre Ra (MJ m-2 j-1) et angle horaire ws, FAO-56 éq. 21-25."""
    phi = np.radians(lat)
    doy = np.asarray(doy, float)
    dr = 1 + 0.033 * np.cos(2 * np.pi * doy / 365)
    dec = 0.409 * np.sin(2 * np.pi * doy / 365 - 1.39)
    ws = np.arccos(np.clip(-np.tan(phi) * np.tan(dec), -1, 1))
    ra = (1440 / np.pi) * 0.082 * dr * (ws * np.sin(phi) * np.sin(dec)
                                        + np.cos(phi) * np.cos(dec) * np.sin(ws))
    return ra, ws


def eto_pm(lat, alt, doy, tmin, tmax, rh, wind_kmd, sun_h):
    """ETo FAO-56 Penman-Monteith, vectorisée (mm/j). Vent supposé à 2 m, G = 0."""
    def es_f(x):
        return 0.6108 * np.exp(17.27 * x / (x + 237.3))
    t = (tmin + tmax) / 2
    p = 101.3 * ((293 - 0.0065 * alt) / 293) ** 5.26
    gamma = 0.000665 * p
    delta = 4098 * es_f(t) / (t + 237.3) ** 2
    es = (es_f(tmax) + es_f(tmin)) / 2
    ea = es * rh / 100
    ra, ws = ra_mj(lat, doy)
    n_max = 24 / np.pi * ws
    rs = (0.25 + 0.5 * np.minimum(1, sun_h / np.maximum(n_max, 1e-6))) * ra
    rso = (0.75 + 2e-5 * alt) * ra
    rns = 0.77 * rs
    rnl = (4.903e-9 * ((tmax + 273.16) ** 4 + (tmin + 273.16) ** 4) / 2
           * (0.34 - 0.14 * np.sqrt(np.maximum(ea, 0)))
           * (1.35 * np.minimum(1, rs / np.maximum(rso, 1e-6)) - 0.35))
    rn = rns - rnl
    u2 = wind_kmd * 1000 / 86400
    num = 0.408 * delta * rn + gamma * 900 / (t + 273) * u2 * (es - ea)
    return np.maximum(0.0, num / (delta + gamma * (1 + 0.34 * u2)))


def eto_series(clim, lat, alt, d_temp=0.0):
    """ETo journalière (365 valeurs) à partir du climat mensuel interpolé."""
    c = clim[cwr.COLS].astype(float).to_numpy()
    tmin = _interp12(c[:, 0] + d_temp)
    tmax = _interp12(c[:, 1] + d_temp)
    rh = np.clip(_interp12(c[:, 2]), 1, 100)
    wind = _interp12(c[:, 3])
    sun = np.maximum(_interp12(c[:, 4]), 0)
    return eto_pm(lat, alt, np.arange(1, 366), tmin, tmax, rh, wind, sun)


def eto_hargreaves_monthly(clim, lat):
    """ETo mensuelle moyenne (mm/j) par Hargreaves-Samani (1985), à partir de T et Ra seulement."""
    c = clim[cwr.COLS].astype(float).to_numpy()
    out = []
    for i in range(12):
        doy = round(30.4 * (i + 1) - 15)
        ra, _ = ra_mj(lat, doy)
        tmean = (c[i, 0] + c[i, 1]) / 2
        out.append(float(0.0023 * (tmean + 17.8) * np.sqrt(max(c[i, 1] - c[i, 0], 0))
                         * 0.408 * ra))
    return np.array(out)


def agreement(ref, test):
    """Biais, RMSE, R2 et erreur relative moyenne entre deux séries."""
    ref, test = np.asarray(ref, float), np.asarray(test, float)
    err = test - ref
    ss_tot = float(np.sum((ref - ref.mean()) ** 2))
    return {"Biais (mm/j)": float(err.mean()),
            "RMSE (mm/j)": float(np.sqrt(np.mean(err ** 2))),
            "R²": float(1 - np.sum(err ** 2) / ss_tot) if ss_tot > 0 else float("nan"),
            "Erreur relative moyenne (%)": float(100 * err.mean() / ref.mean())
            if ref.mean() else float("nan")}


def aridity_index(clim, eto_annual):
    """Indice d'aridité P/ETo (UNEP) et sa classe."""
    p = float(clim["Pluie (mm)"].sum())
    ai = p / eto_annual if eto_annual > 0 else float("inf")
    for lim, name in ((0.05, "hyper-aride"), (0.20, "aride"), (0.50, "semi-aride"),
                      (0.65, "subhumide sec")):
        if ai < lim:
            return ai, name
    return ai, "subhumide humide à humide"


# ---------------------------------------------------------------------------
# Pluie journalière synthétique
# ---------------------------------------------------------------------------
def rain_series(monthly, d_rain_pct=0.0, factors=None, rng=None, mean_event=8.0):
    """Répartit les pluies mensuelles en événements journaliers.

    rng=None : événements régulièrement espacés et de même hauteur (série déterministe,
    « climat moyen »). Sinon : jours de pluie tirés au hasard, hauteurs de type exponentiel
    (Dirichlet), la somme mensuelle étant conservée.
    mean_event : hauteur moyenne d'un jour de pluie (mm), détermine le nombre d'événements.
    """
    out = np.zeros(365)
    for i in range(12):
        tot = max(0.0, float(monthly[i]) * (1 + d_rain_pct / 100.0))
        if factors is not None:
            tot *= float(factors[i])
        if tot <= 0.05:
            continue
        nd, st0 = cwr.DAYS[i], cwr.CUM[i]
        n = int(min(nd, max(1, round(tot / mean_event))))
        if rng is None:
            pos = np.floor((np.arange(n) + 0.5) * nd / n).astype(int)
            amt = np.full(n, tot / n)
        else:
            pos = rng.choice(nd, n, replace=False)
            amt = rng.dirichlet(np.ones(n)) * tot
        out[st0 + pos] += amt
    return out


def make_weather(clim, setup, d_temp=0.0, d_rain_pct=0.0):
    return Weather(eto=eto_series(clim, setup.lat, setup.alt, d_temp),
                   rain=rain_series(clim["Pluie (mm)"].to_numpy(), d_rain_pct))


# ---------------------------------------------------------------------------
# Bilan hydrique journalier (FAO-56, chapitre 8, Kc simple)
# ---------------------------------------------------------------------------
def start_date(setup: Setup) -> datetime.date:
    return datetime.date(2026, 1, 1) + datetime.timedelta(days=int(setup.plant_doy))


def simulate(s: Setup, w: Weather, daily=False):
    """Simule le bilan hydrique du sol de la zone racinaire pendant le cycle.

    Dr(j) = Dr(j-1) - (P - RO) - I + ETa + DP, borné entre 0 et TAW.
    ETa = Ks x Kc x ETo ; Ks = (TAW - Dr) / ((1 - p) TAW) si Dr > RAW, sinon 1.
    Rendement relatif : 1 - Ya/Ym = Ky (1 - ETa/ETc).
    """
    total = int(sum(s.stages))
    l1, l2 = s.stages[0], s.stages[1]
    per_m = 1000.0 * (s.theta_fc - s.theta_wp)  # mm d'eau utile par mètre de sol
    dev = max(l1 + l2, 1)
    eto, rain = w.eto, w.rain

    # besoin restant jusqu'à la récolte : plafonne les apports en fin de cycle
    etc_all = np.array([cwr.kc_at(d, s.kc, s.stages) * float(eto[(s.plant_doy + d) % 365])
                        for d in range(total)])
    remaining = np.cumsum(etc_all[::-1])[::-1]

    zr0 = s.zr_min
    dr = (1.0 - s.init_frac) * per_m * zr0
    acc = dict(etc=0.0, eta=0.0, rain=0.0, rain_net=0.0, irr=0.0, dp=0.0, ro=0.0,
               stress=0, events=0)
    rows = []
    for d in range(total):
        doy = (s.plant_doy + d) % 365
        kc = cwr.kc_at(d, s.kc, s.stages)
        zr = s.zr_min + (s.zr_max - s.zr_min) * min(1.0, d / dev)
        taw = per_m * zr
        etc = kc * float(eto[doy])
        p = min(0.8, max(0.1, s.p + 0.04 * (5 - etc)))
        raw = p * taw
        dr = min(dr, taw)
        pr = float(rain[doy])
        ro = pr * s.rof
        pn = pr - ro

        irr = 0.0
        thr = raw + s.tolerance * (taw - raw) if s.strategy == "deficit" else s.trigger * raw
        if s.max_dose > 0:
            thr = min(thr, s.max_dose)
        if s.strategy != "none" and dr > 0 and dr >= thr:
            irr = dr * (1.0 if s.strategy == "full" else s.refill)
            if s.max_dose > 0:
                irr = min(irr, s.max_dose)
            irr = min(irr, max(0.0, float(remaining[d]) - max(0.0, raw - dr)))
            if irr < 0.5:
                irr = 0.0
            else:
                acc["events"] += 1
        dr0 = dr - irr
        ks = 1.0 if (dr0 <= raw or taw <= 0) else max(0.0, (taw - dr0) / ((1 - p) * taw))
        eta = ks * etc
        dr_new = dr0 - pn + eta
        dp = 0.0
        if dr_new < 0:
            dp, dr_new = -dr_new, 0.0
        dr = min(dr_new, taw)

        acc["etc"] += etc
        acc["eta"] += eta
        acc["rain"] += pr
        acc["rain_net"] += pn
        acc["irr"] += irr
        acc["dp"] += dp
        acc["ro"] += ro
        acc["stress"] += 1 if ks < 0.999 else 0
        if daily:
            rows.append({"Jour": d,
                         "Date": pd.Timestamp(start_date(s) + datetime.timedelta(days=d)),
                         "ETo": float(eto[doy]), "Kc": kc, "Ks": ks, "ETc": etc, "ETa": eta,
                         "Pluie": pr, "Pluie nette": pn, "Irrigation": irr, "Dr": dr,
                         "RAW": raw, "TAW": taw, "DP": dp, "Zr": zr})
    etc_t = acc["etc"]
    ratio = acc["eta"] / etc_t if etc_t > 0 else 1.0
    res = {"ETc": etc_t, "ETa": acc["eta"], "ETa/ETc": ratio, "Pluie": acc["rain"],
           "Pluie nette": acc["rain_net"], "Ruissellement": acc["ro"],
           "Drainage": acc["dp"], "I_net": acc["irr"], "I_brute": acc["irr"] / s.eff,
           "Jours de stress": acc["stress"], "Irrigations": acc["events"],
           "Rendement relatif": float(np.clip(1 - s.ky * (1 - ratio), 0, 1))}
    if daily:
        return res, pd.DataFrame(rows)
    return res


def run_strategies(s: Setup, w: Weather):
    """Pluvial et irrigation complète, pour comparer."""
    return (simulate(replace(s, strategy="none"), w),
            simulate(replace(s, strategy="full", trigger=1.0, refill=1.0), w))


def monthly_from_daily(df: pd.DataFrame) -> pd.DataFrame:
    """Agrège un bilan journalier par mois civil."""
    g = df.assign(Mois=df["Date"].dt.month - 1).groupby("Mois")[
        ["ETc", "ETa", "Pluie", "Pluie nette", "Irrigation", "DP"]].sum()
    return g.reindex(range(12), fill_value=0.0)


# ---------------------------------------------------------------------------
# Incertitude : Monte-Carlo
# ---------------------------------------------------------------------------
def monte_carlo(s: Setup, clim, d_temp=0.0, d_rain_pct=0.0, n=300, rain_cv=0.30,
                eto_cv=0.08, kc_cv=0.08, seed=42) -> pd.DataFrame:
    """Propage trois incertitudes : variabilité de la pluie (facteur gamma par mois,
    positions et hauteurs d'événements aléatoires), erreur sur l'ETo et sur le Kc.

    Même graine => mêmes nombres aléatoires pour tous les scénarios (comparaison appariée).
    """
    rng = np.random.default_rng(seed)
    eto0 = eto_series(clim, s.lat, s.alt, d_temp)
    monthly = clim["Pluie (mm)"].to_numpy()
    shape = 1.0 / max(rain_cv, 1e-3) ** 2
    sig = np.sqrt(np.log(1 + eto_cv ** 2))
    rows = []
    for _ in range(int(n)):
        factors = rng.gamma(shape, 1.0 / shape, 12)
        eto_f = float(np.exp(rng.normal(-sig ** 2 / 2, sig)))
        kc_f = float(np.clip(rng.normal(1.0, kc_cv), 0.6, 1.4))
        w = Weather(eto=eto0 * eto_f,
                    rain=rain_series(monthly, d_rain_pct, factors, rng))
        sk = replace(s, kc=tuple(k * kc_f for k in s.kc))
        rp, rf = run_strategies(sk, w)
        rows.append({"I_brute": rf["I_brute"], "I_net": rf["I_net"],
                     "Rendement pluvial": rp["Rendement relatif"],
                     "ETa/ETc pluvial": rp["ETa/ETc"], "Pluie": rp["Pluie"],
                     "ETc": rp["ETc"]})
    return pd.DataFrame(rows)


def percentiles(x, qs=(10, 50, 90)):
    x = np.asarray(x, float)
    return {f"P{q}": float(np.percentile(x, q)) for q in qs}


# ---------------------------------------------------------------------------
# Date de semis
# ---------------------------------------------------------------------------
def sowing_scan(s: Setup, w: Weather, step=10) -> pd.DataFrame:
    rows = []
    for d in range(0, 365, step):
        s2 = replace(s, plant_doy=d)
        rp, rf = run_strategies(s2, w)
        dt = start_date(s2)
        rows.append({"Semis (jour)": d, "Date": f"{dt.day} {AB[dt.month - 1].lower()}",
                     "Rendement pluvial": rp["Rendement relatif"],
                     "ETa/ETc pluvial": rp["ETa/ETc"], "Eau à prélever": rf["I_brute"],
                     "Pluie du cycle": rp["Pluie"]})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Sensibilité (un paramètre à la fois)
# ---------------------------------------------------------------------------
def sensitivity(s: Setup, clim, d_temp=0.0, d_rain_pct=0.0) -> pd.DataFrame:
    """Effet de variations plausibles de chaque paramètre sur deux résultats :
    eau à prélever (irrigation complète) et rendement relatif (pluvial)."""
    monthly = clim["Pluie (mm)"].to_numpy()

    def run(sk, dt=0.0, rain_mult=1.0, eto_mult=1.0):
        eto = eto_series(clim, sk.lat, sk.alt, d_temp + dt) * eto_mult
        rain = rain_series(monthly, d_rain_pct) * rain_mult
        rp, rf = run_strategies(sk, Weather(eto, rain))
        return rf["I_brute"], rp["Rendement relatif"]

    ref = run(s)
    k1, k2, k3 = s.kc
    specs = [
        ("Pluie (±20 %)", lambda f: run(s, rain_mult=1 + 0.2 * f)),
        ("Évaporation ETo (±10 %)", lambda f: run(s, eto_mult=1 + 0.1 * f)),
        ("Température (±1 °C)", lambda f: run(s, dt=1.0 * f)),
        ("Coefficient Kc (±10 %)", lambda f: run(replace(
            s, kc=(k1 * (1 + 0.1 * f), k2 * (1 + 0.1 * f), k3 * (1 + 0.1 * f))))),
        ("Profondeur racinaire (±25 %)", lambda f: run(replace(
            s, zr_max=s.zr_max * (1 + 0.25 * f)))),
        ("Réserve utile du sol (±20 %)", lambda f: run(replace(
            s, theta_fc=s.theta_wp + (s.theta_fc - s.theta_wp) * (1 + 0.2 * f)))),
        ("Fraction épuisable p (±0,10)", lambda f: run(replace(
            s, p=min(0.9, max(0.1, s.p + 0.1 * f))))),
        ("Efficacité d'irrigation (±10 points)", lambda f: run(replace(
            s, eff=min(1.0, max(0.1, s.eff + 0.1 * f))))),
        ("Date de semis (±10 jours)", lambda f: run(replace(
            s, plant_doy=int((s.plant_doy + 10 * f) % 365)))),
        ("Ruissellement (±10 points)", lambda f: run(replace(
            s, rof=min(0.9, max(0.0, s.rof + 0.1 * f))))),
    ]
    rows = []
    for name, fn in specs:
        lo, hi = fn(-1), fn(+1)
        rows.append({"Paramètre": name,
                     "Eau bas": lo[0], "Eau haut": hi[0], "Eau réf": ref[0],
                     "Rend bas": lo[1], "Rend haut": hi[1], "Rend réf": ref[1]})
    df = pd.DataFrame(rows)
    df["Amplitude eau"] = (df["Eau haut"] - df["Eau bas"]).abs()
    df["Amplitude rend"] = (df["Rend haut"] - df["Rend bas"]).abs()
    return df


# ---------------------------------------------------------------------------
# Calendrier d'irrigation et verdict en langage simple
# ---------------------------------------------------------------------------
STAGE_NAMES = ["Semis et levée", "Croissance des feuilles", "Pleine croissance (fleurs, grains)",
               "Maturité et récolte"]


def stage_of(day, stages):
    """Indice (0-3) du stade de la culture au jour `day` après le semis."""
    cum = 0
    for i, n in enumerate(stages):
        cum += n
        if day < cum:
            return i
    return 3


def schedule(df: pd.DataFrame, setup: Setup) -> pd.DataFrame:
    """Liste des irrigations : date, quantité, stade, état du sol avant l'apport."""
    ev = df.index[df["Irrigation"] > 0.05].tolist()
    rows = []
    for n, i in enumerate(ev, start=1):
        r = df.loc[i]
        dr_start = df.loc[i - 1, "Dr"] if i > 0 else (1 - setup.init_frac) * df.loc[i, "TAW"]
        fill = 100 * (1 - dr_start / r["TAW"]) if r["TAW"] > 0 else 100.0
        rows.append({
            "N°": n, "Date": r["Date"], "Jours après semis": int(r["Jour"]),
            "Stade": STAGE_NAMES[stage_of(int(r["Jour"]), setup.stages)],
            "Eau qui atteint les racines (mm)": float(r["Irrigation"]),
            "Eau à prélever (mm)": float(r["Irrigation"]) / setup.eff,
            "Litres par m²": float(r["Irrigation"]) / setup.eff,
            "m³ par hectare": 10 * float(r["Irrigation"]) / setup.eff,
            "Eau restante dans le sol avant (%)": float(max(0.0, min(100.0, fill))),
        })
    return pd.DataFrame(rows)


def periods(df: pd.DataFrame, setup: Setup, block=10) -> pd.DataFrame:
    """Eau à prélever par tranche de `block` jours depuis le semis."""
    d = df.assign(Tranche=df["Jour"] // block)
    g = d.groupby("Tranche").agg(Debut=("Date", "min"), Fin=("Date", "max"),
                                 Irrigation=("Irrigation", "sum"), Pluie=("Pluie", "sum"))
    g["Eau à prélever (mm)"] = g["Irrigation"] / setup.eff
    g["Libellé"] = [f"{a.day}/{a.month}" for a in g["Debut"]]
    return g.reset_index()


def usual_interval(sched: pd.DataFrame):
    """Intervalle habituel (jours) entre deux irrigations, ou None s'il y en a moins de 2."""
    if len(sched) < 2:
        return None
    return float(np.median(np.diff(sched["Jours après semis"].to_numpy())))


def verdict(rain_only: dict, full: dict):
    """Réponse simple à « faut-il irriguer ? » : (code, titre, explication)."""
    y, need = rain_only["Rendement relatif"], full["I_brute"]
    if y >= 0.95 and need < 20:
        return ("non", "Non, la pluie suffit",
                "Dans ces conditions, la pluie et la réserve d'eau du sol couvrent les besoins "
                "de la culture. Gardez un œil sur le ciel : une saison plus sèche que prévu "
                "pourrait changer la réponse.")
    if y >= 0.80:
        return ("parfois", "Parfois, pour sécuriser la récolte",
                f"Sans irrigation, la récolte serait environ {100 * (1 - y):.0f} % plus faible "
                f"que le potentiel. Quelques apports d'eau ({need:.0f} mm au total) protègent "
                "la récolte.")
    return ("oui", "Oui, l'irrigation est nécessaire",
            f"Sans irrigation, la récolte serait environ {100 * (1 - y):.0f} % plus faible que "
            f"le potentiel. Il faut prévoir environ {need:.0f} mm d'eau sur le cycle.")


def water_equiv(m3: float) -> str:
    """Traduit un volume d'eau en images parlantes (bidons ou citernes)."""
    if m3 < 100:
        return f"{m3 * 50:,.0f} bidons de 20 L".replace(",", " ")
    return f"{m3 / 10:,.0f} citernes de 10 m³".replace(",", " ")
