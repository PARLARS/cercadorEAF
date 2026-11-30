#!/usr/bin/env python3
"""Cerques CQL directament sobre els EAF del corpus Parlars.Dial.1.0.

Cada vegada que s'executa, llig els 20 EAF originals (només en lectura) i hi
aplica la consulta. Admet la mateixa CQL que cerca.py: tokens, lemes,
etiquetes, seqüències, repeticions i within (<u>, <doc>, marques de transcripció).
No fa servir els fitxers verticals de «Sketch Engine/vert» ni envia res fora.

Ús:
    python3 cerca_eaf.py '[tag=".*\\.ifi\\..*"]' -o passat_simple
    python3 cerca_eaf.py '[lemma="anar" & pos="vaux"] [tag=".*\\.inf"] within <u tipus="informant"/>' -o perifrastic
    python3 cerca_eaf.py '[lemma="dir"]' -f doc.id

Els resultats es desen a ../Resultats/<nom>.xlsx, amb 6 fulls: «Casos», «Freqüències»,
«Freqüències informants», «Subdialecte informants», «Text i sexe informants» i
«Subdialecte i dècada inf.».
"""
import argparse
import collections
import contextlib
import glob
import io
import os
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET

AQUI = os.path.dirname(os.path.abspath(__file__))
PROJECTE = os.path.dirname(AQUI)
sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.join(PROJECTE, "Sketch Engine"))
import cerca  # noqa: E402  motor de consultes CQL
import eaf_a_vert  # noqa: E402  lectura dels EAF (capes, marques, etiquetes)

DADES = eaf_a_vert.DADES  # es pot canviar amb --dades o la variable PARLARS_EAF


def troba_dades(indicada=None):
    """Carpeta dels EAF: --dades, PARLARS_EAF, la carpeta per defecte o, si no hi és,
    la primera carpeta del projecte que continga fitxers .eaf i el fitxer de metadades."""
    for c in (indicada, os.environ.get("PARLARS_EAF"), eaf_a_vert.DADES):
        if c and os.path.isdir(c):
            return os.path.abspath(c)
    for arrel, _, noms in sorted(os.walk(PROJECTE)):
        if any(n.lower().endswith(".eaf") for n in noms) and any(es_metadades(n) for n in noms):
            return arrel
    sys.exit("No he trobat la carpeta dels EAF. Indica-la amb --dades <carpeta>.")
RESULTATS = os.path.join(PROJECTE, "Resultats")

COLUMNES = ["text", "id_text", "nom_parlant", "codi_parlant", "naixement", "sexe", "tipus_parlant",
            "subdialecte", "context_anterior", "forma", "context_posterior", "lema", "intervencio",
            "etiqueta", "temps", "id_anotacio"]
# «intervencio_alineada» es calcula per a avisar en pantalla, però no va a la taula.


def es_metadades(nom):
    """Fitxer de metadades: «…Metadades.xlsx», en majúscules o minúscules
    (p. ex. «1. Parlars.Dial.1.0_Metadades.xlsx» o «1.Parlars.Dial.1.0_Metadades.xlsx» de Zenodo)."""
    n = nom.lower()
    return n.endswith(".xlsx") and "metadades" in n and not n.startswith("~$")


def fitxer_metadades():
    trobats = sorted(os.path.join(DADES, n) for n in os.listdir(DADES) if es_metadades(n))
    if not trobats:
        sys.exit(f"No he trobat el fitxer de metadades (…Metadades.xlsx) a {DADES}")
    return trobats[0]


COLUMNES_METADADES = {"Nom conversa", "Codi parlant", "Tipus parlant", "Any naixement", "Nom usat al text"}


def tria_full(cami):
    """Nom del full pseudonimitzat. Si no es diu «Parlars 1.0 (metadades)», s'accepta l'únic
    full del llibre, sempre que tinga les columnes esperades. Si n'hi ha més d'un, no se'n
    tria cap (podria haver-hi un full amb noms reals)."""
    import openpyxl
    wb = openpyxl.load_workbook(cami, read_only=True, data_only=True)
    if eaf_a_vert.FULL_METADADES in wb.sheetnames:
        return eaf_a_vert.FULL_METADADES
    if len(wb.sheetnames) == 1:
        full = wb.sheetnames[0]
        cap = {str(c).strip() for c in next(wb[full].iter_rows(max_row=1, values_only=True)) if c}
        falten = COLUMNES_METADADES - cap
        if falten:
            sys.exit(f"Al full «{full}» de les metadades falten les columnes: {', '.join(sorted(falten))}")
        return full
    sys.exit(f"Les metadades tenen diversos fulls ({', '.join(wb.sheetnames)}) i cap no es diu "
             f"«{eaf_a_vert.FULL_METADADES}». Indica quin és el pseudonimitzat canviant FULL_METADADES "
             f"a Sketch Engine/eaf_a_vert.py.")


def noms_parlants(cami):
    """(conversa, codi) -> (nom usat al text, id del text). Només el full pseudonimitzat."""
    import openpyxl
    wb = openpyxl.load_workbook(cami, read_only=True, data_only=True)
    files = list(wb[eaf_a_vert.FULL_METADADES].iter_rows(values_only=True))
    idx = {str(c).strip(): i for i, c in enumerate(files[0]) if c}
    g = lambda f, c: "" if c not in idx or f[idx[c]] is None else unicodedata.normalize("NFC", str(f[idx[c]]).strip())
    return {(g(f, "Nom conversa"), g(f, "Codi parlant")): (g(f, "Nom usat al text"), g(f, "ID del text"))
            for f in files[1:] if f and g(f, "Codi parlant")}


def intervencions(cami):
    """id d'anotació -> (text de la intervenció, si tokens, lemes i etiquetes estan alineats).
    També torna les intervencions de tots els parlants ordenades pel temps d'inici:
    llista de (id d'anotació, codi del parlant, text)."""
    arrel = ET.parse(cami).getroot()
    temps = {ts.get("TIME_SLOT_ID"): (int(ts.get("TIME_VALUE")) if ts.get("TIME_VALUE") else None)
             for ts in arrel.iter("TIME_SLOT")}
    tiers = {t.get("TIER_ID"): t for t in arrel.iter("TIER")}
    res, ordre = {}, []
    for tid, tier in tiers.items():
        if tier.get("PARENT_REF") or tid + "_tokenitzada" not in tiers:
            continue
        capes = [eaf_a_vert.cadena_ordenada(tiers[tid + s].iter("REF_ANNOTATION")) if tid + s in tiers else {}
                 for s in ("_tokenitzada", "_lemmatitzada", "_linginfo")]
        darrer = 0  # una anotació sense temps hereta el de l'anterior de la mateixa capa
        for k, a in enumerate(tier.iter("ALIGNABLE_ANNOTATION")):
            aid = a.get("ANNOTATION_ID")
            n = [len(c.get(aid, [])) for c in capes]
            text = (a.findtext("ANNOTATION_VALUE") or "").strip()
            res[aid] = (text, n[0] == n[1] == n[2])
            ini = temps.get(a.get("TIME_SLOT_REF1"))
            darrer = ini if ini is not None else darrer
            if text:
                ordre.append((darrer, k, aid, tid, text))
    ordre.sort(key=lambda x: (x[0], x[1]))
    return res, [(aid, tid, text) for _, _, aid, tid, text in ordre]


def entorn(llista, aid, n):
    """Les n intervencions anteriors i les n posteriors a la d'id aid, amb el codi del parlant.
    Torna (abans, actual, després) en text."""
    pos = next((k for k, x in enumerate(llista) if x[0] == aid), None)
    if pos is None:
        return None
    fmt = lambda x: f"[{x[1]}] {x[2]}"
    abans = " ‖ ".join(fmt(x) for x in llista[max(0, pos - n):pos])
    despres = " ‖ ".join(fmt(x) for x in llista[pos + 1:pos + 1 + n])
    return (abans + " ‖ " if abans else ""), fmt(llista[pos]), (" ‖ " + despres if despres else "")


def carrega():
    eaf_a_vert.METADADES = fitxer_metadades()
    eaf_a_vert.FULL_METADADES = tria_full(eaf_a_vert.METADADES)
    parlants = eaf_a_vert.llig_metadades()
    noms = noms_parlants(eaf_a_vert.METADADES)
    fitxers = sorted(p for p in glob.glob(os.path.join(DADES, "*")) if os.path.splitext(p)[1].lower() == ".eaf")
    fonts, info = [], {}
    for cami in fitxers:
        with contextlib.redirect_stdout(io.StringIO()):
            doc_id, linies, _ = eaf_a_vert.processa(cami, parlants)
        fonts.append(linies)
        info[doc_id] = intervencions(cami)
    return cerca.carrega_linies(fonts), info, noms


def fila(res, info, noms, n_context, n_interv=0):
    d, ui, i, fi = res
    u = d.us[ui]
    doc_id, codi = d.attrs.get("id", ""), u.get("parlant", "")
    nom, id_text = noms.get((re.sub(r"\d+$", "", doc_id), codi), ("", d.attrs.get("id_text", "")))
    per_id, ordre = info.get(doc_id, ({}, []))
    text_u, alineada = per_id.get(u.get("id", ""), ("", True))
    parts = entorn(ordre, u.get("id", ""), n_interv) if n_interv > 0 else None
    if parts:
        text_u = "".join(parts)
    esq, dre = cerca.context(d, i, fi, n_context)
    toks = d.toks[i:fi]
    return {
        "text": doc_id, "id_text": id_text or d.attrs.get("id_text", ""), "nom_parlant": nom,
        "codi_parlant": codi, "naixement": u.get("naixement", ""),
        "subdialecte": u.get("subdialecte", "") or d.attrs.get("subdialecte", ""),
        "context_anterior": esq, "forma": " ".join(t[0] for t in toks), "context_posterior": dre,
        "lema": " ".join(t[1] for t in toks), "intervencio": text_u,
        "etiqueta": " ".join(t[2] for t in toks),
        "temps": cerca.temps(u.get("inici", "")), "tipus_parlant": u.get("tipus", ""),
        "sexe": u.get("sexe", ""), "intervencio_alineada": "sí" if alineada else "NO",
        "id_anotacio": u.get("id", ""), "_parts_intervencio": parts,
    }


NOMÉS_INFORMANTS = (False, "u", [("tipus", False, re.compile("informant"))])


def frequencies(docs, files, withins, informants=False):
    """Casos i freqüència relativa per text i en el total del corpus.

    Mots = tokens que no són puntuació (sent, cm, guio) ni pauses (/, //).
    Amb informants=True, només es compten els casos i els mots dels parlants de tipus informant.
    Si la consulta té within de <u> o <doc>, també es dona la freqüència sobre els mots
    d'aquest subcorpus."""
    base = [NOMÉS_INFORMANTS] if informants else []
    if informants:
        files = [r for r in files if r["tipus_parlant"] == "informant"]
    qui = "dels informants" if informants else "del text"
    tots = cerca.paraules_subcorpus(docs, base, ["doc.id"])
    sub = cerca.paraules_subcorpus(docs, withins + base, ["doc.id"])
    hi_ha_sub = any(nom in ("u", "doc") for _, nom, _ in withins)
    casos = collections.Counter(r["text"] for r in files)
    subd = {d.attrs.get("id", ""): d.attrs.get("subdialecte", "") for d in docs}
    cap = ["text", "subdialecte", "casos" + (" (informants)" if informants else ""), f"mots {qui}",
           "freq. per 1.000 mots", "freq. per 10.000 mots", "freq. per milió de mots"]
    if hi_ha_sub:
        cap += ["mots del subcorpus consultat", "freq. per 1.000 mots del subcorpus",
                "freq. per 10.000 mots del subcorpus", "freq. per milió de mots del subcorpus"]
    taula = []
    rel = lambda n, m, k: round(k * n / m, 2) if m else 0
    for d in sorted(docs, key=lambda d: d.attrs.get("id", "")):
        t = d.attrs.get("id", "")
        n, m = casos[t], tots[(t,)]
        fila = [t, subd[t], n, m, rel(n, m, 1000), rel(n, m, 10000), rel(n, m, 1000000)]
        if hi_ha_sub:
            s = sub[(t,)]
            fila += [s, rel(n, s, 1000), rel(n, s, 10000), rel(n, s, 1000000)]
        taula.append(fila)
    n, m = len(files), sum(tots.values())
    total = ["TOTAL CORPUS", "", n, m, rel(n, m, 1000), rel(n, m, 10000), rel(n, m, 1000000)]
    if hi_ha_sub:
        s = sum(sub.values())
        total += [s, rel(n, s, 1000), rel(n, s, 10000), rel(n, s, 1000000)]
    taula.append(total)
    return cap, taula


def grups_informants(docs, files, withins):
    """Fulls 4-6: freqüències dels informants per subdialecte, per text i
    sexe, i per subdialecte i dècada de naixement. Sempre: casos del grup ÷ mots del grup."""
    claus = ["doc.id", "u.parlant", "u.subdialecte", "u.sexe", "u.naixement"]
    mots = cerca.paraules_subcorpus(docs, withins + [NOMÉS_INFORMANTS], claus)
    casos = collections.Counter((r["text"], r["codi_parlant"], r["subdialecte"], r["sexe"], str(r["naixement"]))
                                for r in files if r["tipus_parlant"] == "informant")
    subd_text = {d.attrs.get("id", ""): d.attrs.get("subdialecte", "") for d in docs}
    rel = lambda n, m, k: round(k * n / m, 2) if m else 0
    freq = lambda n, m: [n, m, rel(n, m, 1000), rel(n, m, 10000), rel(n, m, 1000000)]
    FQ = ["casos", "mots", "freq. per 1.000 mots", "freq. per 10.000 mots", "freq. per milió de mots"]

    def agrega(clau):
        g = collections.defaultdict(lambda: [0, 0, set()])
        for k, m in mots.items():
            g[clau(*k)][1] += m
            if m:
                g[clau(*k)][2].add((re.sub(r"\d+$", "", k[0]), k[1]))  # persona: conversa + codi (Costur1-3 = Costur)
        for k, n in casos.items():
            g[clau(*k)][0] += n
        return g

    def decada(any_):
        return f"{any_[:3]}0-{any_[:3]}9" if re.fullmatch(r"\d{4}", any_ or "") else "sense dada"

    fulls = []
    total_n, total_m = sum(casos.values()), sum(mots.values())
    # 1. per subdialecte
    g = agrega(lambda t, p, sd, sx, a: sd)
    taula = [[sd, len(v[2])] + freq(v[0], v[1]) for sd, v in sorted(g.items())]
    taula.append(["TOTAL INFORMANTS", sum(len(v[2]) for v in g.values())] + freq(total_n, total_m))
    fulls.append(("Subdialecte informants", "Freqüència per subdialecte del parlant. Només informants.",
                  ["subdialecte", "informants"] + FQ, taula))
    # 2. per text i sexe
    g = agrega(lambda t, p, sd, sx, a: (t, sx))
    taula = [[t, subd_text.get(t, ""), sx, len(v[2])] + freq(v[0], v[1]) for (t, sx), v in sorted(g.items())]
    for sx in sorted({k[1] for k in g}):
        vs = [v for k, v in g.items() if k[1] == sx]
        taula.append([f"TOTAL {sx}", "", sx, len(set().union(*(v[2] for v in vs)))] + freq(sum(v[0] for v in vs), sum(v[1] for v in vs)))
    fulls.append(("Text i sexe informants", "Freqüència de cada text separant homes i dones. Només informants.",
                  ["text", "subdialecte", "sexe", "informants"] + FQ, taula))
    # 3. per subdialecte i dècada (homes i dones junts)
    g = agrega(lambda t, p, sd, sx, a: (sd, decada(a)))
    taula = [[sd, dc, len(v[2])] + freq(v[0], v[1]) for (sd, dc), v in sorted(g.items())]
    taula.append(["TOTAL INFORMANTS", "", sum(len(v[2]) for v in g.values())] + freq(total_n, total_m))
    fulls.append(("Subdialecte i dècada inf.", "Freqüència de cada subdialecte per dècada de naixement, "
                  "homes i dones junts. Només informants.", ["subdialecte", "dècada de naixement", "informants"] + FQ, taula))
    return fulls


def full_frequencies(llibre, titol, consulta, nota, cap, taula):
    from openpyxl.styles import Font
    fq = llibre.create_sheet(titol)
    fq.append(["Consulta (CQL, sobre els EAF):", consulta])
    fq.append([nota])
    fq.append([])
    fq.append(cap)
    for c in fq[4]:
        c.font = Font(bold=True)
    for f in taula:
        fq.append(f)
    for c in fq[fq.max_row]:
        c.font = Font(bold=True)
    fq.freeze_panes = "A5"


def desa(nom, consulta, files, docs, withins):
    import openpyxl
    from openpyxl.styles import Font
    os.makedirs(RESULTATS, exist_ok=True)
    fitxer = os.path.join(RESULTATS, nom + ".xlsx")
    llibre = openpyxl.Workbook()
    full = llibre.active
    full.title = "Casos"
    full.append(COLUMNES)
    col_interv = COLUMNES.index("intervencio") + 1
    for r in files:
        full.append([r[c] for c in COLUMNES])
        if r.get("_parts_intervencio"):  # la intervenció del cas, en negreta enmig de les del costat
            from openpyxl.cell.rich_text import CellRichText, TextBlock
            from openpyxl.cell.text import InlineFont
            abans, actual, despres = r["_parts_intervencio"]
            full.cell(row=full.max_row, column=col_interv).value = CellRichText(
                *[x for x in (abans, TextBlock(InlineFont(b=True), actual), despres) if x])
    full.freeze_panes = "A2"
    for c in full[1]:
        c.font = Font(bold=True)
    mots = "Mots: tokens que no són puntuació ni pauses (/, //)."
    cap, taula = frequencies(docs, files, withins)
    full_frequencies(llibre, "Freqüències", consulta, mots + " Tots els participants.", cap, taula)
    cap_i, taula_i = frequencies(docs, files, withins, informants=True)
    full_frequencies(llibre, "Freqüències informants", consulta,
                     mots + " Només els casos i els mots dels parlants de tipus informant.", cap_i, taula_i)
    for titol, nota, c, t in grups_informants(docs, files, withins):
        full_frequencies(llibre, titol, consulta, mots + " " + nota, c, t)
    llibre.save(fitxer)
    return fitxer, cap, taula, cap_i, taula_i


def main():
    p = argparse.ArgumentParser(prog="cerca_eaf.py", description="Cerques CQL directament sobre els EAF.")
    p.add_argument("consulta", nargs="+", help="consulta CQL (entre cometes simples)")
    p.add_argument("-o", "--nom", help="nom dels fitxers de resultats (a ../Resultats/)")
    p.add_argument("-c", "--context", type=int, default=7, help="tokens de context a cada costat (7)")
    p.add_argument("-n", "--max", type=int, default=10, help="línies que es mostren en pantalla (10)")
    p.add_argument("-i", "--ignora-majuscules", action="store_true")
    p.add_argument("--dades", help="carpeta dels EAF i de les metadades (si no es troba sola)")
    p.add_argument("--intervencions", type=int, default=2,
                   help="intervencions anteriors i posteriors (de qualsevol parlant) que s'afegeixen a la "
                        "columna «intervencio»; la del cas va en negreta (2; 0: només la del cas)")
    p.add_argument("-f", "--freq", help="només taula de freqüències (word, lemma, tag, doc.id, u.tipus...)")
    op = p.parse_args()
    consulta = " ".join(op.consulta)
    try:
        elements, withins = cerca.Analitzador(consulta, re.IGNORECASE if op.ignora_majuscules else 0).consulta()
    except cerca.ErrorConsulta as e:
        sys.exit(f"Error: {e}")
    global DADES
    DADES = troba_dades(op.dades)
    docs, info, noms = carrega()
    resultats = cerca.cerca(docs, elements, withins)
    total = cerca.paraules_subcorpus(docs, withins)[()]
    print(f"Consulta sobre els EAF: {consulta}")
    print(f"{cerca.num(len(resultats))} casos en {len({r[0].attrs.get('id') for r in resultats})} textos "
          f"({cerca.num(10000 * len(resultats) / total if total else 0, 1)} per 10.000 paraules; "
          f"subcorpus de {cerca.num(total)} paraules).")
    if not resultats:
        return
    if op.freq:
        claus = [a.strip() for a in op.freq.split(",")]
        cerca.valida_atributs(claus)
        cap, files, estr = cerca.taula_frequencies(resultats, claus, docs, withins)
        op.max = 0
        cerca.mostra_frequencies(cap, files, estr, op)
        if op.nom:
            cerca.exporta(os.path.join(RESULTATS, op.nom + ".xlsx"), cap, files)
        return
    files = [fila(r, info, noms, op.context, op.intervencions) for r in resultats]
    per_text = collections.Counter(r["text"] for r in files)
    print("Per text: " + ", ".join(f"{t} {n}" for t, n in per_text.most_common()))
    mal = sum(r["intervencio_alineada"] == "NO" for r in files)
    print(f"Casos en intervencions desalineades: {mal}" + (" (revisa'ls a ELAN)" if mal else ""))
    for r in files[:op.max]:
        print(f"  {r['text']} {r['codi_parlant']} {r['temps']}  {r['context_anterior'][-50:]} "
              f"«{r['forma']}» {r['context_posterior'][:50]}")
    nom = op.nom or re.sub(r"[^\w]+", "_", consulta).strip("_")[:60]
    fitxer, cap, taula, cap_i, taula_i = desa(nom, consulta, files, docs, withins)
    for titol, c, t in (("Freqüències (tots els participants)", cap, taula),
                        ("Freqüències (només informants)", cap_i, taula_i)):
        print(f"== {titol}")
        print("\t".join(c))
        for f in t:
            print("\t".join(str(x) for x in f))
    print(f"Desat a {os.path.relpath(fitxer, AQUI)} (6 fulls)")


if __name__ == "__main__":
    main()
