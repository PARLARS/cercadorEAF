# Cercador EAF del corpus Parlars.Dial.1.0

Aquest paquet permet fer cerques lingüístiques en CQL (el llenguatge de consultes de Sketch Engine) directament sobre els fitxers EAF del corpus oral **Parlars.Dial.1.0**. Els resultats es desen en un fitxer Excel. Tot funciona en el vostre ordinador: no s'envia res a cap servei extern.

El paquet **no conté les dades del corpus**. Cal descarregar-les a part de Zenodo.

## Contingut

- `LLEGIU-ME.md`: aquest fitxer.
- `CLAUDE.md`: les instruccions per a Claude Code (vegeu «Ús amb Claude»).
- `Cercador local/cerca_eaf.py`: el cercador.
- `Cercador local/cerca.py`: el motor de consultes CQL que fa servir el cercador.
- `Sketch Engine/eaf_a_vert.py`: la lectura dels EAF, que també fa servir el cercador.
- `Resultats/`: on es desen els resultats.

## Preparació

1. Cal tindre **Python 3** i el mòdul `openpyxl`. Si no el teniu, l'instal·leu així:
   ```bash
   python3 -m pip install --user openpyxl
   ```
2. Descarregueu el corpus de Zenodo: https://doi.org/10.5281/zenodo.24310813
3. Poseu la carpeta del corpus **dins d'aquesta carpeta**, en una subcarpeta amb qualsevol nom. Ha de contenir els 20 EAF i el fitxer de metadades (`…Metadades.xlsx`). El cercador la troba sol. Si no la troba, indiqueu-la amb `--dades <carpeta>`.
4. Feu aquesta prova des d'aquesta carpeta:
   ```bash
   python3 "Cercador local/cerca_eaf.py" '[tag=".*\.ifi\..*"]' -o prova
   ```
   Ha de donar **370 casos en 12 textos**. Després podeu esborrar `Resultats/prova.xlsx`.

## Ús amb Claude

Obriu aquesta carpeta amb Claude Code. Claude llegirà `CLAUDE.md` i seguirà les normes del projecte. Li podeu demanar les cerques en CQL o amb paraules, per exemple «el passat perifràstic» o «*haver-hi* en singular amb un nom plural a 3 mots». Si no li doneu la consulta CQL, Claude us la proposarà, la comprovarà en el corpus i us explicarà les limitacions.

## Ús directe

```bash
python3 "Cercador local/cerca_eaf.py" '<consulta CQL>' -o <nom_del_fitxer>
```

Exemples de consultes:
- Passat simple: `[tag=".*\.ifi\..*"]`
- Lema *comprar*: `[lemma_lc="comprar"]`
- *Haver-hi* en 3a persona del singular amb un nom plural darrere, a 3 mots com a màxim: `[lemma="haver-hi" & tag="vblex\..*\.p3\.sg"] [lemma!="haver-hi"]{0,2} [tag="n\..*\.pl"]`

Opcions:

| Opció | Què fa |
|---|---|
| `-o NOM` | Nom del fitxer de resultats (`Resultats/NOM.xlsx`). |
| `-c N` | Tokens de context a cada costat (per defecte 7). |
| `--intervencions N` | Intervencions anteriors i posteriors que s'afegeixen a la columna de la intervenció (per defecte 2; 0: només la del cas). |
| `-n N` | Línies que es mostren en pantalla (per defecte 10). |
| `-i` | No distingeix majúscules de minúscules. |
| `-f ATRIBUTS` | Només una taula de freqüències, p. ex. `-f lemma`, `-f tag` o `-f doc.id`. |
| `--dades CARPETA` | Carpeta del corpus, si el cercador no la troba sol. |

La consulta admet els atributs `word`, `lemma`, `tag`, `pos`, `lc` i `lemma_lc`. També admet seqüències de tokens, repeticions (`?`, `*`, `+`, `{m,n}`) i restriccions `within` amb les metadades de la intervenció (`<u tipus="informant"/>`, `sexe`, `naixement`, `subdialecte`…), del text (`<doc poblacio="…"/>`) i de les marques de transcripció (`<edirecte/>`, `<llenguacastella/>`…). Cap coincidència no passa d'una intervenció a la següent.

## Els resultats

Cada cerca genera `Resultats/<nom>.xlsx` amb sis fulls:
- **«Casos»**: una fila per cas, amb les dades del text i del parlant, el context, la forma, el lema, la intervenció i l'etiqueta. La columna de la intervenció també porta les 2 intervencions anteriors i les 2 posteriors de qualsevol parlant. Davant de cada intervenció hi ha el codi del parlant (`[ID_001] …`), i la intervenció del cas va en negreta.
- **«Freqüències»**: els casos i la freqüència per 1.000 mots, per 10.000 mots i per milió de mots de cada text i del corpus, amb tots els participants.
- **«Freqüències informants»**: el mateix, però només amb els informants.
- **«Subdialecte informants»**, **«Text i sexe informants»** i **«Subdialecte i dècada inf.»**: les freqüències dels informants per grups.

Compten com a mots tots els tokens excepte la puntuació i les pauses. La freqüència es calcula per grup (casos del grup ÷ mots del grup). Quan un grup té pocs mots, la freqüència no és fiable.

## Normes d'ús

- Els scripts lligen els EAF només en lectura: no modifiquen el corpus.
- Els informants estan pseudonimitzats, però l'àudio conté veus reals. No envieu àudio, transcripcions ni metadades a serveis externs.

## Cita

Sentí, A., & Esplà-Gomis, M. (2026). *Corpus Parlars.Dial.1.0* (Version 1.0) [Dataset]. Zenodo. https://doi.org/10.5281/zenodo.24310813
