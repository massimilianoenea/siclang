# La distribuzione: sic e i pack

Chi usa SicLang installa solo `sic`, la toolchain. I pack che un progetto nomina nel
manifest si scaricano quando servono, nella versione che il manifest dice, e restano
fissati con il loro hash nel lockfile del progetto.

SicLang non ha un registro suo: per il principio di [`CLAUDE.md`](https://github.com/massimilianoenea/siclang/blob/main/CLAUDE.md), versioni,
download, hash, cache e indici li fa già un gestore di pacchetti affermato. `sic` è scritto
in Python e gira già con [uv](https://docs.astral.sh/uv/), quindi `sic` e i pack sono
pacchetti Python, e uv fa tutto il resto.

## Installare sic

```bash
uv tool install siclang
```

`sic` gira su **macOS e Linux** (anche dentro WSL), con Python 3.11 o più recente.
Windows non è supportato: i gate avviano i processi in gruppi POSIX, il driver risponde
su una pipe sua e i pack chiamano `npm`, `node` e `cargo` per nome. I file della
specifica, del lockfile e del build si leggono e si scrivono sempre in UTF-8, qualunque
sia la lingua del sistema; i programmi che servono si cercano nel `PATH` e, se mancano,
`sic` dice quale.

Il pacchetto `siclang` ([`pyproject.toml`](https://github.com/massimilianoenea/siclang/blob/main/pyproject.toml)) contiene i comandi, lo
schema delle dichiarazioni, i prompt, il gate delle schermate e il contratto del
driver (`sic-driver@0.1`): tutto quello che è SicLang. Dentro non c'è nessun target pack.

Il manifest dice con quale `sic` si lavora:

```yaml
toolchain: sic@0.1.0
```

Un `sic` di un'altra versione minore (finché si è a 0.x, una versione minore può cambiare
il linguaggio) si ferma e dice quale installare: `uv tool install siclang==0.2.*`.
`sic --version` dice quale si sta usando.

Il manifest ha uno schema ([`project.schema.json`](https://github.com/massimilianoenea/siclang/blob/main/docs/project.schema.json)): una chiave
sconosciuta, un pack scritto male o un file che non è YAML fermano ogni comando con
`E0270` e la riga. Un errore che non è del progetto (un programma che manca, un comando
che non finisce) esce con `sic <comando>: error: ...` e codice 1, senza traccia; con
`SIC_DEBUG=1` la traccia c'è. `sic` tiene i suoi file in `.sic/`, che si tiene fuori da
git da sola (`.sic/.gitignore`).

## I pack

Ogni versione di un pack è un pacchetto a sé, `sic-pack-<nome>`, con la versione del pack
più un numero di correzione: `typescript@0.2` nel manifest è `sic-pack-typescript` 0.2.x.
Il pacchetto contiene la cartella del pack con il suo nome (`typescript/generate.py`,
`typescript/runtime/...`) e dipende dai pack che usa: i due target pack dipendono da
`sic-pack-postgres`, lo strato neutro delle letture.

| Pacchetto | Versioni | Contenuto |
| --- | --- | --- |
| `sic-pack-typescript` | 0.1.0, 0.2.0 | il target pack TypeScript, con Drizzle |
| `sic-pack-rust` | 0.1.0 | il target pack Rust |
| `sic-pack-postgres` | 0.1.0 | lo strato neutro delle letture e il suo SQL |

Le librerie vere (Hono, Drizzle, axum) restano dipendenze npm o cargo del codice
generato, fissate dal pack come prima.

[`tools/dist.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/dist.py) costruisce i pacchetti di `sic` e di ogni versione di
ogni pack ufficiale in una cartella: quello che andrebbe sull'indice. Le versioni di un
pack restano affiancate nella sua cartella di `targets/`.

## Da dove viene un pack

`sic` cerca un target pack, nell'ordine ([`tools/sic_packs.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_packs.py)):

1. **nel progetto**, se il manifest gli dà una cartella: un pack di quel progetto solo;
2. **in un checkout di SicLang** (`targets/<nome>/`), dove i pack si sviluppano;
3. **nella cache**, scaricato da uv dall'indice.

```yaml
packs:
  typescript: packs/typescript      # un pack di questo progetto: una cartella
  kotlin: acme-sic-kotlin           # un pack di terzi: il suo pacchetto
```

Un pack di terzi è un pacchetto Python qualsiasi con dentro la cartella del pack (con il
suo `generate.py` e, se non è un pack ufficiale, `EXT`, l'estensione della logica libera).
Passa dagli stessi contratti e dagli stessi gate dei pack ufficiali: come si compila,
come si lanciano gli esempi e come parte il driver lo dichiara il pack stesso
([`targets.md`](targets.md#cosa-un-pack-dichiara-a-sic)).

L'indice è quello di uv: PyPI, un indice privato, `UV_INDEX_URL`, `UV_FIND_LINKS`,
`uv.toml`. Con le sue credenziali, se è privato.

## Il lockfile e la cache

La prima volta che un progetto ha bisogno dei suoi pack, `sic` chiede a uv di fissarli
(`uv pip compile --generate-hashes`): ogni pacchetto, dipendenze comprese, con la sua
versione esatta e il suo hash, in `sic.lock/packs.txt`.

```text
# sic: the packs of this project, pinned with their hashes; written by sic, read by uv
# wants: sic-pack-typescript==0.2.*
sic-pack-postgres==0.1.0 \
    --hash=sha256:...
sic-pack-typescript==0.2.0 \
    --hash=sha256:...
```

Da lì uv installa esattamente quelli, controllandone l'hash (`--require-hashes`), in una
cartella della cache (`~/.cache/sic/packs`, o `SIC_CACHE`) che prende il nome dall'hash
del lockfile: due progetti con gli stessi pack la condividono, e un build già fatto
funziona offline. Un pacchetto che non ha l'hash del lockfile ferma il build. Se il
manifest nomina altre versioni (dopo `sic upgrade`, per esempio), `sic` fissa di nuovo.

In CI si usa `sic --locked <comando>` (o `SIC_LOCKED=1`): un `sic.lock/packs.txt` che non
corrisponde più al manifest ferma il comando invece di essere riscritto, come
`--locked` di cargo e `--frozen` di uv.

Si scaricano solo i target pack che il manifest nomina, con le loro dipendenze. I comandi
che lavorano su tutti i target (`lock`, `verify`) senza `--target` prendono quelli
del manifest.

## La licenza

`siclang` e i pacchetti dei pack ufficiali sono sotto Apache-2.0 e lo dichiarano
(`License-Expression`), con dentro `LICENSE` e `LICENSE-0BSD`. I pack che copiano dei
runtime nel build dichiarano `Apache-2.0 AND 0BSD`: quei file, e tutto quello che `sic` e
i pack scrivono nel progetto, sono sotto 0BSD e restano del progetto, senza note da
conservare (D42 in [`decisions.md`](decisions.md)). Un pack di terzi dichiara la sua.

## La firma

L'integrità la danno gli hash del lockfile: uv non installa un pacchetto diverso da quello
fissato la prima volta. La provenienza, cioè chi ha costruito il pacchetto, su PyPI la
danno le attestazioni (Sigstore) di chi pubblica con il trusted publishing. Oggi nessun
pacchetto è pubblicato: verificare le attestazioni si aggiunge quando i pack andranno
sull'indice, con gli strumenti che PyPI offre, non con un formato nostro.

## La prova

[`tests/check_distribution.py`](https://github.com/massimilianoenea/siclang/blob/main/tests/check_distribution.py) è il criterio di uscita
della fase 7. Simula una macchina pulita: una home, una cache di uv e una di `sic` nuove,
e come indice i pacchetti che `tools/dist.py` costruisce dal checkout, senza pubblicare
niente. Installa `sic` con `uv tool install` e lo esegue fuori dal repository. Poi
controlla che:

- una copia della lista della spesa che nomina solo TypeScript passi `check` e `test`
  e si costruisca, e che il lockfile fissi TypeScript e Postgres con i loro hash;
- la cache abbia TypeScript e Postgres, e non Rust;
- il build sia identico a quello di un checkout;
- offline, senza la cartella del build, si costruisca di nuovo dalla cache;
- un lockfile con un hash sbagliato fermi il build;
- `typescript@0.1` nel manifest faccia fissare di nuovo, alla 0.1;
- un pack del progetto (una cartella) si usi senza scaricare niente;
- un pack di terzi si scarichi con il nome del suo pacchetto;
- `siclang` e i pack ufficiali dichiarino la loro licenza, e un pack di terzi nessuna di SicLang;
- un manifest che chiede un altro `sic` dica quale installare.

## Limiti

- Il gate delle schermate installa le sue dipendenze npm accanto a sé, dentro
  l'installazione di `sic`, al primo uso.
- `sic explain` conosce solo le cartelle di build dei target pack ufficiali.
- Un pack di un progetto che usa un altro pack (Postgres) lo cerca accanto a sé, nella
  cartella dei pack del progetto.
