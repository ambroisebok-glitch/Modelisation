"""Rapport PDF en langage simple : résumé, calendrier, graphiques, conseils, lexique."""
import datetime

from fpdf import FPDF

import cwr

AB = ["Jan", "Fév", "Mar", "Avr", "Mai", "Jun", "Jul", "Aoû", "Sep", "Oct", "Nov", "Déc"]
C_BASE, C_FUT, C_HEAD = (31, 111, 139), (183, 121, 31), (225, 236, 240)
C_OK, C_WARN, C_OFF = (140, 190, 140), (235, 170, 75), (225, 225, 225)


def S(t) -> str:
    for a, b in (("−", "-"), ("–", "-"), ("’", "'"), ("≥", ">="), ("≤", "<="),
                 ("≈", "~"), ("→", "->"), ("³", "3"), ("²", "2")):
        t = str(t).replace(a, b)
    return t.encode("latin-1", "replace").decode("latin-1")


def dfr(d):
    return f"{d.day} {cwr.MONTHS[d.month - 1].lower()}"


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


def facts(base, fut, inp):
    season = base["ETc (mm)"] > 0
    tb, tf = base[season].sum(), fut[season].sum()
    start = datetime.date(2026, inp["plant_month"] + 1, inp["plant_day"])
    end = start + datetime.timedelta(days=sum(inp["stages"]) - 1)
    return season, tb, tf, start, end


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


def build_pdf(inp, clim, base, fut) -> bytes:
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
              "À puiser (besoin brut) : à apporter, majoré des pertes du système d'irrigation."):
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
