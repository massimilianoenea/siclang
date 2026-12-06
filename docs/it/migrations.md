# Le migrazioni del database

Quando la specifica cambia, cambia lo schema del database che la serve: un'entità nuova
è una tabella nuova, un campo nuovo una colonna nuova. Un database in produzione ha già
i suoi dati, e va portato dallo schema di prima a quello di adesso senza perderli. Questo
fanno le migrazioni.

Il passaggio da uno schema all'altro è traduzione meccanica di quello che la specifica
dice, quindi lo scrive SicLang: il database pack (`postgres@0.1`,
[`targets/postgres/migrate.py`](https://github.com/massimilianoenea/siclang/blob/main/targets/postgres/migrate.py)) scrive l'SQL. Applicarlo
a un database, tenere traccia di cosa è già applicato, decidere quando farlo nel deploy
(un job prima dei server, un passo della pipeline, a mano) è del progetto, con lo
strumento che sceglie: SicLang mette le migrazioni nel build nel formato che quegli
strumenti leggono, e nient'altro.

## La cartella `migrations/`

Le migrazioni stanno nel progetto, versionate con la specifica:

```text
examples/shopping-list/
  migrations/
    0001_init.sql        # lo schema dal nulla
    0002_note.sql        # il cambio della specifica successivo
    schema.json          # lo schema dopo l'ultima migrazione
```

Ogni file si scrive una volta, quando la specifica cambia, e non si modifica più: un
database che l'ha già applicato non lo rileggerebbe. `schema.json` è lo schema che le
migrazioni producono, così `sic` sa da dove parte la prossima.

## `sic migrate`

```bash
uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py migrate examples/shopping-list --name note
```

`sic migrate` confronta lo schema che la specifica chiede con `schema.json` e scrive la
migrazione successiva. La prima volta scrive lo schema intero. Si lancia quando una
versione della specifica va verso un database che ha già dei dati, non a ogni modifica:
tra una versione e l'altra i test e la modalità di sviluppo usano uno schema nuovo ogni
volta.

Lo schema è quello delle tabelle, non del testo: spostare un'entità nel file, o
aggiungere della prosa sopra, non cambia niente e non scrive migrazioni.

La maggior parte di una migrazione la dice il cambio della specifica:

| Nella specifica | Nella migrazione |
| --- | --- |
| un'entità nuova | `CREATE TABLE`, con le sue chiavi esterne e i suoi indici |
| un campo opzionale nuovo | `ADD COLUMN` |
| un campo obbligatorio nuovo con `default` | `ADD COLUMN ... DEFAULT`: i record che ci sono già prendono il default |
| un campo che diventa obbligatorio, con `default` | i record senza valore prendono il default, poi `SET NOT NULL` |
| un campo che diventa opzionale | `DROP NOT NULL` |
| un `Integer` che diventa `Decimal` | `ALTER COLUMN ... TYPE` |
| valori nuovi di un enum o degli stati | il vincolo `CHECK` riscritto |
| `on_delete` cambiato | la chiave esterna riscritta |
| un `many<...>` nuovo o tolto | il trigger che toglie gli id cancellati, riscritto |
| `unlinkable` aggiunto o tolto | il `DEFAULT` dell'id cambiato: i record nuovi prendono id a caso (o di nuovo dalla sequenza). I record che ci sono già tengono i loro id, che seguono ancora l'ordine in cui sono nati: rinumerarli, se serve, è del progetto |

Quello che il cambio non può dire è cosa è successo a quello che non c'è più: è stato
rinominato (i dati restano) o tolto (i dati si perdono)? `sic migrate` non lo indovina:
si ferma e chiede di dirlo.

```bash
uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py migrate examples/shopping-list --name rinomina --rename Household.color=colour --rename Tag=Label
```

| Opzione | Cosa dice |
| --- | --- |
| `--rename Entità=Nuova` | un'entità rinominata: la tabella cambia nome, i dati restano |
| `--rename Entità.campo=nuovo` | un campo rinominato (dell'entità con il suo nome nuovo) |
| `--rename Entità.campo.valore=nuovo` | un valore di un enum o degli stati rinominato: i record che lo hanno passano al nuovo |
| `--drop Entità`, `--drop Entità.campo` | tolto, con i suoi dati |

## Gli errori

| Codice | Quando |
| --- | --- |
| `E0520` | un campo obbligatorio senza `default`, nuovo o prima opzionale: i record che ci sono già hanno bisogno di un valore. Si dà un `default` nella specifica |
| `E0521` | un'entità o un campo che non c'è più, senza `--rename` né `--drop` |
| `E0522` | il tipo di un campo cambia e i valori che ci sono non si convertono: si aggiunge un campo nuovo e si toglie il vecchio |
| `E0523` | un valore di un enum o degli stati non c'è più, e dei record possono averlo: si rinomina verso un altro valore |
| `E0524` | ci sono migrazioni ma manca `schema.json` |
| `W0524` | lo schema della specifica non è più quello dell'ultima migrazione: lo dicono `sic build` e `sic migrate --check` (che esce con 1) |
| `W0525` | `sic build`, su un database: una lettura con condizioni o un ordine che il database non sa valutare, o un `unique` o un invariante che non sa controllare. L'app li valuta record per record, che su una tabella grande è lento; si riscrive la regola in una forma che il database valuta |

## Nel build

Se il progetto ha `migrations/`, i target pack le portano nel build nel formato che
strumenti affermati leggono. Il server non le applica: parte su un database che ha già lo
schema.

| Target | Nel build | Per esempio, applicate da |
| --- | --- | --- |
| TypeScript | `drizzle/<nome>.sql` e `drizzle/meta/_journal.json` | `drizzle-kit migrate` (con `drizzle.config.ts` e `DATABASE_URL`) |
| Rust | `migrations/V<n>__<nome>.sql` | il CLI di refinery, Flyway, o qualunque strumento che le applica in ordine |

Senza `migrations/` il build è quello di sempre, e il database deve avere già lo schema.

## La prova

[`tests/check_migrations.py`](https://github.com/massimilianoenea/siclang/blob/main/tests/check_migrations.py) cambia la lista della spesa
quattro volte (campi nuovi con e senza default, un'entità nuova, un campo e un'entità
rinominati, un campo che diventa obbligatorio, un'entità tolta) e controlla che:

- quello che la specifica non può dire fermi `sic migrate` con il suo codice;
- su Postgres le quattro migrazioni applicate una dopo l'altra, con dei record scritti in
  mezzo, tengano i record e arrivino allo stesso catalogo dello schema dell'ultima
  specifica scritto dal nulla: tabelle, colonne, tipi, vincoli, indici, trigger, funzioni;
- `drizzle-kit migrate` applichi la cartella `drizzle/` del build TypeScript su un
  database vuoto, una volta sola, e arrivi a quel catalogo; i file `V<n>__<nome>.sql` del
  build Rust, applicati in ordine, ci arrivino anche loro;
- i server rispondano sul database migrato senza migrarlo loro.

## Limiti

- Un rinomino è detto, non riconosciuto: anche quando un campo sparisce e uno dello
  stesso tipo appare nella stessa entità, `sic migrate` chiede.
- I dati si trasformano solo nei modi della tabella: un valore calcolato da altri campi,
  o un campo spezzato in due, non hanno ancora un modo di dirsi nella specifica.
- I nomi degli indici di una tabella rinominata restano quelli di prima.
