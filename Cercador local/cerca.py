#!/usr/bin/env python3
"""Cercador local de concordances per al corpus Parlars.Dial.1.0.

Llig els fitxers verticals de «Sketch Engine/vert» i hi fa consultes amb una
sintaxi semblant a la CQL de Sketch Engine. No envia res a cap servei extern.

Ús:
    python3 cerca.py '[lemma="fer"]'
    python3 cerca.py '[lemma="fer"]' --freq word
    python3 cerca.py                     (mode interactiu)

Vegeu LLEGIU-ME.md per a la sintaxi completa.
"""
import argparse
import collections
import csv
import glob
import os
import random
import re
import shlex
import shutil
import sys

# Missatges d'argparse en català
_TRAD = {
    'usage: ': 'ús: ',
    'positional arguments': 'arguments',
    'options': 'opcions',
    'optional arguments': 'opcions',
    'show this help message and exit': 'mostra aquesta ajuda i ix',
    'unrecognized arguments: %s': 'opcions desconegudes: %s',
    'expected one argument': 'cal un valor',
    'invalid %(type)s value: %(value)r': 'valor no vàlid: %(value)r',
    'the following arguments are required: %s': 'falten arguments: %s',
    '%(prog)s: error: %(message)s\n': 'error: %(message)s\n',
}
argparse._ = lambda s: _TRAD.get(s, s)

AQUI = os.path.dirname(os.path.abspath(__file__))
CORPUS_PER_DEFECTE = os.path.join(AQUI, '..', 'Sketch Engine', 'vert')

# Posició de cada atribut en la tupla del token
ATRIBUTS_TOKEN = {'word': 0, 'lemma': 1, 'tag': 2, 'pos': 3, 'lc': 4, 'lemma_lc': 5}
ATRIBUTS_DOC = ['id', 'conversa', 'id_text', 'corpus', 'tipus_gravacio', 'poblacio',
                'comarca', 'dialecte', 'subdialecte', 'durada', 'audio']
ATRIBUTS_U = ['id', 'parlant', 'tipus', 'sexe', 'naixement', 'poblacio', 'comarca',
              'dialecte', 'subdialecte', 'inici', 'fi', 'solapament']
# Tokens que no compten com a paraules en les freqüències relatives
POS_NO_PARAULA = {'sent', 'cm', 'guio'}
PAUSES = {'/', '//'}

COLOR = sys.stdout.isatty() and not os.environ.get('NO_COLOR')
NEGRETA = '\033[1;31m' if COLOR else '«'
GRIS = '\033[2m' if COLOR else ''
FI = '\033[0m' if COLOR else ''
FI_MOT = FI if COLOR else '»'


class ErrorConsulta(Exception):
    pass


# ---------------------------------------------------------------- corpus

class Doc:
    __slots__ = ('attrs', 'us', 'toks', 'trams')

    def __init__(self, attrs):
        self.attrs = attrs
        self.us = []      # atributs de cada intervenció
        self.toks = []    # (word, lemma, tag, pos, lc, lemma_lc, marques, índex_u)
        self.trams = []   # (índex_u, primer token, token final exclòs)


def es_paraula(tok):
    return tok[0] not in PAUSES and tok[3] not in POS_NO_PARAULA


def carrega(directori):
    fitxers = sorted(glob.glob(os.path.join(directori, '*.vert')))
    if not fitxers:
        sys.exit(f'No he trobat cap fitxer .vert a {directori}')

    def fonts():
        for fitxer in fitxers:
            with open(fitxer, encoding='utf-8') as f:
                yield f
    return carrega_linies(fonts())


def carrega_linies(fonts):
    """Construeix els documents a partir de línies en format vertical (una font per document)."""
    re_etiqueta = re.compile(r'<(\w+)(.*?)(/?)>$')
    re_attr = re.compile(r'(\w+)="([^"]*)"')
    docs = []
    for f in fonts:
        doc = None
        marques = []
        if True:
            for linia in f:
                linia = linia.rstrip('\n')
                if not linia:
                    continue
                if linia.startswith('<') and '\t' not in linia:
                    if linia.startswith('</'):
                        nom = linia[2:-1].strip()
                        if nom in ('u', 'doc'):
                            continue
                        for k in range(len(marques) - 1, -1, -1):
                            if marques[k][0] == nom:
                                del marques[k]
                                break
                        continue
                    m = re_etiqueta.match(linia)
                    if not m:
                        continue
                    nom, resta, autotancada = m.groups()
                    attrs = dict(re_attr.findall(resta))
                    if nom == 'doc':
                        doc = Doc(attrs)
                        docs.append(doc)
                    elif nom == 'u':
                        doc.us.append(attrs)
                    elif not autotancada:
                        marques.append((nom, attrs))
                    continue
                cols = (linia.split('\t') + ['', '', '', ''])[:4]
                w, l, t, p = cols
                doc.toks.append((w, l, t, p, w.lower(), l.lower(), tuple(marques), len(doc.us) - 1))
    for doc in docs:
        inici = 0
        for i in range(1, len(doc.toks) + 1):
            if i == len(doc.toks) or doc.toks[i][7] != doc.toks[inici][7]:
                doc.trams.append((doc.toks[inici][7], inici, i))
                inici = i
    return docs


# ---------------------------------------------------------------- consultes

RE_LEX = re.compile(r'\s*(?:(?P<str>"(?:\\.|[^"\\])*")|(?P<op>!=|[\[\]()&|!=<>/{},?*+])'
                    r'|(?P<num>\d+)|(?P<nom>[A-Za-z_]\w*))')


def lexica(text):
    peces = []
    pos = 0
    text = text.strip()
    while pos < len(text):
        m = RE_LEX.match(text, pos)
        if not m or m.end() == pos:
            raise ErrorConsulta(f'No entenc la consulta a partir de: {text[pos:]!r}')
        pos = m.end()
        tipus = m.lastgroup
        valor = m.group(tipus)
        if tipus == 'str':
            valor = re.sub(r'\\"', '"', valor[1:-1])
        peces.append((tipus, valor))
    return peces


class Analitzador:
    def __init__(self, text, flags):
        self.peces = lexica(text)
        self.i = 0
        self.flags = flags

    def mira(self):
        return self.peces[self.i] if self.i < len(self.peces) else (None, None)

    def accepta(self, valor):
        if self.mira()[1] == valor and self.mira()[0] in ('op', 'nom'):
            self.i += 1
            return True
        return False

    def espera(self, valor):
        if not self.accepta(valor):
            trobat = self.mira()[1]
            raise ErrorConsulta(f'Esperava «{valor}» i he trobat «{trobat or "el final"}»')

    def espera_tipus(self, tipus, que):
        t, v = self.mira()
        if t != tipus:
            raise ErrorConsulta(f'Esperava {que} i he trobat «{v or "el final"}»')
        self.i += 1
        return v

    def regex(self, text):
        try:
            return re.compile(text, self.flags)
        except re.error as e:
            raise ErrorConsulta(f'Expressió regular no vàlida «{text}»: {e}')

    # consulta := element+ (within)*
    def consulta(self):
        elements = []
        while self.mira()[1] == '[' or self.mira()[0] == 'str':
            elements.append(self.element())
        if not elements:
            raise ErrorConsulta('La consulta ha de començar amb un token, p. ex. [lemma="fer"] o "fa"')
        withins = []
        while self.mira()[1] in ('!', 'within'):
            neg = self.accepta('!')
            self.espera('within')
            self.espera('<')
            nom = self.espera_tipus('nom', 'el nom d\'una estructura')
            conds = []
            while self.mira()[1] not in ('/', '>', None):
                if conds:
                    self.espera('&')
                a = self.espera_tipus('nom', 'un atribut')
                if self.accepta('!='):
                    negc = True
                else:
                    self.espera('=')
                    negc = False
                conds.append((a, negc, self.regex(self.espera_tipus('str', 'un valor entre cometes'))))
            if nom == 'u':
                for a, _, _ in conds:
                    if a not in ATRIBUTS_U:
                        raise ErrorConsulta(f'<u> no té l\'atribut «{a}». Té: {", ".join(ATRIBUTS_U)}')
            if nom == 'doc':
                for a, _, _ in conds:
                    if a not in ATRIBUTS_DOC:
                        raise ErrorConsulta(f'<doc> no té l\'atribut «{a}». Té: {", ".join(ATRIBUTS_DOC)}')
            self.accepta('/')
            self.espera('>')
            withins.append((neg, nom, conds))
        if self.mira()[0] is not None:
            raise ErrorConsulta(f'Sobra «{self.mira()[1]}» al final de la consulta')
        return elements, withins

    def element(self):
        if self.mira()[0] == 'str':
            r = self.regex(self.espera_tipus('str', 'un valor'))
            pred = lambda tok, r=r: r.fullmatch(tok[0]) is not None
        else:
            self.espera('[')
            if self.accepta(']'):
                pred = lambda tok: True
            else:
                pred = self.disjuncio()
                self.espera(']')
        mn, mx = 1, 1
        if self.accepta('?'):
            mn, mx = 0, 1
        elif self.accepta('*'):
            mn, mx = 0, 10 ** 6
        elif self.accepta('+'):
            mn, mx = 1, 10 ** 6
        elif self.accepta('{'):
            mn = int(self.espera_tipus('num', 'un nombre'))
            mx = mn
            if self.accepta(','):
                mx = int(self.espera_tipus('num', 'un nombre')) if self.mira()[0] == 'num' else 10 ** 6
            self.espera('}')
        return pred, mn, mx

    def disjuncio(self):
        parts = [self.conjuncio()]
        while self.accepta('|'):
            parts.append(self.conjuncio())
        return parts[0] if len(parts) == 1 else (lambda tok, p=parts: any(f(tok) for f in p))

    def conjuncio(self):
        parts = [self.unari()]
        while self.accepta('&'):
            parts.append(self.unari())
        return parts[0] if len(parts) == 1 else (lambda tok, p=parts: all(f(tok) for f in p))

    def unari(self):
        if self.accepta('!'):
            f = self.unari()
            return lambda tok, f=f: not f(tok)
        if self.accepta('('):
            f = self.disjuncio()
            self.espera(')')
            return f
        a = self.espera_tipus('nom', 'un atribut (word, lemma, tag, pos, lc, lemma_lc)')
        if a not in ATRIBUTS_TOKEN:
            raise ErrorConsulta(f'Atribut desconegut «{a}». Els tokens tenen: {", ".join(ATRIBUTS_TOKEN)}')
        idx = ATRIBUTS_TOKEN[a]
        if self.accepta('!='):
            neg = True
        else:
            self.espera('=')
            neg = False
        r = self.regex(self.espera_tipus('str', 'un valor entre cometes'))
        if neg:
            return lambda tok, r=r, i=idx: r.fullmatch(tok[i]) is None
        return lambda tok, r=r, i=idx: r.fullmatch(tok[i]) is not None


def compleix(attrs, conds):
    return all((r.fullmatch(attrs.get(a, '')) is None) == neg for a, neg, r in conds)


def coincideix(toks, i, final, elements, k):
    """Coincidència més llarga dels elements[k:] a partir de i (retorna el final o None)."""
    if k == len(elements):
        return i
    pred, mn, mx = elements[k]
    n = 0
    while n < mx and i + n < final and pred(toks[i + n]):
        n += 1
    for quants in range(n, mn - 1, -1):
        r = coincideix(toks, i + quants, final, elements, k + 1)
        if r is not None:
            return r
    return None


def filtra_estructures(withins):
    w_doc = [(neg, conds) for neg, nom, conds in withins if nom == 'doc']
    w_u = [(neg, conds) for neg, nom, conds in withins if nom == 'u']
    w_marca = [(neg, nom, conds) for neg, nom, conds in withins if nom not in ('doc', 'u')]
    return w_doc, w_u, w_marca


def cerca(docs, elements, withins):
    w_doc, w_u, w_marca = filtra_estructures(withins)
    resultats = []
    for d in docs:
        if not all(compleix(d.attrs, c) != neg for neg, c in w_doc):
            continue
        for ui, inici, final in d.trams:
            if not all(compleix(d.us[ui], c) != neg for neg, c in w_u):
                continue
            i = inici
            while i < final:
                fi = coincideix(d.toks, i, final, elements, 0)
                if fi is not None and fi > i and marques_ok(d.toks[i:fi], w_marca):
                    resultats.append((d, ui, i, fi))
                    i = fi
                else:
                    i += 1
    return resultats


def marques_ok(toks, w_marca):
    for neg, nom, conds in w_marca:
        dins = [any(m == nom and compleix(a, conds) for m, a in tok[6]) for tok in toks]
        if neg and any(dins):
            return False
        if not neg and not all(dins):
            return False
    return True


def paraules_subcorpus(docs, withins, claus=None):
    """Paraules del subcorpus definit pels within de <doc> i <u>, agrupades per claus."""
    w_doc, w_u, _ = filtra_estructures(withins)
    comptes = collections.Counter()
    for d in docs:
        if not all(compleix(d.attrs, c) != neg for neg, c in w_doc):
            continue
        for ui, inici, final in d.trams:
            u = d.us[ui]
            if not all(compleix(u, c) != neg for neg, c in w_u):
                continue
            n = sum(1 for tok in d.toks[inici:final] if es_paraula(tok))
            clau = tuple(valor_estructura(d, u, a) for a in claus) if claus else ()
            comptes[clau] += n
    return comptes


# ---------------------------------------------------------------- presentació

def num(n, dec=0):
    text = f'{n:,.{dec}f}'
    return text.replace(',', ' ').replace('.', ',').replace(' ', '.')


def temps(segons):
    try:
        s = float(segons)
    except ValueError:
        return '?'
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    return f'{int(h)}:{int(m):02d}:{int(s):02d}' if h else f'{int(m)}:{int(s):02d}'


def mostra_token(tok, atributs):
    if not atributs:
        return tok[0]
    return '/'.join([tok[0]] + [tok[ATRIBUTS_TOKEN[a]] for a in atributs])


def context(d, i, fi, n):
    esq, prev, j = [], d.toks[i][7], i - 1
    while j >= 0 and len([x for x in esq if x != '‖']) < n:
        if d.toks[j][7] != prev:
            esq.append('‖')
            prev = d.toks[j][7]
        esq.append(d.toks[j][0])
        j -= 1
    dre, prev, j = [], d.toks[fi - 1][7], fi
    while j < len(d.toks) and len([x for x in dre if x != '‖']) < n:
        if d.toks[j][7] != prev:
            dre.append('‖')
            prev = d.toks[j][7]
        dre.append(d.toks[j][0])
        j += 1
    return ' '.join(reversed(esq)), ' '.join(dre)


def referencia(d, ui):
    u = d.us[ui]
    return f'{d.attrs.get("id", "")} {u.get("parlant", "")} {temps(u.get("inici", ""))}'


def valor_estructura(d, u, attr):
    if attr.startswith('doc.'):
        return d.attrs.get(attr[4:], '')
    return u.get(attr[2:], '')


def valor(res, attr):
    d, ui, i, fi = res
    if attr in ATRIBUTS_TOKEN:
        return ' '.join(tok[ATRIBUTS_TOKEN[attr]] for tok in d.toks[i:fi])
    return valor_estructura(d, d.us[ui], attr)


def valida_atributs(attrs):
    for a in attrs:
        if a in ATRIBUTS_TOKEN:
            continue
        if a.startswith('doc.') and a[4:] in ATRIBUTS_DOC:
            continue
        if a.startswith('u.') and a[2:] in ATRIBUTS_U:
            continue
        raise ErrorConsulta(
            f'No conec l\'atribut «{a}». Pots fer servir {", ".join(ATRIBUTS_TOKEN)}, '
            f'doc.<atribut> ({", ".join(ATRIBUTS_DOC)}) o u.<atribut> ({", ".join(ATRIBUTS_U)})')


def mostra_concordanca(resultats, opcions):
    amplada = shutil.get_terminal_size((150, 20)).columns
    llista = list(resultats)
    if opcions.aleatori:
        random.shuffle(llista)
    if opcions.max:
        llista = llista[:opcions.max]
    refs = [referencia(d, ui) for d, ui, _, _ in llista]
    ample_ref = max((len(r) for r in refs), default=0)
    # El context esquerre té amplada fixa perquè totes les coincidències comencen en la mateixa columna
    ample_esq = max(15, (amplada - ample_ref - 4) // 2 - 6)
    for (d, ui, i, fi), ref in zip(llista, refs):
        esq, dre = context(d, i, fi, opcions.context)
        mot = ' '.join(mostra_token(t, opcions.atributs) for t in d.toks[i:fi])
        esq = esq[-ample_esq:].rjust(ample_esq)
        dre = dre[:max(10, amplada - ample_ref - ample_esq - len(mot) - 5)]
        print(f'{GRIS}{ref.ljust(ample_ref)}{FI}  {esq} {NEGRETA}{mot}{FI_MOT} {dre}')


def taula_frequencies(resultats, claus, docs, withins):
    comptes = collections.Counter(tuple(valor(r, a) for a in claus) for r in resultats)
    total = len(resultats)
    estructurals = all(a not in ATRIBUTS_TOKEN for a in claus)
    paraules = paraules_subcorpus(docs, withins, claus) if estructurals else None
    files = []
    for clau, n in comptes.most_common():
        fila = list(clau) + [n, round(100 * n / total, 2)]
        if estructurals:
            p = paraules.get(clau, 0)
            fila += [p, round(10000 * n / p, 2) if p else 0]
        files.append(fila)
    capcalera = list(claus) + ['freq.', '%']
    if estructurals:
        capcalera += ['paraules', 'per 10.000']
    return capcalera, files, estructurals


def mostra_frequencies(capcalera, files, estructurals, opcions):
    llista = files[:opcions.max] if opcions.max else files
    n_claus = len(capcalera) - (4 if estructurals else 2)

    def format_fila(f):
        text = [str(x) or '(buit)' for x in f[:n_claus]]
        text += [num(f[n_claus]), num(f[n_claus + 1], 1)]
        if estructurals:
            text += [num(f[n_claus + 2]), num(f[n_claus + 3], 1)]
        return text

    taula = [capcalera] + [format_fila(f) for f in llista]
    amples = [max(len(f[c]) for f in taula) for c in range(len(capcalera))]
    for k, f in enumerate(taula):
        cel = [f[c].ljust(amples[c]) if c < n_claus else f[c].rjust(amples[c]) for c in range(len(f))]
        print(('  '.join(cel)) if k else f'{GRIS}{"  ".join(cel)}{FI}')
    if opcions.max and len(files) > opcions.max:
        print(f'{GRIS}… i {num(len(files) - opcions.max)} valors més (-n 0 per a veure\'ls tots){FI}')


def exporta(fitxer, capcalera, files):
    fitxer = os.path.expanduser(fitxer)
    if fitxer.lower().endswith('.xlsx'):
        try:
            import openpyxl
        except ImportError:
            raise ErrorConsulta('Per a exportar a .xlsx cal openpyxl (pip3 install openpyxl). '
                                'També pots exportar a .tsv.')
        llibre = openpyxl.Workbook()
        full = llibre.active
        full.append(capcalera)
        for f in files:
            full.append(f)
        full.freeze_panes = 'A2'
        llibre.save(fitxer)
    else:
        sep = ',' if fitxer.lower().endswith('.csv') else '\t'
        with open(fitxer, 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.writer(f, delimiter=sep)
            w.writerow(capcalera)
            w.writerows(files)
    print(f'Exportat a {fitxer}')


def nombre(text):
    """Converteix a nombre, si es pot, perquè el full de càlcul el tracte com a tal."""
    try:
        return int(text) if text.isdigit() else float(text)
    except ValueError:
        return text


def files_concordanca(resultats, opcions):
    capcalera = ['conversa', 'poblacio', 'comarca', 'subdialecte', 'parlant', 'tipus', 'sexe',
                 'naixement', 'inici', 'fi', 'id_anotacio', 'audio', 'context_esquerre',
                 'coincidencia', 'context_dret', 'lemes', 'etiquetes']
    files = []
    for d, ui, i, fi in resultats:
        u = d.us[ui]
        esq, dre = context(d, i, fi, opcions.context)
        toks = d.toks[i:fi]
        files.append([d.attrs.get('id', ''), d.attrs.get('poblacio', ''), d.attrs.get('comarca', ''),
                      d.attrs.get('subdialecte', ''), u.get('parlant', ''), u.get('tipus', ''),
                      u.get('sexe', ''), nombre(u.get('naixement', '')), nombre(u.get('inici', '')),
                      nombre(u.get('fi', '')),
                      u.get('id', ''), d.attrs.get('audio', ''), esq,
                      ' '.join(t[0] for t in toks), dre,
                      ' '.join(t[1] for t in toks), ' '.join(t[2] for t in toks)])
    return capcalera, files


# ---------------------------------------------------------------- programa

def crea_parser():
    p = argparse.ArgumentParser(
        prog='cerca.py',
        description='Concordances i freqüències del corpus Parlars.Dial.1.0 (fitxers verticals locals).',
        epilog='Exemples:\n'
               '  cerca.py \'[lemma="fer"]\' --freq word\n'
               '  cerca.py \'[tag="vblex\\.pii.*"]\' --freq doc.subdialecte\n'
               '  cerca.py \'[lemma="anar"] [tag="vblex\\.inf"]\' -a lemma\n'
               '  cerca.py \'"mos"\' within \'<u tipus="informant"/>\' -o mos.xlsx\n'
               'Sense consulta, entra en el mode interactiu.',
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('consulta', nargs='*', help='consulta en sintaxi CQL (entre cometes simples)')
    p.add_argument('-f', '--freq', metavar='ATRIBUTS',
                   help='taula de freqüències per atributs separats per comes: word, lemma, tag, pos, '
                        'lc, lemma_lc, doc.<atribut>, u.<atribut>')
    p.add_argument('-n', '--max', type=int, default=40, metavar='N',
                   help='línies que es mostren (per defecte 40; 0 = totes)')
    p.add_argument('-c', '--context', type=int, default=7, metavar='N',
                   help='tokens de context a cada costat (per defecte 7)')
    p.add_argument('-a', '--atributs', metavar='ATRIBUTS', default='',
                   help='mostra aquests atributs al costat de cada forma, p. ex. lemma,tag')
    p.add_argument('-i', '--ignora-majuscules', action='store_true',
                   help='no distingeix majúscules i minúscules')
    p.add_argument('-r', '--aleatori', action='store_true',
                   help='mostra les línies en ordre aleatori (útil amb -n per a fer una mostra)')
    p.add_argument('-o', '--exporta', metavar='FITXER',
                   help='desa tots els resultats (o la taula de freqüències) en .xlsx, .tsv o .csv')
    p.add_argument('--corpus', default=CORPUS_PER_DEFECTE, help=argparse.SUPPRESS)
    return p


def executa(docs, opcions):
    text = ' '.join(opcions.consulta)
    opcions.atributs = [a for a in opcions.atributs.split(',') if a]
    for a in opcions.atributs:
        if a not in ATRIBUTS_TOKEN:
            raise ErrorConsulta(f'-a només admet atributs de token: {", ".join(ATRIBUTS_TOKEN)}')
    claus = [a.strip() for a in opcions.freq.split(',')] if opcions.freq else []
    valida_atributs(claus)
    flags = re.IGNORECASE if opcions.ignora_majuscules else 0
    elements, withins = Analitzador(text, flags).consulta()
    resultats = cerca(docs, elements, withins)

    total_paraules = paraules_subcorpus(docs, withins)[()]
    converses = len({d.attrs.get('id') for d, _, _, _ in resultats})
    relatiu = 10000 * len(resultats) / total_paraules if total_paraules else 0
    print(f'{num(len(resultats))} coincidències en {converses} converses '
          f'({num(relatiu, 1)} per 10.000 paraules; subcorpus de {num(total_paraules)} paraules).')
    if not resultats:
        return
    if claus:
        capcalera, files, estructurals = taula_frequencies(resultats, claus, docs, withins)
        mostra_frequencies(capcalera, files, estructurals, opcions)
        if opcions.exporta:
            exporta(opcions.exporta, capcalera, files)
    else:
        mostra_concordanca(resultats, opcions)
        if opcions.max and len(resultats) > opcions.max:
            print(f'{GRIS}Es mostren {opcions.max} de {num(len(resultats))} '
                  f'(-n 0 per a veure-les totes; -o fitxer.xlsx per a desar-les).{FI}')
        if opcions.exporta:
            capcalera, files = files_concordanca(resultats, opcions)
            exporta(opcions.exporta, capcalera, files)


def separa_linia(linia):
    """Separa la consulta (abans de la primera opció -x/--xxx fora de cometes) de les opcions."""
    dins = False
    for k, c in enumerate(linia):
        if c == '"' and (k == 0 or linia[k - 1] != '\\'):
            dins = not dins
        elif not dins and c == '-' and (k == 0 or linia[k - 1] == ' ') and \
                k + 1 < len(linia) and (linia[k + 1].isalpha() or linia[k + 1] == '-'):
            return linia[:k].strip(), linia[k:]
    return linia.strip(), ''


AJUDA_INTERACTIVA = '''Escriu una consulta i, si vols, opcions darrere. Exemples:
  [lemma="fer"]
  [lemma="fer"] --freq word
  [tag="vblex\\.pii.*"] --freq doc.subdialecte
  [lemma="anar"] [tag="vblex\\.inf"] -a lemma -n 20
  "mos" within <u tipus="informant"/> -o mos.xlsx
Opcions: -f/--freq, -n/--max, -c/--context, -a/--atributs, -i, -r/--aleatori, -o/--exporta.
«ajuda» mostra aquest text, «opcions» les explica totes i «ix» acaba.'''


def interactiu(docs, parser):
    print(AJUDA_INTERACTIVA)
    while True:
        try:
            linia = input('\nparlars> ').strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if not linia:
            continue
        if linia in ('ix', 'eixir', 'surt', 'q', 'quit', 'exit'):
            return
        if linia in ('ajuda', '?'):
            print(AJUDA_INTERACTIVA)
            continue
        if linia == 'opcions':
            parser.print_help()
            continue
        consulta, resta = separa_linia(linia)
        try:
            opcions = parser.parse_args(shlex.split(resta))
            opcions.consulta = [consulta]
            executa(docs, opcions)
        except SystemExit:
            pass
        except ErrorConsulta as e:
            print(f'Error: {e}')
        except ValueError as e:
            print(f'Error en les opcions: {e}')


def main():
    parser = crea_parser()
    opcions = parser.parse_args()
    docs = carrega(opcions.corpus)
    if not opcions.consulta:
        n = sum(len(d.toks) for d in docs)
        print(f'Parlars.Dial.1.0: {len(docs)} converses, {num(n)} tokens.')
        interactiu(docs, parser)
        return
    try:
        executa(docs, opcions)
    except ErrorConsulta as e:
        sys.exit(f'Error: {e}')


if __name__ == '__main__':
    main()
