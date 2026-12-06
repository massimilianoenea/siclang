# Aggiornamenti — v0.1 (bozza)

La fase 6: una versione nuova di un linguaggio o di un framework non si migra a mano,
perché non c'è codice scritto a mano da migrare. Diventa una versione nuova del target
pack, e il progetto ci passa rigenerando, attraverso lo stesso gate di ogni altra
modifica.

## Le versioni di un pack

Un target pack ha più versioni affiancate, ognuna con la sua toolchain fissata. Quelle
del pack TypeScript:

| | `typescript@0.1` | `typescript@0.2` |
| --- | --- | --- |
| TypeScript | 5.9.3 | 7.0.2, il compilatore nativo |
| Tipi di Node | 24.10.1 | 26.6.11 |
| Livello del linguaggio per `tsc` | ES2023 | ES2025 |
| Node nel contratto della logica | 24 | 26 |

Generatore e runtime sono gli stessi: cambia ciò che la versione fissa (`VERSIONS` in
[`targets/typescript/generate.py`](https://github.com/massimilianoenea/siclang/blob/main/targets/typescript/generate.py)). Una toolchain
nuova è una versione nuova del pack, e quelle vecchie restano: un progetto che non si è
spostato si costruisce come prima, byte per byte. Il pack Rust ha per ora una versione
sola, `rust@0.1`: al 4 dicembre 2026 nessuna delle sue dipendenze ha una major nuova.

Un progetto si costruisce con la versione che il suo manifest nomina, in qualunque
ruolo. Un target in più, come il Rust della lista della spesa, si nomina con `also`:

```yaml
targets:
  app: typescript@0.2
  database: postgres@0.1
  orm: drizzle@0.1
  also: rust@0.1
```

Un pack che il manifest non nomina si costruisce con la sua ultima versione, che cambia
quando ne esce una nuova: per questo i due progetti d'esempio nominano tutti e due i
target.

Ogni frammento del lockfile dice per quale versione è stato scritto
(`target=typescript@0.2` nella sua intestazione). Se il manifest nomina un'altra versione
dello stesso pack, `build` si ferma:

| Codice | Quando |
| --- | --- |
| E0503 | Il frammento è stato scritto per un'altra versione del pack: `sic upgrade` |

## `sic upgrade`

```sh
sic upgrade <progetto> <pack>[@<versione>] [--cases N] [--sessions N] [--steps N] [--seed S]
```

Senza versione, l'ultima del pack. Il progetto non cambia finché tutto non è passato:

1. **Copia.** Il progetto si copia in `.sic/upgrade/<pack>@<versione>/project`, e nella
   copia il manifest nomina la versione nuova.
2. **Lockfile.** Ogni frammento della logica libera per quel pack si prova sulla
   versione nuova con il suo gate, come `sic lock --check`. Se passa, resta com'è e
   cambia solo la sua intestazione. Se non passa, perché non compila più o perché si
   comporta in un altro modo, l'aggiornamento si ferma e lo nomina (`NOT UPGRADED`), con
   il suo brief in `.sic/upgrade/<pack>@<versione>/briefs/`: l'AI che lavora sul
   progetto lo riscrive per la versione nuova in `.sic/upgrade/<pack>@<versione>/fragments/`
   e lancia di nuovo `sic upgrade`, che lo prende da lì con lo stesso gate. `sic` non
   chiama mai un modello.
3. **Verifica.** `sic verify` sulla copia, per quel target: build, esempi e sessioni
   casuali contro l'interprete, in memoria e, con `SIC_DATABASE_URL`, su Postgres.
4. **Ritorno.** Solo se tutto passa, il manifest e il lockfile tornano nel progetto
   (`UPGRADED`). Altrimenti il progetto resta com'era (`NOT UPGRADED`), e la copia resta
   per chi vuole capire.

Il codice generato non si versiona, ma cambia: `sic upgrade` scrive accanto alla copia
il diff tra i due build (`generated.diff`) e la toolchain che cambia, da rivedere insieme
al diff di manifest e lockfile. Tutto ciò che stampa finisce anche in `report.txt`.

```text
...  typescript@0.1 -> typescript@0.2, on a copy: .sic/upgrade/typescript@0.2/project
     toolchain: @types/node 24.10.1 -> 26.6.11, es es2023 -> es2025, ..., typescript 5.9.3 -> 7.0.2
...  OrderForShopping: the fragment for typescript@0.1, on typescript@0.2 with its gate
ok   OrderForShopping -> typescript: 40 cases
...  sic verify on typescript@0.2
OK   typescript: build and tsc --strict
...
3 sessions, seed 0: 949 requests (...), 1898 answers and as many dumps compared, 0 failing
     the generated code: 12 files change (.sic/upgrade/typescript@0.2/generated.diff)
UPGRADED typescript@0.1 -> typescript@0.2; fragments: 1 carried over. Review the diff of project.yaml and sic.lock, then release.
```

| Uscita | |
| --- | --- |
| 0 | aggiornato, o già su quella versione |
| 1 | la versione nuova non passa: un frammento da riscrivere per lei, o il gate di verifica; il progetto non cambia |
| 2 | non parte: pack o versione sconosciuti, un pack che il manifest non nomina, un lockfile non aggiornato alla specifica |

Le regole sono quelle dell'auto-fix: l'AI riscrive solo frammenti della logica libera,
la specifica non si tocca, e niente entra nel progetto senza passare dal gate.

`node_modules` si riusa solo se ogni dipendenza ha la versione che `package.json`
fissa: prima bastava che ci fosse, e un build per TypeScript 7 avrebbe usato il 5.9 già
installato.

## I due esempi, su TypeScript 7

Il 4 dicembre 2026 i due progetti d'esempio sono passati a `typescript@0.2` con
`sic upgrade`. Nella lista della spesa il frammento di `OrderForShopping` ha passato il
suo gate su TypeScript 7 ed è rimasto com'era: è cambiata una riga del manifest e una
dell'intestazione del lockfile. `sic verify` è passato su memoria e Postgres: 949 e 958
richieste, nessuna differenza. Nel codice generato cambiano 12 e 11 file: le
intestazioni che nominano il pack, `package.json` e `tsconfig.json`. Il controllo dei
tipi della lista della spesa passa da circa 0,85 a 0,35 secondi.

## La prova

`tests/check_upgrade.py` (criterio 9 in [`targets.md`](targets.md#la-verifica)), su una copia della
lista della spesa riportata a `typescript@0.1`; dove serve, la prova fa la parte dell'AI
e scrive il frammento per la versione nuova:

| Caso | Atteso |
| --- | --- |
| l'aggiornamento a `typescript@0.2` | `UPGRADED`, il frammento portato com'è; `sic verify` con TypeScript 7.0.2 installato, anche su Postgres; la specifica non cambia; `sic build` usa la 0.2 |
| la 0.2 di una copia degli strumenti rinomina una funzione del runtime che il frammento usa | il frammento non compila: `NOT UPGRADED` con il suo brief; riscritto col nome nuovo, `UPGRADED` |
| lo stesso, ma riscritto col frammento vecchio | `NOT UPGRADED`, il progetto identico byte per byte |
| la 0.2 di una copia degli strumenti ha un bug (creare una lista lancia un'eccezione) | `sic verify` lo trova: `NOT UPGRADED`, il progetto identico |
| un manifest spostato a mano; una versione che non esiste; la versione che il progetto ha già | E0503 da `build`; uscita 2; uscita 0 senza fare niente |

## Limiti

- **Runtime condivisi.** Le versioni di un pack condividono generatore e runtime. Una
  versione che cambia l'API del runtime avrà bisogno del suo: la prova lo simula
  cambiando l'uscita del generatore, il pack non lo sa ancora fare.
- **Versioni vecchie e sviluppo.** Una versione vecchia resta identica byte per byte
  finché nessuno cambia il generatore o il runtime che condivide con le altre. Mentre i
  pack sono in sviluppo, ciò che non cambia è la toolchain, non i byte.
- **Node.** La versione di Node non è controllata: il pack la nomina nel contratto della
  logica, ma il driver e i test girano con il Node installato.
- **Solo i target pack.** `sic upgrade` vale per `typescript` e `rust`. I pack del
  database (`postgres`, `drizzle`) hanno una versione sola. Quando ne avranno
  due e cambierà il modo di scrivere lo schema, il passaggio sarà una migrazione come
  quelle dei cambi della specifica ([`migrations.md`](migrations.md)).
- **Un pack alla volta.** Un aggiornamento che tocca due pack insieme si fa in due passi.
