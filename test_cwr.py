import cwr


def test_eto_plausible():
    e = cwr.eto_daily(-14, 1100, 0, 17, 27, 80, 150, 6.5)
    assert 2.5 < e < 6.0


def test_eto_rises_with_temperature():
    a = cwr.eto_daily(-14, 1100, 9, 15, 29, 50, 200, 9.5)
    b = cwr.eto_daily(-14, 1100, 9, 17, 31, 50, 200, 9.5)
    assert b > a


def test_kc_stages():
    kc, st = (0.3, 1.2, 0.6), (25, 40, 45, 30)
    assert cwr.kc_at(0, kc, st) == 0.3
    assert cwr.kc_at(70, kc, st) == 1.2
    assert cwr.kc_at(140, kc, st) == 0.0
    assert cwr.kc_at(-1, kc, st) == 0.0


def test_effective_rain():
    assert cwr.effective_rain(0) == 0
    assert 0 < cwr.effective_rain(100) < 100
    assert cwr.effective_rain(300) == 155


def test_future_needs_more_water_when_hotter_and_drier():
    c = cwr.CROPS["Maïs"]
    args = dict(climate=cwr.example_climate(), lat=-14, alt=1100, kc=c["kc"],
                stages=c["stages"], plant_month=10, plant_day=15)
    base = cwr.compute(**args)
    fut = cwr.compute(**args, d_temp=2, d_rain_pct=-10)
    assert fut["Besoin brut (mm)"].sum() > base["Besoin brut (mm)"].sum()


def test_geo_parsing(monkeypatch):
    import geo

    def fake(url, params, timeout=8.0):
        if "elevation" in url:
            return {"elevation": [1120.0]}
        return {"results": [dict(name="Lilongwe", admin1="Central Region",
                                 country="Malawi", latitude=-13.98,
                                 longitude=33.78, elevation=1050)]}

    monkeypatch.setattr(geo, "_get", fake)
    assert geo.elevation(-14, 33.8) == 1120.0
    r = geo.search_place("Lilongwe")
    assert r[0]["label"] == "Lilongwe, Central Region, Malawi"
    assert r[0]["lat"] == -13.98 and r[0]["alt"] == 1050


def test_geo_failure_is_graceful(monkeypatch):
    import geo

    def boom(*a, **k):
        raise OSError("réseau")

    monkeypatch.setattr(geo, "_get", boom)
    assert geo.elevation(0, 0) is None
    assert geo.search_place("x") == []


def test_sunshine_from_rs_bounds():
    assert cwr.sunshine_from_rs(-14, 0, 0) == 0
    assert cwr.sunshine_from_rs(-14, 0, 60) > 10
    assert 5 < cwr.sunshine_from_rs(-14, 0, 20) < 11


def test_power_parsing(monkeypatch):
    import geo
    vals = dict(T2M_MAX=27, T2M_MIN=17, RH2M=75, WS2M=2.0,
                ALLSKY_SFC_SW_DWN=5.5, PRECTOTCORR=4.0)
    fake = {"properties": {"parameter": {k: {m: v for m in geo._MON}
                                         for k, v in vals.items()}}}
    monkeypatch.setattr(geo, "_get", lambda *a, **k: fake)
    df = geo.power_climate(-14, 33.8)
    assert df.shape == (12, 6)
    assert abs(df.iloc[0]["Vent (km/j)"] - 172.8) < 0.1
    assert abs(df.iloc[0]["Pluie (mm)"] - 124.0) < 0.1


def test_pdf_report():
    import report
    c = cwr.CROPS["Maïs"]
    clim = cwr.example_climate()
    args = dict(climate=clim, lat=-14, alt=1100, kc=c["kc"], stages=c["stages"],
                plant_month=10, plant_day=15)
    base, fut = cwr.compute(**args), cwr.compute(**args, d_temp=2, d_rain_pct=-10)
    inp = dict(lat=-14, lon=33.8, alt=1100, crop="Maïs", kc=c["kc"], stages=c["stages"],
               plant_month=10, plant_day=15, eff=60, d_t=2, d_p=-10,
               title="Test é°−", author="")
    data = report.build_pdf(inp, clim, base, fut)
    assert data[:4] == b"%PDF" and len(data) > 5000
