"""Rapport PDF en langage simple : résumé, calendrier, graphiques, courbes, conseils, lexique."""
import datetime
import math
from itertools import accumulate

from fpdf import FPDF

import cwr

AB = ["Jan", "Fév", "Mar", "Avr", "Mai", "Jun", "Jul", "Aoû", "Sep", "Oct", "Nov", "Déc"]
C_BASE, C_FUT, C_HEAD = (31, 111, 139), (183, 121, 31), (225, 236, 240)
C_OK, C_WARN, C_OFF = (140, 190, 140), (235, 170, 75), (225, 225, 225)
C_RAIN, C_ETC, C_HOT, C_GREEN = (43, 140, 190), (217, 95, 14), (192, 57, 43), (46, 125, 50)


def S(t) -> str:
    for a, b in (("−", "-"), ("–", "-"), ("’", "'"), ("≥", ">="), ("≤", "<="),
                 ("≈", "~"), ("→", "->"), ("³", "3"), ("²", "2")):
        t = str(t).replace(a, b)
    return t.encode("latin-1", "replace").decode("latin-1")


def dfr(d):
    return f"{d.day} {cwr.MONTHS[d.month - 1].lower()}"


def nice(v):
    """Arrondit v vers le haut à une valeur « ronde » (1, 1.2, 1.6, 2, 3, 4, 5, 6, 8, 10)."""
    if v <= 0:
        return 1.0
    e = 10 ** math.floor(math.log10(v))
    for m in (1, 1.2, 1.6, 2, 3, 4, 5, 6, 8, 10):
        if v <= m * e * 1.0000001:
            return m * e
    return 10 * e


class Report(FPDF):
    def footer(self):
        self.set_y(-12)
        self.set_font("Helvetica", "", 8)
        self.set_text_color(110)
        self.cell(0, 8, S(f"Besoins en eau des cultures - Page {self.page_no()}/{{nb}}"), align="C")
        self.set_text_color(0)

    def h1(self, t):
        if self.will_page_break(30):
            self.add_page()
        self.ln(3)
        self.set_font("Helvetica", "B", 13)
        self.set_text_color(*C_BASE)
        self.cell(0, 8, S(t), new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(0)

    def p(self, t, size=10, bold=False):
        self.set_font("Helvetica", "B" if bold else "", size)
        self.multi_cell(0, 5, S(t), new_x="LMARGIN", new_y="NEXT")
        self.ln(1.5)

    def bullet(self, t):
        self.set_font("Helvetica", "", 10)
        self.set_x(14)
        self.multi_cell(0, 5, S("- " + t), new_x="LMARGIN", new_y="NEXT")
        self.ln(1)

    def box(self, lines):
        self.set_fill_color(*C_HEAD)
        self.set_font("Helvetica", "", 10.5)
        self.set_x(10)
        self.multi_cell(190, 6, S("\n".join(lines)), fill=True, border=0,
                        new_x="LMARGIN", new_y="NEXT", padding=3)
        self.ln(2)

    def table(self, head, rows, widths, size=8):
        if self.will_page_break(8 + 5.5 * len(rows)):
            self.add_page()
        self.set_font("Helvetica", "B", size)
        self.set_fill_color(*C_HEAD)
        for h, w in zip(head, widths):
            self.cell(w, 6, S(h), border=1, align="C", fill=True)
        self.ln()
        self.set_font("Helvetica", "", size)
        for r in rows:
            for k, (v, w) in enumerate(zip(r, widths)):
                self.cell(w, 5.5, S(v), border=1, align="L" if k == 0 else "R")
            self.ln()
        self.ln(2)

    def strip(self, label, base_row):
        """Une ligne de 12 cases : vert = la pluie suffit, orange = irriguer, gris = hors saison."""
        self.set_font("Helvetica", "B", 9)
        self.cell(0, 5, S(label), new_x="LMARGIN", new_y="NEXT")
        y, w = self.get_y(), 190 / 12
        for i in range(12):
            etc, net = base_row[i]
            col = C_OFF if etc <= 0 else (C_OK if net < 0.5 else C_WARN)
            self.set_fill_color(*col)
            self.rect(10 + i * w, y, w - 0.8, 11, style="F")
            self.set_xy(10 + i * w, y + 0.5)
            self.set_font("Helvetica", "", 7)
            self.cell(w - 0.8, 4, AB[i], align="C")
            self.set_xy(10 + i * w, y + 5)
            self.set_font("Helvetica", "B", 8)
            self.cell(w - 0.8, 5, "" if etc <= 0 else (f"{net:.0f}" if net >= 0.5 else "ok"),
                      align="C")
        self.set_y(y + 13)

    def legend(self):
        self.set_font("Helvetica", "", 8)
        x = 10
        for col, txt in ((C_OK, "la pluie suffit"), (C_WARN, "irriguer (mm à apporter)"),
                         (C_OFF, "pas de culture")):
            self.set_fill_color(*col)
            self.rect(x, self.get_y() + 1, 3.5, 3.5, style="F")
            self.set_xy(x + 5, self.get_y())
            self.cell(48, 5.5, S(txt))
            x += 58
        self.ln(7)

    def bars(self, title, how, a, b):
        h = 36
        if self.will_page_break(h + 34):
            self.add_page()
        self.set_font("Helvetica", "B", 10)
        self.cell(0, 6, S(title), new_x="LMARGIN", new_y="NEXT")
        self.set_font("Helvetica", "", 8.5)
        self.set_text_color(90)
        self.multi_cell(0, 4.2, S(how), new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(0)
        x0, y0, w = 28, self.get_y() + 3, 168
        top = max(max(a), max(b), 1e-9)
        self.set_font("Helvetica", "", 7)
        self.set_draw_color(200)
        for t in (0, 0.5, 1):
            y = y0 + h - h * t
            self.line(x0, y, x0 + w, y)
            self.set_xy(x0 - 14, y - 2)
            self.cell(12, 4, f"{top * t:.0f}", align="R")
        gw = w / 12
        for i in range(12):
            for k, (v, col) in enumerate(((a[i], C_BASE), (b[i], C_FUT))):
                bh = h * v / top
                self.set_fill_color(*col)
                self.rect(x0 + i * gw + gw * 0.12 + k * gw * 0.38, y0 + h - bh, gw * 0.38, bh,
                          style="F")
            self.set_xy(x0 + i * gw, y0 + h + 1)
            self.cell(gw, 4, AB[i], align="C")
        for k, (col, txt) in enumerate(((C_BASE, "Aujourd'hui"), (C_FUT, "Futur"))):
            self.set_fill_color(*col)
            self.rect(x0 + k * 32, y0 + h + 7, 3, 3, style="F")
            self.set_xy(x0 + k * 32 + 4, y0 + h + 6)
            self.cell(26, 5, S(txt))
        self.set_draw_color(0)
        self.set_y(y0 + h + 14)

    def curves(self, title, how, xs, series, xticks, zero=True, markers=True,
               vgrid=False, h=34):
        """Graphique en courbes.

        xs      : positions horizontales (mois 0-11, ou jours depuis le semis)
        series  : liste de (nom, valeurs, couleur, pointillé)
        xticks  : liste de (position, étiquette) pour l'axe horizontal
        """
        if self.will_page_break(h + 36):
            self.add_page()
        self.set_font("Helvetica", "B", 10)
        self.cell(0, 6, S(title), new_x="LMARGIN", new_y="NEXT")
        self.set_font("Helvetica", "", 8.5)
        self.set_text_color(90)
        self.multi_cell(0, 4.2, S(how), new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(0)

        x0, y0, w = 28, self.get_y() + 3, 168
        vals = [v for _, s, _, _ in series for v in s]
        vmax = max(vals)
        lo = min(0.0, min(vals)) if zero else math.floor(min(vals))
        span = nice(vmax - lo) if vmax > lo else 1.0
        top = lo + span
        xmin, xmax = xs[0], xs[-1]
        xspan = (xmax - xmin) or 1

        def px(x):
            return x0 + (x - xmin) / xspan * w

        def py(v):
            return y0 + h - h * (v - lo) / span

        fmt = "{:.0f}" if span >= 10 else ("{:.1f}" if span >= 1 else "{:.2f}")
        self.set_font("Helvetica", "", 7)
        self.set_draw_color(200)
        self.set_line_width(0.2)
        for t in (0, 0.5, 1):
            v = lo + span * t
            self.line(x0, py(v), x0 + w, py(v))
            self.set_xy(x0 - 14, py(v) - 2)
            self.cell(12, 4, fmt.format(v), align="R")
        if vgrid:
            for xv, _ in xticks:
                self.line(px(xv), y0, px(xv), y0 + h)
        for xv, lab in xticks:
            self.set_xy(px(xv) - 8, y0 + h + 1)
            self.cell(16, 4, S(lab), align="C")

        for _, ys, col, dash in series:
            self.set_draw_color(*col)
            self.set_fill_color(*col)
            self.set_line_width(0.7)
            if dash:
                self.set_dash_pattern(dash=1.8, gap=1.2)
            self.polyline([(px(x), py(v)) for x, v in zip(xs, ys)])
            if dash:
                self.set_dash_pattern()
            if markers:
                for x, v in zip(xs, ys):
                    self.rect(px(x) - 0.6, py(v) - 0.6, 1.2, 1.2, style="F")
        self.set_line_width(0.2)

        ly = y0 + h + 6
        x = x0
        self.set_font("Helvetica", "", 8)
        for name, _, col, dash in series:
            wt = self.get_string_width(S(name)) + 4
            if x + 10 + wt > 200:
                x, ly = x0, ly + 5
            self.set_draw_color(*col)
            self.set_line_width(0.7)
            if dash:
                self.set_dash_pattern(dash=1.8, gap=1.2)
            self.line(x, ly + 2.5, x + 8, ly + 2.5)
            if dash:
                self.set_dash_pattern()
            self.set_xy(x + 10, ly)
            self.cell(wt, 5, S(name))
            x += 10 + wt + 4
        self.set_line_width(0.2)
        self.set_draw_color(0)
        self.set_y(ly + 9)


def facts(base, fut, inp):
    season = base["ETc (mm)"] > 0
    tb, tf = base[season].sum(), fut[season].sum()
    start = datetime.date(2026, inp["plant_month"] + 1, inp["plant_day"])
    end = start + datetime.timedelta(days=sum(inp["stages"]) - 1)
    return season, tb, tf, start, end


def cycle_curves(base, fut, inp):
    """Kc et eau consommée (mm/jour) pour chaque jour du cycle, aujourd'hui et futur."""
    k, s = inp["kc"], inp["stages"]
    total = sum(s)
    doy0 = cwr.CUM[inp["plant_month"]] + int(inp["plant_day"]) - 1
    days, kcs, ea, ef = [], [], [], []
    for d in range(total):
        mi = sum(1 for c in cwr.CUM if c <= (doy0 + d) % 365) - 1
        kc = cwr.kc_at(d, k, s)
        days.append(d)
        kcs.append(kc)
        ea.append(kc * float(base["ETo (mm/j)"].iloc[mi]))
        ef.append(kc * float(fut["ETo (mm/j)"].iloc[mi]))
    return days, kcs, ea, ef


def fmt_ind(label, v):
    if "Rendement" in label or "ETa / ETc" in label:
        return f"{float(v):.0%}"
    if "Jours" in label:
        return f"{float(v):.0f}"
    return f"{float(v):.0f}"


def advanced_pages(pdf, adv, ct):
    """Pages « analyse avancée » : synthèse, incertitude, semis, sensibilité, courbes du sol."""
    pdf.add_page()
    pdf.h1("Analyse avancée")
    pdf.p(f"Modèle journalier du bilan d'eau du sol (FAO-56). Stratégie étudiée : "
          f"{adv['label']}. Semis le {adv['start']}.")
    ai = adv.get("aridity")
    if ai:
        pdf.p(f"Indice d'aridité (pluie / évaporation annuelle) : {ai['now'][0]:.2f} "
              f"({ai['now'][1]}) aujourd'hui, {ai['fut'][0]:.2f} ({ai['fut'][1]}) dans le futur.")
    tab = adv["summary"]
    pdf.table(["Indicateur", "Aujourd'hui", "Futur"],
              [[i, fmt_ind(i, r.iloc[0]), fmt_ind(i, r.iloc[1])] for i, r in tab.iterrows()],
              [110, 40, 40], 8.5)

    mc = adv.get("mc")
    if mc is not None:
        pdf.h1("Incertitude (Monte-Carlo)")
        pdf.p(f"{adv.get('n_mc', 300)} simulations par scénario (pluie, ETo et Kc incertains). "
              "P10 = une année sur dix plus favorable ; P90 = une année sur dix plus défavorable.")
        rows = []
        for sc_name in mc.index:
            r = mc.loc[sc_name]
            rows.append([sc_name,
                         f"{r.iloc[0]:.0f} / {r.iloc[1]:.0f} / {r.iloc[2]:.0f}",
                         f"{r.iloc[3]:.0%} / {r.iloc[4]:.0%} / {r.iloc[5]:.0%}",
                         f"{r.iloc[6]:.0%}", f"{r.iloc[7]:.0%}"])
        pdf.table(["Scénario", "Eau à prélever P10/P50/P90 (mm)",
                   "Rdt pluvial P10/P50/P90", "Prob. d'irriguer", "Prob. perte > 10 %"],
                  rows, [28, 52, 50, 30, 30], 7.5)

    sow = adv.get("sow")
    if sow:
        pdf.h1("Date de semis")
        pdf.p(f"Meilleur semis sans irrigation : {sow['best_now']} aujourd'hui "
              f"(rendement relatif {sow['y_now']:.0%}), {sow['best_fut']} dans le futur "
              f"({sow['y_fut']:.0%}). Semis le plus économe en eau : {sow['low_now']} "
              f"aujourd'hui, {sow['low_fut']} dans le futur.")

    sens = adv.get("sens")
    if sens is not None and sens["Amplitude eau"].max() >= 1:
        pdf.h1("Sensibilité : quels paramètres comptent le plus ?")
        top = sens.sort_values("Amplitude eau", ascending=False).head(6)
        pdf.table(["Paramètre (variation)", "Eau à prélever, bas (mm)", "haut (mm)"],
                  [[r["Paramètre"], f"{r['Eau bas']:.0f}", f"{r['Eau haut']:.0f}"]
                   for _, r in top.iterrows()], [100, 45, 45], 8.5)

    d_now, d_fut = adv["daily"]["Aujourd'hui"], adv["daily"]["Futur"]
    days = [int(x) for x in d_now["Jour"]]
    if len(days) > 1:
        pdf.curves(
            "Eau manquante dans le sol au fil du cycle (mm)",
            "Quand la courbe dépasse le seuil de stress (pointillé), la plante manque d'eau. "
            "Les remontées brutales correspondent aux pluies ou aux irrigations.",
            days, [("Aujourd'hui", [float(v) for v in d_now["Dr"]], C_BASE, False),
                   ("Futur", [float(v) for v in d_fut["Dr"]], C_FUT, False),
                   ("Seuil de stress", [float(v) for v in d_now["RAW"]], C_ETC, True)],
            ct, markers=False, vgrid=True)
        pdf.curves(
            "Coefficient de stress Ks (1 = aucun stress)",
            "Plus la courbe descend sous 1, plus la plante réduit sa consommation d'eau "
            "et son rendement.",
            days, [("Aujourd'hui", [float(v) for v in d_now["Ks"]], C_BASE, False),
                   ("Futur", [float(v) for v in d_fut["Ks"]], C_FUT, False)],
            ct, markers=False, vgrid=True)
    pdf.p("Limites : pluies journalières synthétiques, sol homogène, durée de cycle fixe, pas "
          "d'effet du CO2 ni de la salinité, Ky moyen sur le cycle, aucune calibration sur "
          "des mesures de terrain. Lire ces résultats comme des ordres de grandeur.", 8.5)


def interpret(base, fut, inp):
    """Explications en langage simple et conseils (liste de phrases)."""
    season, tb, tf, start, end = facts(base, fut, inp)
    etc, gb, gf = tb["ETc (mm)"], tb["Besoin brut (mm)"], tf["Besoin brut (mm)"]
    cover = (1 - tb["Besoin net (mm)"] / etc) * 100 if etc else 0
    eto_b = (base["ETo (mm/j)"] * cwr.DAYS).sum()
    eto_f = (fut["ETo (mm/j)"] * cwr.DAYS).sum()
    paras = [
        f"{inp['crop']} semé le {dfr(start)} et récolté vers le {dfr(end)} "
        f"({sum(inp['stages'])} jours). Sur ce cycle, la culture consomme environ "
        f"{tb['ETc (mm)']:.0f} mm d'eau. La pluie en fournit une grande partie : elle couvre "
        f"environ {cover:.0f} % des besoins. Le reste doit venir de l'irrigation."]
    if gb < 1:
        paras.append("Aujourd'hui, la pluie suffit : la culture peut être conduite sans irrigation "
                     "dans ces hypothèses.")
    else:
        pk = base["Besoin net (mm)"].idxmax()
        paras.append(
            f"Aujourd'hui, il manque {tb['Besoin net (mm)']:.0f} mm d'eau après la pluie. "
            f"Comme le système d'irrigation perd une partie de l'eau (efficacité {inp['eff']} %), "
            f"il faut en puiser {gb:.0f} mm, soit {gb:.0f} litres par m2 ou {round(gb) * 10} m3 "
            f"par hectare. Le mois le plus sec pour la culture est {pk.lower()} "
            f"({base.loc[pk, 'Besoin net (mm)']:.0f} mm manquants).")
    word = "augmente" if gf > gb + 1 else ("diminue" if gf < gb - 1 else "change peu")
    pct = f", soit {(gf - gb) / gb * 100:+.0f} %" if gb > 0 else ""
    paras.append(
        f"Dans le scénario futur ({inp['d_t']:+.1f} °C, {inp['d_p']:+d} % de pluie), "
        f"l'air est plus asséchant : l'évaporation annuelle passe de {eto_b:.0f} à {eto_f:.0f} mm. "
        f"La culture consomme {tf['ETc (mm)']:.0f} mm et la pluie utile passe de "
        f"{tb['Pluie efficace (mm)']:.0f} à {tf['Pluie efficace (mm)']:.0f} mm. Le besoin "
        f"d'eau à puiser {word} : {gb:.0f} mm -> {gf:.0f} mm ({gf - gb:+.0f} mm{pct}), "
        f"soit {round(gf - gb) * 10:+d} m3 par hectare.")
    new = [m for m in season[season].index if base.loc[m, "Besoin net (mm)"] < 0.5
           and fut.loc[m, "Besoin net (mm)"] >= 0.5]
    if new:
        paras.append("Mois qui deviennent déficitaires dans le futur : " + ", ".join(new).lower() + ".")

    tips = []
    if gf > gb * 1.2 and gf - gb > 10:
        tips += ["Prévoir plus d'eau : le besoin d'irrigation augmente nettement.",
                 "Améliorer l'efficacité du système (goutte à goutte, canaux étanches) pour "
                 "limiter les pertes.",
                 "Étudier un autre mois de semis pour mieux profiter des pluies.",
                 "Choisir des variétés à cycle court ou tolérantes à la sécheresse.",
                 "Garder l'humidité du sol (paillage, résidus de culture)."]
    elif gf < gb * 0.8:
        tips.append("Le besoin diminue dans ce scénario, mais cela dépend beaucoup de la pluie "
                    "supposée : testez d'autres scénarios.")
    else:
        tips.append("Le besoin varie peu dans ce scénario, mais surveillez les mois de "
                    "transition entre saison des pluies et saison sèche.")
    if gb >= 1 and inp["eff"] < 70:
        tips.append(f"Avec un système à 90 % d'efficacité, il suffirait de puiser "
                    f"{tb['Besoin net (mm)'] / 0.9:.0f} mm au lieu de {gb:.0f} mm aujourd'hui.")
    tips.append("Pour savoir l'effet sur le rendement, utilisez AquaCrop ; pour un calendrier "
                "d'arrosage précis, CROPWAT.")
    return paras, tips


def build_pdf(inp, clim, base, fut, adv=None) -> bytes:
    pdf = Report(format="A4")
    pdf.set_margins(10, 12, 10)
    pdf.set_auto_page_break(True, 16)
    pdf.alias_nb_pages()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 18)
    pdf.set_text_color(*C_BASE)
    pdf.multi_cell(0, 9, S(inp.get("title") or "Besoins en eau des cultures"),
                   new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0)
    pdf.set_font("Helvetica", "", 9)
    sub = datetime.date.today().strftime("%d/%m/%Y")
    pdf.cell(0, 5, S(f"{inp['author']} - {sub}" if inp.get("author") else sub),
             new_x="LMARGIN", new_y="NEXT")

    season, tb, tf, start, end = facts(base, fut, inp)
    gb, gf = tb["Besoin brut (mm)"], tf["Besoin brut (mm)"]
    pdf.h1("En résumé")
    pdf.box([
        f"Culture : {inp['crop']}, semée le {dfr(start)}, récolte vers le {dfr(end)}.",
        f"Eau consommée par la culture : environ {tb['ETc (mm)']:.0f} mm sur le cycle.",
        ("Aujourd'hui : la pluie suffit, pas d'irrigation nécessaire." if gb < 1 else
         f"Aujourd'hui : il faut irriguer, environ {gb:.0f} mm ({round(gb) * 10} m3 par hectare)."),
        f"Futur ({inp['d_t']:+.1f} °C, {inp['d_p']:+d} % de pluie) : environ {gf:.0f} mm "
        f"({round(gf) * 10} m3 par hectare).",
        "Repère : 1 mm d'eau = 1 litre par m2 = 10 m3 par hectare."])

    pdf.h1("Quand faut-il irriguer ?")
    for lab, d in (("Aujourd'hui", base), ("Futur", fut)):
        pdf.strip(lab, list(zip(d["ETc (mm)"], d["Besoin net (mm)"])))
    pdf.legend()

    pdf.h1("Ce que disent les chiffres")
    paras, tips = interpret(base, fut, inp)
    for t in paras:
        pdf.p(t)
    pdf.h1("Que faire ?")
    for t in tips:
        pdf.bullet(t)

    pdf.add_page()
    pdf.h1("Les graphiques")
    pdf.bars("Eau à apporter par irrigation (mm par mois)",
             "Plus la barre est haute, plus il manque d'eau ce mois-là après la pluie. "
             "Une barre absente signifie que la pluie suffit.",
             list(base["Besoin net (mm)"]), list(fut["Besoin net (mm)"]))
    pdf.bars("Eau consommée par la culture (mm par mois)",
             "Ce que la culture a besoin d'évaporer et de transpirer chaque mois. "
             "Elle est nulle hors saison de culture.",
             list(base["ETc (mm)"]), list(fut["ETc (mm)"]))
    pdf.bars("Pluie utile (mm par mois)",
             "Part de la pluie réellement utilisable par la plante. Comparez-la à la "
             "consommation : quand la pluie est plus basse, il faut irriguer.",
             list(base["Pluie efficace (mm)"]), list(fut["Pluie efficace (mm)"]))

    # ---------- Courbes ----------
    pdf.add_page()
    pdf.h1("Les courbes")
    months = list(range(12))
    mt = [(i, AB[i]) for i in months]
    bl = lambda d, c: [float(v) for v in d[c]]  # noqa: E731

    for lab, d, col in (("aujourd'hui", base, C_BASE), ("futur", fut, C_FUT)):
        pdf.curves(
            f"Bilan de l'eau : {lab} (mm par mois)",
            "Quand la courbe orange (eau consommée par la culture) passe au-dessus de la "
            "courbe bleue (pluie utile), la pluie ne suffit pas : il faut irriguer.",
            months,
            [("Eau consommée par la culture", bl(d, "ETc (mm)"), C_ETC, False),
             ("Pluie utile", bl(d, "Pluie efficace (mm)"), C_RAIN, False)], mt)

    pdf.curves(
        "Eau à puiser, cumulée sur l'année (mm)",
        "Total de l'eau à prélever depuis le début de l'année. Plus la courbe monte "
        "vite, plus la période est exigeante en eau.",
        months,
        [("Aujourd'hui", list(accumulate(bl(base, "Besoin brut (mm)"))), C_BASE, False),
         ("Futur", list(accumulate(bl(fut, "Besoin brut (mm)"))), C_FUT, False)], mt)

    ev_a = [float(v) * n for v, n in zip(base["ETo (mm/j)"], cwr.DAYS)]
    ev_f = [float(v) * n for v, n in zip(fut["ETo (mm/j)"], cwr.DAYS)]
    pdf.curves(
        "Pluie contre évaporation (mm par mois)",
        "Les mois où l'évaporation (orange) dépasse la pluie (bleu) sont ceux où l'air "
        "assèche plus qu'il ne pleut. Trait plein = aujourd'hui, pointillé = futur.",
        months,
        [("Pluie", bl(base, "Pluie (mm)"), C_RAIN, False),
         ("Pluie, futur", bl(fut, "Pluie (mm)"), C_RAIN, True),
         ("Évaporation", ev_a, C_ETC, False),
         ("Évaporation, futur", ev_f, C_ETC, True)], mt)

    pdf.curves(
        "Évaporation de référence (mm par jour)",
        "Plus la valeur est élevée, plus l'air est asséchant ce mois-là.",
        months,
        [("Aujourd'hui", bl(base, "ETo (mm/j)"), C_BASE, False),
         ("Futur", bl(fut, "ETo (mm/j)"), C_FUT, False)], mt, zero=False)

    tmin = [float(v) for v in clim[cwr.COLS[0]]]
    tmax = [float(v) for v in clim[cwr.COLS[1]]]
    dt = float(inp["d_t"])
    pdf.curves(
        "Températures (°C)",
        "Températures mensuelles minimale et maximale. Trait plein = climat de départ, "
        "pointillé = climat avec la hausse de température du scénario.",
        months,
        [("Max", tmax, C_HOT, False), ("Min", tmin, C_BASE, False),
         ("Max, futur", [v + dt for v in tmax], C_HOT, True),
         ("Min, futur", [v + dt for v in tmin], C_BASE, True)], mt, zero=False)

    days, kcs, eta, etf = cycle_curves(base, fut, inp)
    st = inp["stages"]
    last = len(days) - 1
    bounds = [0, st[0], st[0] + st[1], st[0] + st[1] + st[2], last]
    ct = [(min(b, last), str(min(b, last))) for b in bounds]
    pdf.curves(
        "Coefficient de la culture (Kc) au fil du cycle",
        "Le Kc traduit les besoins de la plante : faible au semis, maximal à pleine "
        "croissance, puis il redescend. L'axe compte les jours depuis le semis ; les "
        "traits verticaux séparent les 4 stades.",
        days, [("Kc", kcs, C_GREEN, False)], ct, markers=False, vgrid=True)

    pdf.curves(
        "Eau consommée par la culture, jour par jour (mm par jour)",
        "Besoin quotidien de la culture selon son âge et le climat du mois.",
        days, [("Aujourd'hui", eta, C_BASE, False), ("Futur", etf, C_FUT, False)], ct,
        markers=False, vgrid=True)

    pdf.curves(
        "Eau consommée cumulée sur le cycle (mm)",
        "Total de l'eau consommée par la culture depuis le semis jusqu'à la récolte.",
        days, [("Aujourd'hui", list(accumulate(eta)), C_BASE, False),
               ("Futur", list(accumulate(etf)), C_FUT, False)], ct,
        markers=False, vgrid=True)

    if adv:
        try:
            advanced_pages(pdf, adv, ct)
        except Exception as e:  # le rapport de base reste disponible
            pdf.add_page()
            pdf.p(f"L'analyse avancée n'a pas pu être ajoutée au rapport : {e}", 9)

    pdf.add_page()
    pdf.h1("Les données utilisées")
    k, s = inp["kc"], inp["stages"]
    pdf.table(["Paramètre", "Valeur"], [
        ["Lieu", f"{inp['lat']:.3f}, {inp['lon']:.3f} (altitude {inp['alt']:.0f} m)"],
        ["Culture et date de semis", f"{inp['crop']}, {dfr(start)}"],
        ["Durée des 4 stades (jours)", f"{s[0]} / {s[1]} / {s[2]} / {s[3]}"],
        ["Coefficients de culture (Kc)", f"{k[0]:.2f} / {k[1]:.2f} / {k[2]:.2f}"],
        ["Efficacité d'irrigation", f"{inp['eff']} %"],
        ["Scénario futur", f"{inp['d_t']:+.1f} °C ; {inp['d_p']:+d} % de pluie"]],
        [70, 120], 9)
    if pdf.will_page_break(8 + 5.5 * 13 + 8):
        pdf.add_page()
    pdf.p("Climat mensuel de départ", 10, True)
    pdf.table(["Mois", "T min", "T max", "Humidité %", "Vent km/j", "Soleil h/j", "Pluie mm"],
              [[AB[i]] + [f"{clim.iloc[i][c]:.1f}" for c in cwr.COLS] for i in range(12)],
              [22] + [28] * 6, 8)

    pdf.h1("Comment les chiffres sont calculés")
    pdf.p("1. On estime l'évaporation que provoque le climat (température, humidité, vent, "
          "soleil) avec la méthode internationale FAO Penman-Monteith.\n"
          "2. On l'ajuste à la culture et à son âge pour obtenir l'eau qu'elle consomme.\n"
          "3. On retire la pluie utile : ce qui manque est l'eau à apporter.\n"
          "4. On divise par l'efficacité du système d'irrigation pour obtenir l'eau à puiser.\n"
          "Le scénario futur ajoute la hausse de température et la variation de pluie choisies "
          "à chaque mois.")

    pdf.h1("Détail mois par mois")
    if pdf.will_page_break(8 + 5.5 * 13 + 6):
        pdf.add_page()
    groups = ["Évaporation", "Consommation", "Pluie utile", "À apporter", "À puiser"]
    pdf.set_font("Helvetica", "B", 7.5)
    pdf.set_fill_color(*C_HEAD)
    pdf.cell(20, 6, "", border=1, fill=True)
    for g in groups:
        pdf.cell(34, 6, S(g), border=1, align="C", fill=True)
    pdf.ln()
    cols = ["ETo (mm/j)", "ETc (mm)", "Pluie efficace (mm)", "Besoin net (mm)", "Besoin brut (mm)"]
    pdf.table(["Mois"] + ["Auj.", "Futur"] * 5,
              [[AB[i]] + [f"{d.iloc[i][c]:.1f}" for c in cols for d in (base, fut)]
               for i in range(12)], [20] + [17] * 10, 7.5)
    pdf.p("Évaporation en mm par jour ; autres colonnes en mm par mois. Auj. = aujourd'hui.", 8)

    pdf.h1("Lexique")
    for t in ("Évaporation de référence (ETo) : eau perdue par un gazon bien arrosé selon le climat.",
              "Eau consommée par la culture (ETc) : cette évaporation ajustée à la culture.",
              "Pluie utile (pluie efficace) : part de la pluie que la plante peut utiliser.",
              "À apporter (besoin net) : ce qui manque après la pluie utile.",
              "À puiser (besoin brut) : à apporter, majoré des pertes du système d'irrigation.",
              "Ks (coefficient de stress) : 1 si la plante a assez d'eau, il baisse quand "
              "le sol s'assèche trop.",
              "Kc (coefficient cultural) : rapport entre l'eau que la culture consomme et "
              "l'évaporation de référence ; il change avec l'âge de la plante."):
        pdf.bullet(t)

    pdf.h1("À savoir avant de s'appuyer sur ces résultats")
    pdf.p("Il s'agit d'une estimation simplifiée, calculée mois par mois, sans réserve d'eau du "
          "sol ni calendrier d'arrosage précis ni calcul de rendement. Le scénario futur est une "
          "hypothèse, pas une prévision : il ne tient pas compte de la variabilité d'une année "
          "à l'autre. Comparez ces résultats avec CROPWAT avant toute décision importante.")
    pdf.p("Référence : Allen, R.G., Pereira, L.S., Raes, D., Smith, M. (1998). Crop "
          "evapotranspiration: guidelines for computing crop water requirements. FAO Irrigation "
          "and Drainage Paper 56.", 8.5)
    return bytes(pdf.output())
