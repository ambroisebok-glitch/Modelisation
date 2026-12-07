"""Calculs des besoins en eau des cultures (bilan mensuel simplifié).

Méthodes : FAO-56 Penman-Monteith (ETo), coefficient cultural Kc par stades,
pluie efficace USDA SCS mensuelle. Référence : Allen et al. (1998),
FAO Irrigation and Drainage Paper 56.
"""
import math

import pandas as pd

MONTHS = ["Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet",
          "Août", "Septembre", "Octobre", "Novembre", "Décembre"]
DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
CUM = [sum(DAYS[:i]) for i in range(12)]

COLS = ["T min (°C)", "T max (°C)", "HR (%)", "Vent (km/j)",
        "Insolation (h/j)", "Pluie (mm)"]

# Kc ini, Kc mi-saison, Kc fin, durées (j) : initial, développement, mi-saison, fin
CROPS = {
    "Maïs": dict(kc=(0.30, 1.20, 0.60), stages=(25, 40, 45, 30)),
    "Haricot sec": dict(kc=(0.40, 1.15, 0.35), stages=(20, 30, 40, 20)),
    "Soja": dict(kc=(0.40, 1.15, 0.50), stages=(15, 15, 40, 15)),
    "Arachide": dict(kc=(0.40, 1.15, 0.60), stages=(25, 35, 45, 25)),
    "Sorgho": dict(kc=(0.30, 1.00, 0.55), stages=(20, 35, 40, 30)),
    "Tournesol": dict(kc=(0.35, 1.15, 0.35), stages=(25, 35, 45, 25)),
    "Blé de printemps": dict(kc=(0.30, 1.15, 0.25), stages=(20, 25, 60, 30)),
    "Riz": dict(kc=(1.05, 1.20, 0.90), stages=(30, 30, 60, 30)),
    "Coton": dict(kc=(0.35, 1.20, 0.70), stages=(30, 50, 60, 55)),
    "Pomme de terre": dict(kc=(0.50, 1.15, 0.75), stages=(25, 30, 45, 30)),
    "Patate douce": dict(kc=(0.50, 1.15, 0.65), stages=(20, 30, 60, 40)),
    "Tomate": dict(kc=(0.60, 1.15, 0.80), stages=(30, 40, 40, 25)),
    "Oignon sec": dict(kc=(0.70, 1.05, 0.75), stages=(15, 25, 70, 40)),
    "Chou": dict(kc=(0.70, 1.05, 0.95), stages=(40, 60, 50, 15)),
    "Poivron": dict(kc=(0.60, 1.05, 0.90), stages=(25, 35, 40, 20)),
    "Concombre": dict(kc=(0.60, 1.00, 0.75), stages=(20, 30, 40, 15)),
}

# Valeurs d'exemple approximatives (plateau du Malawi central)
EXAMPLE = [
    [17, 27, 80, 150, 6.5, 210], [17, 27, 81, 140, 6.5, 195],
    [16, 27, 78, 130, 7.5, 150], [14, 26, 72, 140, 8.5, 40],
    [11, 24, 66, 150, 8.5, 8], [9, 22, 63, 160, 8.0, 2],
    [8, 22, 60, 170, 8.5, 2], [9, 24, 55, 190, 9.0, 1],
    [12, 27, 50, 200, 9.5, 2], [15, 29, 50, 200, 9.5, 12],
    [17, 29, 60, 180, 8.5, 70], [17, 28, 75, 160, 6.5, 180],
]


def example_climate() -> pd.DataFrame:
    return pd.DataFrame(EXAMPLE, columns=COLS, index=MONTHS)


def sat_vp(t: float) -> float:
    """Pression de vapeur saturante (kPa)."""
    return 0.6108 * math.exp(17.27 * t / (t + 237.3))


def eto_daily(lat, alt, month, tmin, tmax, rh, wind_kmd, sun_h) -> float:
    """ETo journalière moyenne du mois (mm/j), FAO-56 Penman-Monteith.

    month : indice 0-11. Vent supposé mesuré à 2 m. Flux de chaleur du sol = 0.
    """
    j = round(30.4 * (month + 1) - 15)
    t = (tmin + tmax) / 2
    p = 101.3 * ((293 - 0.0065 * alt) / 293) ** 5.26
    gamma = 0.000665 * p
    delta = 4098 * sat_vp(t) / (t + 237.3) ** 2
    es = (sat_vp(tmax) + sat_vp(tmin)) / 2
    ea = es * rh / 100
    phi = math.radians(lat)
    dr = 1 + 0.033 * math.cos(2 * math.pi * j / 365)
    dec = 0.409 * math.sin(2 * math.pi * j / 365 - 1.39)
    ws = math.acos(max(-1.0, min(1.0, -math.tan(phi) * math.tan(dec))))
    ra = (1440 / math.pi) * 0.082 * dr * (
        ws * math.sin(phi) * math.sin(dec)
        + math.cos(phi) * math.cos(dec) * math.sin(ws))
    n_max = 24 / math.pi * ws
    rs = (0.25 + 0.5 * min(1.0, sun_h / n_max)) * ra
    rso = (0.75 + 2e-5 * alt) * ra
    rns = 0.77 * rs
    rnl = (4.903e-9 * ((tmax + 273.16) ** 4 + (tmin + 273.16) ** 4) / 2
           * (0.34 - 0.14 * math.sqrt(max(ea, 0)))
           * (1.35 * min(1.0, rs / rso) - 0.35))
    rn = rns - rnl
    u2 = wind_kmd * 1000 / 86400
    num = 0.408 * delta * rn + gamma * 900 / (t + 273) * u2 * (es - ea)
    return max(0.0, num / (delta + gamma * (1 + 0.34 * u2)))


def kc_at(day, kc, stages) -> float:
    """Kc au jour `day` après le semis (0 hors saison)."""
    k1, k2, k3 = kc
    l1, l2, l3, l4 = stages
    if day < 0 or day >= l1 + l2 + l3 + l4:
        return 0.0
    if day < l1:
        return k1
    if day < l1 + l2:
        return k1 + (k2 - k1) * (day - l1) / l2
    if day < l1 + l2 + l3:
        return k2
    return k2 + (k3 - k2) * (day - l1 - l2 - l3) / l4


def effective_rain(p: float) -> float:
    """Pluie efficace mensuelle, méthode USDA SCS (mm)."""
    pe = p * (125 - 0.2 * p) / 125 if p <= 250 else 125 + 0.1 * p
    return min(pe, p)


def compute(climate, lat, alt, kc, stages, plant_month, plant_day,
            efficiency=0.6, d_temp=0.0, d_rain_pct=0.0) -> pd.DataFrame:
    """Calcule ETo, ETc, pluie efficace et irrigation pour chaque mois.

    climate : DataFrame de 12 lignes avec les colonnes COLS.
    plant_month : indice 0-11. efficiency : fraction (0-1].
    d_temp / d_rain_pct : scénario par deltas (°C ajoutés, % de pluie).
    """
    if not 0 < efficiency <= 1:
        raise ValueError("L'efficacité doit être comprise entre 0 et 1.")
    plant_doy = CUM[plant_month] + plant_day - 1
    rows = []
    for i in range(12):
        tmin, tmax, rh, wind, sun, rain = (float(x) for x in climate.iloc[i][COLS])
        eto = eto_daily(lat, alt, i, tmin + d_temp, tmax + d_temp, rh, wind, sun)
        sum_kc = sum(kc_at((CUM[i] + d - plant_doy) % 365, kc, stages)
                     for d in range(DAYS[i]))
        etc = eto * sum_kc
        rain_s = max(0.0, rain * (1 + d_rain_pct / 100))
        pe = effective_rain(rain_s)
        net = max(0.0, etc - pe)
        rows.append(dict(Mois=MONTHS[i], **{
            "ETo (mm/j)": eto, "ETc (mm)": etc, "Pluie (mm)": rain_s,
            "Pluie efficace (mm)": pe, "Besoin net (mm)": net,
            "Besoin brut (mm)": net / efficiency}))
    return pd.DataFrame(rows).set_index("Mois")


def sunshine_from_rs(lat, month, rs) -> float:
    """Insolation équivalente (h/j) à partir du rayonnement solaire Rs (MJ/m²/j)."""
    j = round(30.4 * (month + 1) - 15)
    phi = math.radians(lat)
    dr = 1 + 0.033 * math.cos(2 * math.pi * j / 365)
    dec = 0.409 * math.sin(2 * math.pi * j / 365 - 1.39)
    ws = math.acos(max(-1.0, min(1.0, -math.tan(phi) * math.tan(dec))))
    ra = (1440 / math.pi) * 0.082 * dr * (
        ws * math.sin(phi) * math.sin(dec)
        + math.cos(phi) * math.cos(dec) * math.sin(ws))
    n_max = 24 / math.pi * ws
    ratio = (rs / ra - 0.25) / 0.5 if ra > 0 else 0.0
    return round(max(0.0, min(1.0, ratio)) * n_max, 1)
