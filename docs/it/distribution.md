# La distribuzione: sic

Questa pagina dice come si installa `sic` e cosa installa da sé un progetto. La leggono quelli
che preparano una macchina o un deploy.

Chi usa SicLang installa solo `sic`, la toolchain. Non c'è altro da scaricare: SicLang non
genera codice e non ha pack (D52). Il backend, l'interfaccia e le loro dipendenze sono del
progetto, e si installano con gli strumenti del progetto (npm, pip, cargo…).

SicLang non ha un registro suo. Per il principio di
[`CLAUDE.md`](https://github.com/massimilianoenea/siclang/blob/main/CLAUDE.md), versioni,
download, hash, cache e indici li gestisce un gestore di pacchetti affermato. `sic` è scritto
in Python e gira con [uv](https://docs.astral.sh/uv/), quindi `sic` è un pacchetto Python e uv
fa il resto.

## Installare sic

`sic` è su [PyPI](https://pypi.org/p/siclang), come pacchetto `siclang`:

```bash
uv tool install siclang
```

Ogni versione la costruisce e la carica il workflow `release` del repository, con il trusted
publishing di PyPI: nessun token, e ogni file porta un'attestazione Sigstore del workflow che
l'ha costruito. Per controllare che quello che hai installato venga da questo repository, con
lo strumento già diffuso:

```bash
uvx pypi-attestations verify pypi --repository https://github.com/massimilianoenea/siclang pypi:siclang-0.1.0-py3-none-any.whl
```

Per lavorare su `sic` stesso, si usa invece da una copia del repository:

```bash
git clone https://github.com/massimilianoenea/siclang && cd siclang
alias sic='uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python --with gherkin-official python tools/sic.py'
```

`sic` gira su **macOS e Linux** (anche dentro WSL), con Python 3.11 o più recente. Windows non
è supportato: i gate avviano processi in gruppi POSIX e il driver risponde su una sua pipe.
Specifica e manifest si leggono e si scrivono sempre in UTF-8, qualunque sia la lingua del
sistema. I programmi che servono a `sic` si cercano in `PATH`; se ne manca uno, `sic` dice
quale.

Il pacchetto `siclang` ([`pyproject.toml`](https://github.com/massimilianoenea/siclang/blob/main/pyproject.toml))
contiene tutto quello che è SicLang: i comandi, lo schema delle dichiarazioni, l'interprete di
riferimento, i prompt, il gate delle schermate e il contratto del driver (`sic-driver@0.1`).

Il manifest dice con quale `sic` lavorare:

```yaml
toolchain: sic@0.1.0
```

Un `sic` di un'altra versione minore (finché siamo alla 0.x, una versione minore può cambiare
il linguaggio) si ferma e dice quale installare: `uv tool install siclang==0.2.*`.
`sic --version` dice quale è in uso.

Il manifest ha uno schema ([`project.schema.json`](https://github.com/massimilianoenea/siclang/blob/main/docs/project.schema.json)).
Una chiave sconosciuta, un comando scritto male o un file che non è YAML fermano ogni comando
con `E0270` e la riga. Un errore che non è del progetto (un programma che manca, un comando che
non finisce) esce con `sic <comando>: error: ...` e codice 1, senza traceback; con
`SIC_DEBUG=1` si vede il traceback. `sic` tiene i suoi file in `.sic/` (la IR, le riproduzioni
di `sic fix`, le schermate catturate), che si esclude da git da solo (`.sic/.gitignore`).

## Cosa installa il progetto

Le dipendenze del backend sono del progetto. Le installa il comando `build` del manifest
(`npm ci` nella lista della spesa), e `sic verify` lo esegue prima dei driver
([`native.md`](native.md#il-backend-in-projectyaml)). Quelle dell'interfaccia le installa il
suo comando `install` ([`screens.md`](screens.md)). Versioni, lockfile e indici sono quelli dei
gestori di pacchetti del progetto.

Il gate delle schermate usa Playwright e axe per il suo browser. Al primo uso `sic` li installa
con `npm ci`, dal lockfile del gate, e Chromium con `npx playwright install`, nella sua cache:
`$SIC_CACHE`, oppure `siclang/` nella cartella di cache dell'utente (`$XDG_CACHE_HOME`,
`~/Library/Caches` su macOS, `~/.cache` su Linux). Mai dentro l'installazione di `sic`, che può
essere di sola lettura. La cartella prende il nome dall'hash dei file del gate, così un'altra
versione di `sic` ha la sua; cancellarla non fa danni, il gate successivo la reinstalla.

## La skill per l'AI

Chi usa SicLang parla con l'AI, quindi l'AI deve sapere come si usa `sic`. Il repository ha
una skill apposta, nel formato aperto Agent Skills:
[`skills/siclang`](https://github.com/massimilianoenea/siclang/tree/main/skills/siclang).
Dà all'AI il modo di lavorare (i blocchi, gli esempi che servono al gate, `sic check`,
`sic test`, il backend e `sic verify`, le schermate con `sic design`), il confine tra
specifica e codice del progetto, come leggere gli errori di `sic` e gli sbagli che un backend
fa più spesso. È documentazione, non codice: non nomina librerie e non aggiunge niente a un
progetto.

La può usare qualunque agente che legge le skill. Si installa con lo strumento già diffuso,
oppure copiando la cartella in quella delle skill dell'agente (per Claude Code,
`.claude/skills/` nel progetto o `~/.claude/skills/`):

```bash
npx skills add massimilianoenea/siclang
```

`tests/check_docs_code.py` la controlla come la documentazione: ogni comando, opzione e
codice di errore che nomina esiste in `sic`.

## La licenza

`siclang` è sotto Apache-2.0 e lo dichiara (`License-Expression`), con i file di licenza
dentro. Quello che un progetto scrive (la specifica, le schermate, `native/`) è del progetto:
nessuna licenza di SicLang lo tocca. Quello che `sic` scrive nella cartella `.sic/` del
progetto o stampa per la sua specifica è sotto 0BSD (D42 e D54 in
[`decisions.md`](decisions.md)).
