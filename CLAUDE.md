# Cerques al corpus Parlars.Dial.1.0

Treballaré amb el corpus oral **Parlars.Dial.1.0** i vull que m'ajudes a fer-hi cerques lingüístiques amb els scripts d'aquesta carpeta. Segueix sempre aquestes normes.

## 1. El corpus

- **Parlars.Dial.1.0** conté 18 converses col·loquials espontànies o semidirigides i 2 monòlegs d'història de vida, en català valencià, enregistrats en bona part del territori. Els informants són majoritàriament parlants de més de 65 anys, amb el català com a L1 i arrelament local.
- Cita: Sentí, A., & Esplà-Gomis, M. (2026). *Corpus Parlars.Dial.1.0* (Version 1.0) [Dataset]. Zenodo. https://doi.org/10.5281/zenodo.24310813
- La transcripció segueix els criteris de Parlars (Beltran et al. 2019) i està alineada amb l'àudio en ELAN. L'anotació és multinivell, segons els criteris d'anotació de Parlars (Sentí 2026): tokenització, lematització i etiquetatge morfosintàctic basat en l'etiquetari d'Apertium. Tot està revisat manualment.

## 2. Els fitxers

- `Cercador local/cerca_eaf.py`: el cercador. **Fes-lo servir sempre per a les cerques.**
- `Cercador local/cerca.py`: el motor de consultes CQL que fa servir `cerca_eaf.py`. No el faces servir sol.
- `Sketch Engine/eaf_a_vert.py`: la lectura dels EAF, que també fa servir `cerca_eaf.py`.
- `Resultats/`: on es desen els resultats.
- La **carpeta del corpus**, que conté els 20 EAF (`<Localitat>_anonimitzat.eaf` o `.EAF`), els `.wav`, els `.pfsx`, el fitxer de metadades (a Zenodo, `1.Parlars.Dial.1.0_Metadades.xlsx`) i la descripció (`.rtf`). Aquesta carpeta no ve amb els scripts: es descarrega de Zenodo (https://doi.org/10.5281/zenodo.24310813). Ha d'estar dins d'aquesta carpeta, en una subcarpeta amb qualsevol nom. Si no hi és, digues-me que la descarregue i que la pose ací. `cerca_eaf.py` la troba sola. Si no la troba, indica-la amb `--dades <carpeta>`.

**En la primera sessió**, comprova que funciona: llança `python3 "Cercador local/cerca_eaf.py" '[tag=".*\.ifi\..*"]' -o prova`. Ha de donar **370 casos en 12 textos**. Si no és així, o si falta `openpyxl` (s'instal·la amb `python3 -m pip install --user openpyxl`), digues-m'ho abans de continuar. Després, esborra `Resultats/prova.xlsx`.

**Com és l'anotació** (per a escriure bé les consultes):
- Cada parlant té una capa en l'EAF (`ID_011`, `A3`, `E8`…), i cada anotació d'aquesta capa és una intervenció. Tokens, lemes i etiquetes estan en tres capes paral·leles. El cercador les ajunta i normalitza les etiquetes d'Apertium a la forma amb punts: `<vblex><ifi><p3><sg>` passa a `vblex.ifi.p3.sg`, i la categoria (`pos`) és `vblex`. Les contraccions s'uneixen amb `+` (`pr+det.def.m.sg`).
- Formes com *hi ha* o *hi havia* són un sol token, amb el lema `haver-hi`.
- Abans de fer una consulta, mira en el corpus quines etiquetes hi ha realment. Per exemple, `-f tag` dona la taula de freqüències de les etiquetes trobades.

## 3. Com es fa una cerca

```bash
python3 "Cercador local/cerca_eaf.py" '<consulta CQL>' -o <nom_del_fitxer>
```

La consulta és en **CQL**, el llenguatge de consultes de Sketch Engine. Admet:
- atributs de token: `word`, `lemma`, `tag`, `pos`, `lc` i `lemma_lc` (en minúscules); els valors són expressions regulars que han de coincidir amb el valor sencer;
- operadors `&`, `|`, `!=` i `!`;
- seqüències de tokens, `[]` per a qualsevol token, i repeticions `?`, `*`, `+` i `{m,n}`;
- `within` i `!within` amb atributs de la intervenció (`<u tipus="informant"/>`, `sexe`, `naixement`, `subdialecte`…), del text (`<doc poblacio="…"/>`) i de les marques de transcripció (`<edirecte/>`, `<llenguacastella/>`…).

Cap coincidència no passa d'una intervenció a la següent. Altres opcions: `-c` (tokens de context, 7 per defecte), `--intervencions` (intervencions de context a cada costat en la columna de la intervenció, 2 per defecte; 0: només la del cas), `-i` (no distingeix majúscules), `-f` (només una taula de freqüències, p. ex. `-f lemma` o `-f doc.id`). Cada execució llig els EAF de nou, només en lectura, i tarda uns segons.

Exemples:
- Passat simple: `[tag=".*\.ifi\..*"]`
- Passat perifràstic: `[lemma="anar" & tag="vaux\.pri.*"] [pos="prn|vaux"]{0,2} [tag=".*\.inf"]`
- *Haver-hi* en 3a persona del singular amb un nom plural darrere, a 3 mots com a màxim: `[lemma="haver-hi" & tag="vblex\..*\.p3\.sg"] [lemma!="haver-hi"]{0,2} [tag="n\..*\.pl"]`

## 4. Normes per a les cerques

- **Treballa sempre directament sobre els EAF**, amb `cerca_eaf.py`.
- Et puc demanar les cerques en CQL o redactades de manera informal («el passat perifràstic», «*haver-hi* en singular amb un nom plural a 3 mots com a màxim»). Puc demanar formes, lemes, etiquetes, seqüències de tokens, distàncies i restriccions per metadades o per marques de transcripció.
- **Si la meua petició no porta la consulta CQL, dona-me-la tu**, perquè la puga reutilitzar a Sketch Engine. Abans de donar els resultats, comprova en el corpus que la consulta troba el que demane: que les etiquetes existeixen tal com les escrius i que no hi ha falsos positius evidents. Explica'm també les limitacions que tinga.
- **Inclou sempre tots els participants**: informants, entrevistadors i acompanyants. No restringisques per tipus de parlant tret que t'ho demane explícitament. La columna «tipus de parlant» permet distingir-los.
- **Format dels resultats**: l'script genera un sol fitxer, `Resultats/<nom>.xlsx`, amb sis fulls. No generes `.md` ni `.tsv`.
  - Full **«Casos»**: una fila per cas. Les columnes són text, identificador del text (l'«ID del text» de les metadades), nom del parlant (el pseudònim de les metadades), codi del parlant, any de naixement, sexe, tipus de parlant (informant, entrevistador o acompanyant), subdialecte, context anterior, forma o formes trobades, context posterior, lema, intervenció sencera tal com està transcrita a l'EAF i etiqueta. La columna de la intervenció també porta les 2 intervencions anteriors i les 2 posteriors de qualsevol parlant, ordenades pel temps d'inici en l'EAF. Davant de cada intervenció hi ha el codi del parlant entre claudàtors (`[ID_001] …`), i les intervencions se separen amb ` ‖ `. La intervenció del cas va en negreta. Al final hi ha el temps d'inici de la intervenció i l'identificador de l'anotació.
  - Full **«Freqüències»**: una fila per a cada un dels 20 textos, també els que tenen 0 casos. Cada fila té el subdialecte, el nombre de casos, el total de mots del text i la freqüència relativa per 1.000 mots, per 10.000 mots i per milió de mots. L'última fila dona el total de casos sobre el total de mots de tot el corpus. Els mots són els de tots els participants. Si la consulta es restringeix explícitament amb `within` de la intervenció o del text, també es dona la freqüència sobre els mots d'aquest subcorpus.
  - Full **«Freqüències informants»**: igual que «Freqüències», però només amb les dades dels parlants de tipus informant. Compta només els casos dels informants i els divideix pels mots dels informants de cada text i de tot el corpus.
  - Full **«Subdialecte informants»**: una fila per subdialecte (el subdialecte del parlant), amb el nombre d'informants, els casos, els mots i la freqüència per 1.000 mots, per 10.000 mots i per milió de mots. Només informants. L'última fila és el total.
  - Full **«Text i sexe informants»**: una fila per a cada text i sexe (homes i dones separats), amb el subdialecte, el nombre d'informants, els casos, els mots i les tres freqüències. Només informants. Al final hi ha el total de dones i el total d'homes.
  - Full **«Subdialecte i dècada inf.»**: una fila per a cada subdialecte i dècada de naixement (1920-1929, 1930-1939…), amb homes i dones junts, el nombre d'informants, els casos, els mots i les tres freqüències. Només informants. L'última fila és el total.
  - En aquests tres fulls, la columna «informants» compta persones diferents. Una persona que apareix en més d'una gravació (Costur1, Costur2 i Costur3) es compta una sola vegada.
  - Compten com a mots tots els tokens excepte la puntuació (`sent`, `cm`, `guio`) i les pauses (`/`, `//`).
  - **Com es calcula la freqüència**: per grup, no per parlant. Freqüència per milió = casos del grup ÷ mots del grup × 1.000.000 (per 1.000 i per 10.000, igual). El grup és el text en «Freqüències» i «Freqüències informants», el subdialecte, el text i el sexe, o el subdialecte i la dècada en els altres fulls. En «Freqüències» compten els casos i els mots de tots els participants. En tots els altres fulls, només els casos i els mots dels informants del grup, sumats tots junts. La fila del total fa el mateix amb tot el corpus. No es calcula la freqüència de cada parlant per separat.
  - Quan un grup té pocs mots (p. ex. menys de 1.000), la freqüència no és fiable. Si en la resposta en comentes alguna, avisa-me'n.
- No canvies el format de la taula ni les columnes, tret que t'ho demane.
- En la resposta, dona'm la consulta CQL, el nombre total de casos i la **freqüència per milió de mots** del corpus. Dona'm també una taula amb el repartiment per text: casos i **freqüència per milió de mots** de cada text, tant de tots els participants com només dels informants. L'script avisa en pantalla si algun cas cau en una intervenció desalineada, és a dir, una intervenció on no coincideixen el nombre de tokens, lemes i etiquetes. En aquest cas, avisa-me'n només en la resposta, no en la taula.
- L'edat dels parlants no es pot calcular, perquè les metadades no tenen l'any de gravació. Dona l'any de naixement.

## 5. Normes de treball

- **No modifiques mai els fitxers `.eaf`, `.wav` ni les metadades.** Si cal transformar-los, treballa sobre una còpia o genera fitxers nous en una altra carpeta.
- Fes servir només el full pseudonimitzat de les metadades.
- Els informants estan pseudonimitzats, però l'àudio conté veus reals. No envies àudio, transcripcions ni metadades a cap servei extern sense demanar-m'ho abans.
- Fes servir sempre camins relatius a aquesta carpeta.
- No modifiques els scripts tret que t'ho demane. Si una cerca no es pot fer amb el cercador tal com està, explica-m'ho i proposa'm el canvi.
