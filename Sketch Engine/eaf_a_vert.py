#!/usr/bin/env python3
"""
Converteix els fitxers ELAN (.eaf) del corpus Parlars.Dial.1.0 al format
vertical de Sketch Engine (.vert).

- Una línia per token: word <TAB> lemma <TAB> tag <TAB> pos
- Estructures: <doc>, <u> (intervenció), <silenci/>, <event/> i una
  estructura per a cada marca de transcripció (<lloc>, <nomextern>, ...).
- Les metadades de parlants s'agafen NOMÉS del full pseudonimitzat
  «Parlars 1.0 (metadades)». El full amb noms reals no es llig.

No modifica cap fitxer original. Ús (des de la carpeta del projecte):
    python3 "Sketch Engine/eaf_a_vert.py"
"""
import collections
import difflib
import glob
import os
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from xml.sax.saxutils import quoteattr

AQUI = os.path.dirname(os.path.abspath(__file__))
PROJECTE = os.path.dirname(AQUI)
DADES = os.path.join(PROJECTE, "Parlars.1.0. Textos transcrits ELAN definitius anonimitzats 2026 (còpia)")
METADADES = os.path.join(DADES, "1. Parlars.1.0_Metadades.xlsx")
FULL_METADADES = "Parlars 1.0 (metadades)"
EIXIDA = os.path.join(AQUI, "vert")

# ---------------------------------------------------------------------------
# Marques de transcripció: noms canònics i fusions explícites.
# Les variants amb errades tipogràfiques s'assignen per semblança (difflib)
# al nom canònic més proper; totes les assignacions queden a l'informe.
# ---------------------------------------------------------------------------
CANONIQUES = [
    "nomextern", "edirecte", "lloc", "dubte", "incomprensible", "malnom",
    "manlleunoadaptat", "nominterlocutor", "llenguacastella",
    "pronunciareduida", "onomatopeia", "fragmentnotranscrit", "nompropi",
    "toponim", "nomlloc", "cognom", "llenguafrances", "llenguaangles",
]
FUSIONS = {
    "estildirecte": "edirecte",
    "llenguacastellana": "llenguacastella",
    "llenguacastella": "llenguacastella",
    "dubtes": "dubte",
    "nominterlocutorid": "nominterlocutor",
}
# Atribut per defecte quan la marca porta un valor sense clau
ATRIBUT_PER_DEFECTE = {"nominterlocutor": "id", "pronunciareduida": "t"}

# Etiquetes d'Apertium que són trets (no categoria): no comencen una unitat
# nova quan una etiqueta composta apareix separada per espais.
TRETS = {"m", "f", "mf", "nt", "sg", "pl", "sp", "p1", "p2", "p3", "def", "ind",
         "dem", "pos", "pro", "enc", "tn", "ref", "inf", "ger", "pp", "pri", "pii",
         "ifi", "fti", "cni", "prs", "pis", "imp", "top", "ant", "an", "al"}

TAG_RE = re.compile(r"<\s*(\\?/)?([^<>]*?)(\\?/)?\s*>")
PECA_RE = re.compile(r"<[^<>]*>|//|/|[^</]+|<|/")


def ascii_minuscula(s):
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", s.lower())


class Informe:
    def __init__(self):
        self.linies = collections.defaultdict(list)
        self.comptes = collections.Counter()
        self.noms_marques = collections.defaultdict(collections.Counter)

    def add(self, fitxer, tipus, text):
        self.comptes[tipus] += 1
        self.linies[fitxer].append(f"[{tipus}] {text}")


INF = Informe()
_cache_noms = {}


def nom_canonic(brut):
    clau = ascii_minuscula(brut)
    if clau in _cache_noms:
        return _cache_noms[clau]
    if clau in FUSIONS:
        res = FUSIONS[clau]
    elif clau in CANONIQUES:
        res = clau
    else:
        cand = difflib.get_close_matches(clau, list(CANONIQUES) + list(FUSIONS), n=1, cutoff=0.8)
        res = FUSIONS.get(cand[0], cand[0]) if cand else (clau or "marca")
    _cache_noms[clau] = res
    return res


def analitza_marca(contingut):
    """'NomInterlocutor ID="E6"' -> ('nominterlocutor', {'id': 'E6'})"""
    c = contingut.replace("\\", "").strip()
    m = re.match(r"([^\s=\"“”']+(?:\s+[^\s=\"“”']+)*?)\s*(?:(\w+)?\s*=)?\s*[\"“”']([^\"“”']*)[\"“”']?\s*$", c)
    attrs = {}
    if m and m.group(3) is not None and ("=" in c or '"' in c or "“" in c):
        nom_brut = m.group(1)
        clau = (m.group(2) or "").lower()
        valor = m.group(3)
        # 'NomInterlocutorID' -> nom + clau enganxada
        if not clau and nom_brut.lower().endswith("id"):
            nom_brut, clau = nom_brut[:-2], "id"
        nom = nom_canonic(nom_brut)
        attrs[clau or ATRIBUT_PER_DEFECTE.get(nom, "valor")] = valor
    else:
        m2 = re.match(r"(.*?)\s*=\s*(\S+)$", c)  # NomInterlocutor=040
        if m2:
            nom = nom_canonic(m2.group(1))
            attrs[ATRIBUT_PER_DEFECTE.get(nom, "valor")] = m2.group(2)
        else:
            nom_brut = c
            nom = nom_canonic(nom_brut)
    forma = re.split(r"\s*(?:\w+\s*)?=|[\"“”]", c)[0].strip() if c else c
    INF.noms_marques[nom][forma or c] += 1
    return nom, attrs


# ---------------------------------------------------------------------------
# Etiquetes morfosintàctiques
# ---------------------------------------------------------------------------
def normalitza_tag(brut):
    """'<pr> <det><def><m><sg>' -> ('pr+det.def.m.sg', 'pr+det')"""
    if not brut or not brut.strip():
        return "", ""
    unitats = []
    for comp in brut.split():
        tags = re.findall(r"[A-Za-z0-9_]+", comp)
        if not tags:
            continue
        if unitats and tags[0] in TRETS:
            unitats[-1].extend(tags)
        else:
            unitats.append(tags)
    return "+".join(".".join(u) for u in unitats), "+".join(u[0] for u in unitats)


# ---------------------------------------------------------------------------
# Lectura de l'EAF
# ---------------------------------------------------------------------------
def cadena_ordenada(ref_anns):
    """Agrupa les REF_ANNOTATION per pare i les ordena seguint PREVIOUS_ANNOTATION."""
    per_pare = collections.defaultdict(list)
    for a in ref_anns:
        per_pare[a.get("ANNOTATION_REF")].append(a)
    res = {}
    for pare, llista in per_pare.items():
        seg = {a.get("PREVIOUS_ANNOTATION"): a for a in llista}
        actual = seg.get(None)
        ordre, vistos = [], set()
        while actual is not None and actual.get("ANNOTATION_ID") not in vistos:
            vistos.add(actual.get("ANNOTATION_ID"))
            ordre.append(actual)
            actual = seg.get(actual.get("ANNOTATION_ID"))
        if len(ordre) != len(llista):  # cadena trencada: ordre del document
            ordre = llista
        res[pare] = [a.findtext("ANNOTATION_VALUE") or "" for a in ordre]
    return res


def llig_metadades():
    try:
        import openpyxl
    except ImportError:
        sys.exit("Cal openpyxl:  python3 -m pip install --user openpyxl")
    wb = openpyxl.load_workbook(METADADES, read_only=True, data_only=True)
    ws = wb[FULL_METADADES]
    files = list(ws.iter_rows(values_only=True))
    cap = [str(c).strip() if c else "" for c in files[0]]
    idx = {c: i for i, c in enumerate(cap)}
    parlants = {}
    for f in files[1:]:
        if not f or f[idx["Codi parlant"]] is None:
            continue
        g = lambda c: "" if f[idx[c]] is None else unicodedata.normalize("NFC", str(f[idx[c]]).strip())
        parlants[(g("Nom conversa"), g("Codi parlant"))] = {
            "id_text": g("ID del text"),
            "corpus": g("Corpus"),
            "tipus_gravacio": g("Tipus de gravació"),
            "tipus": g("Tipus parlant").lower(),
            "sexe": g("Sexe"),
            "naixement": g("Any naixement"),
            "poblacio": g("Població parlant"),
            "comarca": g("Comarca"),
            "dialecte": g("Dialecte"),
            "subdialecte": g("Subdialecte"),
        }
    return parlants


def segons(ms):
    return "" if ms is None else f"{ms / 1000:.3f}"


def processa(cami, parlants):
    nom_fitxer = unicodedata.normalize("NFC", os.path.basename(cami))
    doc_id = re.sub(r"_anonimitzat$", "", os.path.splitext(nom_fitxer)[0])
    conversa = re.sub(r"\d+$", "", doc_id)  # Costur1 -> Costur
    arrel = ET.parse(cami).getroot()
    temps = {ts.get("TIME_SLOT_ID"): (int(ts.get("TIME_VALUE")) if ts.get("TIME_VALUE") else None)
             for ts in arrel.iter("TIME_SLOT")}
    tiers = {t.get("TIER_ID"): t for t in arrel.iter("TIER")}

    unitats = []  # (inici, fi, ordre, tipus, dades)
    for ordre, (tid, tier) in enumerate(tiers.items()):
        if tier.get("PARENT_REF"):
            continue
        anotacions = [(a.get("ANNOTATION_ID"), temps.get(a.get("TIME_SLOT_REF1")),
                       temps.get(a.get("TIME_SLOT_REF2")), a.findtext("ANNOTATION_VALUE") or "")
                      for a in tier.iter("ALIGNABLE_ANNOTATION")]
        if tid + "_tokenitzada" in tiers:
            tok = cadena_ordenada(tiers[tid + "_tokenitzada"].iter("REF_ANNOTATION"))
            lem = cadena_ordenada(tiers[tid + "_lemmatitzada"].iter("REF_ANNOTATION")) if tid + "_lemmatitzada" in tiers else {}
            inf = cadena_ordenada(tiers[tid + "_linginfo"].iter("REF_ANNOTATION")) if tid + "_linginfo" in tiers else {}
            for aid, t1, t2, text in anotacions:
                a, b, c = tok.get(aid, []), lem.get(aid, []), inf.get(aid, [])
                if not (len(a) == len(b) == len(c)):
                    INF.add(doc_id, "desalineació", f"{tid} {aid} ({segons(t1)} s): {len(a)} tokens, "
                            f"{len(b)} lemes, {len(c)} etiquetes — «{text.strip()}»")
                n = max(len(a), len(b), len(c))
                files = [(a[i] if i < len(a) else "", b[i] if i < len(b) else "", c[i] if i < len(c) else "")
                         for i in range(n)]
                if not files and text.strip():
                    INF.add(doc_id, "sense tokens", f"{tid} {aid} ({segons(t1)} s): «{text.strip()}»")
                unitats.append((t1 or 0, t2 or 0, ordre, "u", (tid, aid, text, files)))
        else:
            for aid, t1, t2, text in anotacions:
                unitats.append((t1 or 0, t2 or 0, ordre, "event", (tid, aid, text)))
    unitats.sort(key=lambda x: (x[0], x[2], x[1]))

    # solapaments entre intervencions de parlants diferents
    intervencions = [(u[0], u[1], u[4][0], u[4][1]) for u in unitats if u[3] == "u"]
    solapades = set()
    obertes = []
    for ini, fi, tid, aid in intervencions:
        obertes = [o for o in obertes if o[0] > ini]
        for ofi, otid, oaid in obertes:
            if otid != tid:
                solapades.update({aid, oaid})
        obertes.append((fi, tid, aid))

    info_parlants = {cod: d for (conv, cod), d in parlants.items() if conv == conversa}
    informants = [d for d in info_parlants.values() if d["tipus"] == "informant"]
    def majoritari(camp):
        c = collections.Counter(d[camp] for d in informants if d[camp])
        return c.most_common(1)[0][0] if c else ""
    qualsevol = next(iter(info_parlants.values()), {})
    durada = max((u[1] for u in unitats), default=0)
    doc_attrs = {
        "id": doc_id, "conversa": conversa, "id_text": qualsevol.get("id_text", ""),
        "corpus": qualsevol.get("corpus", "Parlars.Dial.1.0"),
        "tipus_gravacio": qualsevol.get("tipus_gravacio", ""),
        "poblacio": majoritari("poblacio"), "comarca": majoritari("comarca"),
        "dialecte": majoritari("dialecte"), "subdialecte": majoritari("subdialecte"),
        "durada": segons(durada), "audio": doc_id + "_anonimitzat.wav",
    }
    if not info_parlants:
        INF.add(doc_id, "metadades", f"no s'ha trobat la conversa «{conversa}» al full de metadades")

    out = [f"<doc{fmt_attrs(doc_attrs)}>"]
    sense_meta = set()
    estad = collections.Counter()
    for ini, fi, _, tipus, dades in unitats:
        if tipus == "event":
            tid, aid, text = dades
            if re.search(r"silenc", tid, re.I):
                out.append(f"<silenci{fmt_attrs({'inici': segons(ini), 'fi': segons(fi)})}/>")
                estad["silenci"] += 1
            else:
                out.append(f"<event{fmt_attrs({'tipus': tid, 'valor': text.strip(), 'inici': segons(ini), 'fi': segons(fi)})}/>")
                estad["event"] += 1
            continue
        tid, aid, text, files = dades
        p = info_parlants.get(tid)
        if p is None and re.match(r"^(ID_\d+|[AE]\d+)$", tid) and tid not in sense_meta:
            sense_meta.add(tid)
            INF.add(doc_id, "metadades", f"parlant {tid} sense metadades")
        p = p or {}
        u_attrs = {
            "id": aid, "parlant": tid, "tipus": p.get("tipus", "altres"),
            "sexe": p.get("sexe", ""), "naixement": p.get("naixement", ""),
            "poblacio": p.get("poblacio", ""), "comarca": p.get("comarca", ""),
            "dialecte": p.get("dialecte", ""), "subdialecte": p.get("subdialecte", ""),
            "inici": segons(ini), "fi": segons(fi),
            "solapament": "sí" if aid in solapades else "no",
        }
        cos = emet_intervencio(doc_id, tid, aid, ini, files, estad)
        out.append(f"<u{fmt_attrs(u_attrs)}>")
        out.extend(cos)
        out.append("</u>")
        estad["u"] += 1
    out.append("</doc>")
    return doc_id, out, estad


def fmt_attrs(d):
    return "".join(f" {k}={quoteattr(str(v))}" for k, v in d.items())


def emet_intervencio(doc_id, tid, aid, ini, files, estad):
    """Converteix la llista (token, lema, etiqueta) en línies verticals amb estructures."""
    out, pila = [], []  # pila: [(nom, attrs)]
    loc = f"{tid} {aid} ({segons(ini)} s)"

    def obri(nom, attrs):
        if any(n == nom for n, _ in pila):
            INF.add(doc_id, "marca", f"{loc}: <{nom}> obert dins d'un altre <{nom}>; es tanca l'anterior")
            tanca(nom)
        pila.append((nom, attrs))
        out.append(f"<{nom}{fmt_attrs(attrs)}>")
        estad["marca:" + nom] += 1

    def tanca(nom):
        if not any(n == nom for n, _ in pila):
            INF.add(doc_id, "marca", f"{loc}: </{nom}> sense obertura; s'ignora")
            return
        reobrir = []
        while pila:
            n, at = pila.pop()
            out.append(f"</{n}>")
            if n == nom:
                break
            reobrir.append((n, at))
        if reobrir:
            INF.add(doc_id, "marca", f"{loc}: marques encavalcades amb </{nom}>; s'han reordenat")
        for n, at in reversed(reobrir):
            pila.append((n, at))
            out.append(f"<{n}{fmt_attrs(at)}>")

    for k, (tok, lem, inf) in enumerate(files):
        tok_net = tok.replace("\t", " ").replace("\n", " ").replace("\r", " ").strip()
        es_ultim = k == len(files) - 1
        if "<" in tok_net or ">" in tok_net:
            for peca in PECA_RE.findall(tok_net):
                m = TAG_RE.fullmatch(peca)
                if m:
                    tancament = bool(m.group(1)) or peca.replace("\\", "").startswith("</")
                    autotancada = bool(m.group(3)) and not tancament
                    if not m.group(2).strip():
                        continue
                    nom, attrs = analitza_marca(m.group(2))
                    if autotancada:
                        out.append(f"<{nom}{fmt_attrs(attrs)}/>")
                        estad["marca:" + nom] += 1
                    elif tancament:
                        tanca(nom)
                    else:
                        obri(nom, attrs)
                    continue
                net = re.sub(r"[\[\]\\^]", "", peca).strip()
                if not net:
                    continue
                if net in ("/", "//"):
                    out.append(linia(net, "", ""))
                    estad["token"] += 1
                elif re.fullmatch(r"[<>]+", net) or (
                        re.fullmatch(r"[<>/]*[A-Za-z ]+[<>/]*", net)
                        and nom_canonic(net.strip("<>/ ")) in CANONIQUES):
                    # restes d'una marca trencada (p. ex. «Dubte>»): no és text parlat
                    INF.add(doc_id, "marca mal formada", f"{loc}: «{tok_net}»")
                else:
                    INF.add(doc_id, "marca mal formada", f"{loc}: «{tok_net}» (es conserva «{net}» com a token)")
                    out.append(linia(net, lem, inf))
                    estad["token"] += 1
            continue
        # claudàtors: artefactes de l'exportació (no apareixen mai a la transcripció)
        net = re.sub(r"[\[\]]", "", tok_net).strip()
        if not net:
            if lem.strip() or inf.strip().strip("]"):
                INF.add(doc_id, "token buit", f"{loc}: token buit amb lema «{lem.strip()}» i etiqueta «{inf.strip()}»; s'omet")
            continue
        out.append(linia(net, lem, inf))
        estad["token"] += 1
    while pila:
        n, _ = pila.pop()
        INF.add(doc_id, "marca", f"{loc}: <{n}> sense tancar; es tanca al final de la intervenció")
        out.append(f"</{n}>")
    return out


TAGS_ESTRANYES = collections.Counter()
POS_VALIDES = {"vblex", "vbser", "vaux", "vbmod", "vbhaver", "n", "np", "adj", "adv", "prn", "det",
               "pr", "cnjcoo", "cnjsub", "cnjadv", "ij", "rel", "qnt", "num", "sent", "cm", "guio",
               "lpar", "rpar", "lquest", "detnt", "preadv", "predet", "itg"}


def linia(word, lemma, tag_brut):
    tag, pos = normalitza_tag(tag_brut)
    for p in pos.split("+"):
        if p and p not in POS_VALIDES:
            TAGS_ESTRANYES[tag_brut.strip()] += 1
    if word.startswith("<"):
        word = " " + word
    return f"{word}\t{lemma.strip()}\t{tag}\t{pos}"


def main():
    os.makedirs(EIXIDA, exist_ok=True)
    parlants = llig_metadades()
    fitxers = sorted(glob.glob(os.path.join(DADES, "*.eaf")) + glob.glob(os.path.join(DADES, "*.EAF")))
    total = collections.Counter()
    resum = []
    for cami in fitxers:
        doc_id, linies, estad = processa(cami, parlants)
        with open(os.path.join(EIXIDA, doc_id + ".vert"), "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(linies) + "\n")
        total.update(estad)
        resum.append((doc_id, estad["token"], estad["u"]))
        print(f"{doc_id:22s} {estad['token']:7d} tokens {estad['u']:6d} intervencions")
    print(f"{'TOTAL':22s} {total['token']:7d} tokens {total['u']:6d} intervencions")
    escriu_informe(resum, total)
    escriu_config(total)


def escriu_informe(resum, total):
    L = ["# Informe de la conversió EAF → vertical (Sketch Engine)", ""]
    L += ["## Resum", "", "| Document | Tokens | Intervencions |", "|---|---:|---:|"]
    L += [f"| {d} | {t} | {u} |" for d, t, u in resum]
    L += [f"| **Total** | **{total['token']}** | **{total['u']}** |", ""]
    L += ["## Marques de transcripció convertides en estructures", "",
          "Nom de l'estructura ← formes trobades als EAF (amb freqüència). Les variants amb errades "
          "s'han unificat automàticament; reviseu que les fusions siguen correctes.", ""]
    for nom, formes in sorted(INF.noms_marques.items(), key=lambda x: -sum(x[1].values())):
        L.append(f"- **{nom}** ← " + ", ".join(f"`{f}` ({n})" for f, n in formes.most_common()))
    L += ["", "## Incidències per tipus", ""]
    L += [f"- {t}: {n}" for t, n in INF.comptes.most_common()]
    L += ["", "## Etiquetes amb categoria no reconeguda (possibles errades als EAF)", ""]
    L += [f"- `{t}` ({n})" for t, n in TAGS_ESTRANYES.most_common()] or ["- Cap"]
    L += ["", "## Incidències per document", ""]
    for doc in sorted(INF.linies):
        L += [f"### {doc}", ""] + [f"- {x}" for x in INF.linies[doc]] + [""]
    with open(os.path.join(AQUI, "informe_conversio.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


def escriu_config(total):
    marques = sorted(k.split(":", 1)[1] for k in total if k.startswith("marca:"))
    dyn = lambda nom, de: (f'ATTRIBUTE {nom} {{\n    DYNAMIC utf8lowercase\n    DYNLIB internal\n'
                           f'    ARG1 "C"\n    FUNTYPE s\n    FROMATTR {de}\n    TYPE index\n    TRANSQUERY yes\n}}')
    L = ['NAME "Parlars.Dial.1.0"', 'LANGUAGE "Catalan"', 'ENCODING "UTF-8"',
         'INFO "Corpus oral de varietats valencianes (Sentí & Esplà-Gomis 2026). doi:10.5281/zenodo.24310813"',
         "", "ATTRIBUTE word", "ATTRIBUTE lemma", "ATTRIBUTE tag", "ATTRIBUTE pos",
         dyn("lc", "word"), dyn("lemma_lc", "lemma"), "",
         "STRUCTURE doc {"] + [f"    ATTRIBUTE {a}" for a in
         ["id", "conversa", "id_text", "corpus", "tipus_gravacio", "poblacio", "comarca",
          "dialecte", "subdialecte", "durada", "audio"]] + ["}", "STRUCTURE u {"] + \
        [f"    ATTRIBUTE {a}" for a in ["id", "parlant", "tipus", "sexe", "naixement", "poblacio",
                                         "comarca", "dialecte", "subdialecte", "inici", "fi", "solapament"]] + \
        ["}", "STRUCTURE silenci {", "    ATTRIBUTE inici", "    ATTRIBUTE fi", "}",
         "STRUCTURE event {", "    ATTRIBUTE tipus", "    ATTRIBUTE valor", "    ATTRIBUTE inici", "    ATTRIBUTE fi", "}"]
    for m in marques:
        attrs = {"nominterlocutor": ["id"], "pronunciareduida": ["t"]}.get(m, [])
        if attrs:
            L += [f"STRUCTURE {m} {{"] + [f"    ATTRIBUTE {a}" for a in attrs] + ["}"]
        else:
            L.append(f"STRUCTURE {m}")
    L += ["", 'DOCSTRUCTURE "doc"', 'SHORTREF "=doc.id,=u.parlant"',
          'FULLREF "doc.id,doc.poblacio,u.parlant,u.tipus,u.sexe,u.naixement,u.inici,u.fi"']
    with open(os.path.join(AQUI, "configuracio_sketchengine.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
