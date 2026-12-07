"""Génération du rapport PDF (résultats détaillés et explications)."""
import datetime

from fpdf import FPDF

import cwr

AB = ["Jan", "Fév", "Mar", "Avr", "Mai", "Jun", "Jul", "Aoû", "Sep", "Oct", "Nov", "Déc"]
C_BASE, C_FUT, C_HEAD = (31, 111, 139), (183, 121, 31), (225, 236, 240)


def S(t) -> str:
    """Rend le texte compatible avec la police Helvetica (latin-1)."""
    for a, b in (("−", "-"), ("–", "-"), ("’", "'"), ("≥", ">="), ("≤", "<="),
                 ("≈", "~"), ("→", "->"), ("Δ", "d"), ("³", "3")):
        t = str(t).replace(a, b)
    return t.encode("latin-1", "replace").decode("latin-1")


class Report(FPDF):
    def footer(self):
        self.set_y(-12)
        self.set_font("Helvetica", "", 8)
        self.set_text_color(110)
        self.cell(0, 8, S(f"Besoins en eau des cultures - Page {self.page_no()}/{{nb}}"),
                  align="C")
        self.set_text_color(0)

    def h1(self, t):
        self.ln(3)
        self.set_font("Helvetica", "B", 13)
        self.set_text_color(*C_BASE)
        self.cell(0, 8, S(t), new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(0)

    def p(self, t, size=10):
        self.set_font("Helvetica", "", size)
        self.multi_cell(0, 5, S(t), new_x="LMARGIN", new_y="NEXT")
        self.ln(1.5)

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

    def bars(self, title, a, b, unit="mm"):
        h = 38
        if self.will_page_break(h + 22):
            self.add_page()
        self.set_font("Helvetica", "B", 10)
        self.cell(0, 6, S(f"{title} ({unit})"), new_x="LMARGIN", new_y="NEXT")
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
                self.rect(x0 + i * gw + gw * 0.12 + k * gw * 0.38, y0 + h - bh,
                          gw * 0.38, bh, style="F")
            self.set_xy(x0 + i * gw, y0 + h + 1)
            self.cell(gw, 4, AB[i], align="C")
        self.set_fill_color(*C_BASE)
        self.rect(x0, y0 + h + 7, 3, 3, style="F")
        self.set_xy(x0 + 4, y0 + h + 6)
        self.cell(22, 5, S("Référence"))
        self.set_fill_color(*C_FUT)
        self.rect(x0 + 28, y0 + h + 7, 3, 3, style="F")
        self.set_xy(x0 + 32, y0 + h + 6)
        self.cell(22, 5, "Futur")
        self.set_draw_color(0)
        self.set_y(y0 + h + 14)


def interpret(base, fut, inp):
    """Textes explicatifs générés à partir des résultats."""
    season = base["ETc (mm)"] > 0
    names = [m for m, s in season.items() if s]
    tb, tf = base[season].sum(), fut[season].sum()
    cover = tb["Pluie efficace (mm)"] / tb["ETc (mm)"] * 100 if tb["ETc (mm)"] else 0
    gb, gf = tb["Besoin brut (mm)"], tf["Besoin brut (mm)"]
    eto_b = (base["ETo (mm/j)"] * cwr.DAYS).sum()
    eto_f = (fut["ETo (mm/j)"] * cwr.DAYS).sum()
    out = []
    out.append(
        f"Saison de culture : {inp['crop']} semé le {inp['plant_day']} "
        f"{cwr.MONTHS[inp['plant_month']].lower()}, cycle de {sum(inp['stages'])} jours "
        f"({names[0]} à {names[-1]}). En climat de référence, la culture évapotranspire "
        f"{tb['ETc (mm)']:.0f} mm (ETc) et la pluie efficace de la saison atteint "
        f"{tb['Pluie efficace (mm)']:.0f} mm. Sur l'ensemble de la saison, la pluie efficace "
        f"représente {cover:.0f} % de l'ETc, mais elle est inégalement répartie : "
        "le besoin d'irrigation apparaît dans les mois où la pluie efficace est inférieure à l'ETc.")
    pk = base["Besoin net (mm)"].idxmax()
    if gb < 1:
        out.append("Irrigation de référence : la culture est pratiquement pluviale. La pluie "
                   "efficace suffit à couvrir la demande mensuelle, sans apport d'eau nécessaire "
                   "dans ces hypothèses.")
    else:
        out.append(
            f"Irrigation de référence : le besoin net est de {tb['Besoin net (mm)']:.0f} mm. "
            f"Avec une efficacité d'irrigation de {inp['eff']} %, il faut prélever "
            f"{gb:.0f} mm bruts, soit environ {round(gb) * 10} m3 par hectare. Le mois le plus "
            f"exigeant est {pk.lower()} ({base.loc[pk, 'Besoin net (mm)']:.0f} mm nets).")
    sens = "hausse" if gf > gb else "baisse"
    pct = f"{(gf - gb) / gb * 100:+.0f} %" if gb > 0 else "variation relative non définie"
    out.append(
        f"Scénario futur : {inp['d_t']:+.1f} °C et {inp['d_p']:+d} % de pluie. L'ETo annuelle "
        f"passe de {eto_b:.0f} à {eto_f:.0f} mm ({(eto_f - eto_b) / eto_b * 100:+.1f} %) "
        f"et l'ETc de la saison de {tb['ETc (mm)']:.0f} à {tf['ETc (mm)']:.0f} mm. La pluie "
        f"efficace passe de {tb['Pluie efficace (mm)']:.0f} à {tf['Pluie efficace (mm)']:.0f} mm. "
        f"Le besoin brut en irrigation est en {sens} : {gb:.0f} mm -> {gf:.0f} mm "
        f"({gf - gb:+.0f} mm, {pct}), soit {round(gf - gb) * 10:+d} m3/ha.")
    new = [m for m in names if base.loc[m, "Besoin net (mm)"] < 0.5
           and fut.loc[m, "Besoin net (mm)"] >= 0.5]
    if new:
        out.append("Mois devenant déficitaires dans le futur : " + ", ".join(new).lower() + ".")
    if gf > gb * 1.2 and gf - gb > 10:
        rec = ("Le besoin d'irrigation augmente sensiblement. Pistes à évaluer : irrigation "
               "d'appoint, amélioration de l'efficacité du système, ajustement de la date de "
               "semis, variétés à cycle plus court ou tolérantes à la sécheresse, gestion de "
               "l'humidité du sol (paillage). L'effet sur le rendement doit être testé avec AquaCrop.")
    elif gf < gb * 0.8:
        rec = ("Le besoin d'irrigation diminue dans ce scénario. Cette conclusion dépend "
               "fortement de l'hypothèse de pluie : à vérifier avec plusieurs scénarios.")
    else:
        rec = ("Le besoin d'irrigation varie peu dans ce scénario, mais les mois de transition "
               "doivent être surveillés. Testez d'autres scénarios (RCP/SSP, modèles) pour "
               "mesurer l'incertitude.")
    return out, rec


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
    if inp.get("author"):
        sub = f"{inp['author']} - {sub}"
    pdf.cell(0, 5, S(sub), new_x="LMARGIN", new_y="NEXT")

    pdf.h1("1. Données d'entrée")
    k, s = inp["kc"], inp["stages"]
    pdf.table(["Paramètre", "Valeur"], [
        ["Position", f"{inp['lat']:.4f}, {inp['lon']:.4f} (altitude {inp['alt']:.0f} m)"],
        ["Culture", inp["crop"]],
        ["Kc (initial / mi-saison / fin)", f"{k[0]:.2f} / {k[1]:.2f} / {k[2]:.2f}"],
        ["Stades (j) : ini / dév. / mi / fin", f"{s[0]} / {s[1]} / {s[2]} / {s[3]}"],
        ["Date de semis", f"{inp['plant_day']} {cwr.MONTHS[inp['plant_month']].lower()}"],
        ["Efficacité d'irrigation", f"{inp['eff']} %"],
        ["Scénario futur", f"{inp['d_t']:+.1f} °C ; {inp['d_p']:+d} % de pluie"],
    ], [75, 115], 9)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 6, S("Climat mensuel de référence"), new_x="LMARGIN", new_y="NEXT")
    pdf.table(["Mois"] + cwr.COLS,
              [[AB[i]] + [f"{clim.iloc[i][c]:.1f}" for c in cwr.COLS] for i in range(12)],
              [22] + [28] * 6, 8)

    pdf.h1("2. Méthode")
    pdf.p("L'évapotranspiration de référence (ETo) est calculée par la méthode FAO-56 "
          "Penman-Monteith à partir des températures, de l'humidité, du vent à 2 m et de "
          "l'insolation. L'évapotranspiration de la culture est ETc = Kc x ETo, avec un Kc "
          "variable selon les stades de croissance. La pluie efficace est estimée par la méthode "
          "USDA SCS mensuelle. Le besoin net en irrigation est max(0, ETc - pluie efficace) ; "
          "le besoin brut est le besoin net divisé par l'efficacité d'irrigation. Le scénario "
          "futur applique à chaque mois la hausse de température et la variation de pluie "
          "indiquées (méthode des deltas).")

    pdf.h1("3. Résultats et interprétation")
    season = base["ETc (mm)"] > 0
    tb, tf = base[season].sum(), fut[season].sum()
    rows = []
    for c in ("ETc (mm)", "Pluie efficace (mm)", "Besoin net (mm)", "Besoin brut (mm)"):
        a, b = tb[c], tf[c]
        rows.append([c.replace(" (mm)", "") + " (saison, mm)", f"{a:.0f}", f"{b:.0f}",
                     f"{b - a:+.0f}", f"{(b - a) / a * 100:+.0f} %" if a > 0 else "n/a"])
    pdf.table(["Indicateur", "Référence", "Futur", "Écart", "Variation"], rows,
              [70, 30, 30, 30, 30], 9)
    paras, rec = interpret(base, fut, inp)
    for t in paras:
        pdf.p(t)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 6, "Recommandations", new_x="LMARGIN", new_y="NEXT")
    pdf.p(rec)

    pdf.bars("Besoin net en irrigation par mois", list(base["Besoin net (mm)"]),
             list(fut["Besoin net (mm)"]))
    pdf.bars("ETc par mois", list(base["ETc (mm)"]), list(fut["ETc (mm)"]))
    pdf.bars("Pluie efficace par mois", list(base["Pluie efficace (mm)"]),
             list(fut["Pluie efficace (mm)"]))

    pdf.h1("4. Détail mensuel")
    cols = ["ETo (mm/j)", "ETc (mm)", "Pluie efficace (mm)", "Besoin net (mm)", "Besoin brut (mm)"]
    head = ["Mois"]
    for lab in ("ETo", "ETc", "Pe", "Net", "Brut"):
        head += [f"{lab} réf", f"{lab} fut"]
    rows = [[AB[i]] + [f"{d.iloc[i][c]:.1f}" for c in cols for d in (base, fut)]
            for i in range(12)]
    pdf.table(head, rows, [20] + [17] * 10, 7.5)
    pdf.p("ETo en mm/j ; autres colonnes en mm par mois. Pe = pluie efficace. "
          "Réf = climat de référence ; fut = scénario futur.", 8)

    pdf.h1("5. Limites")
    pdf.p("Bilan mensuel simplifié, sans réserve en eau du sol ni calendrier d'irrigation "
          "détaillé : pour cela, utiliser CROPWAT. Aucun calcul de rendement : utiliser AquaCrop. "
          "Le scénario par deltas ne représente ni la variabilité interannuelle ni l'incertitude "
          "des modèles climatiques ; des projections CMIP6 corrigées du biais sont préférables "
          "pour une étude. Les résultats doivent être comparés à CROPWAT avant tout usage "
          "opérationnel.")
    pdf.h1("Référence")
    pdf.p("Allen, R.G., Pereira, L.S., Raes, D., Smith, M. (1998). Crop evapotranspiration: "
          "guidelines for computing crop water requirements. FAO Irrigation and Drainage "
          "Paper 56.", 9)
    return bytes(pdf.output())
