"""Géolocalisation : recherche de lieu et altitude à partir de coordonnées.

Utilise les API gratuites d'Open-Meteo (sans clé). L'altitude provient d'un
modèle numérique de terrain (résolution d'environ 90 m).
"""
import json
import urllib.parse
import urllib.request

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
ELEVATION_URL = "https://api.open-meteo.com/v1/elevation"


def _get(url: str, params: dict, timeout: float = 8.0) -> dict:
    full = f"{url}?{urllib.parse.urlencode(params)}"
    with urllib.request.urlopen(full, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def elevation(lat: float, lon: float):
    """Altitude (m) du point, ou None si le service est indisponible."""
    try:
        data = _get(ELEVATION_URL, {"latitude": lat, "longitude": lon})
        return float(data["elevation"][0])
    except Exception:
        return None


def search_place(name: str, count: int = 6) -> list:
    """Liste de lieux : name, label, lat, lon, alt (alt peut être None)."""
    if not name.strip():
        return []
    try:
        data = _get(GEOCODE_URL, {"name": name.strip(), "count": count,
                                  "language": "fr", "format": "json"})
    except Exception:
        return []
    out = []
    for r in data.get("results", []):
        parts = [r.get("name"), r.get("admin1"), r.get("country")]
        out.append(dict(label=", ".join(p for p in parts if p),
                        lat=r["latitude"], lon=r["longitude"],
                        alt=r.get("elevation")))
    return out


POWER_URL = "https://power.larc.nasa.gov/api/temporal/climatology/point"
_MON = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN",
        "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]


def power_climate(lat: float, lon: float):
    """Climat mensuel moyen NASA POWER pour un point, au format de l'application.

    Renvoie un DataFrame (colonnes cwr.COLS) ou None si le service échoue.
    Le rayonnement est converti en insolation équivalente (h/j).
    """
    import cwr
    import pandas as pd
    params = {"parameters": "T2M_MAX,T2M_MIN,RH2M,WS2M,ALLSKY_SFC_SW_DWN,PRECTOTCORR",
              "community": "AG", "latitude": lat, "longitude": lon,
              "format": "JSON"}
    try:
        p = _get(POWER_URL, params, timeout=30)["properties"]["parameter"]
        rows = []
        for i, m in enumerate(_MON):
            rs = p["ALLSKY_SFC_SW_DWN"][m] * 3.6  # kWh/m²/j -> MJ/m²/j
            rows.append([p["T2M_MIN"][m], p["T2M_MAX"][m], p["RH2M"][m],
                         p["WS2M"][m] * 86.4, cwr.sunshine_from_rs(lat, i, rs),
                         p["PRECTOTCORR"][m] * cwr.DAYS[i]])
        df = pd.DataFrame(rows, columns=cwr.COLS, index=cwr.MONTHS).round(1)
        return df if not df.isna().any().any() and (df > -90).all().all() else None
    except Exception:
        return None
