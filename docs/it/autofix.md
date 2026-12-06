# Auto-fix — v0.1 (bozza)

La fase 4 chiude il giro: un errore in produzione diventa un caso riproducibile, attribuito
a chi deve correggerlo. Se il bug è di un frammento della logica libera, lo riscrive l'AI
che lavora sul progetto e `sic fix --check` lo prova contro l'incidente: `sic` non chiama
mai un modello. La specifica no: ogni sua modifica la decide una persona.

| Di chi è il bug | Come si riconosce | Cosa fa `sic fix` |
| --- | --- | --- |
| del frammento di una `logic` (il lockfile, scritto dall'AI) | il target rompe una garanzia della `logic`, o il frammento fallisce (un'eccezione, un panic) | dice quale frammento riscrivere; l'AI lo riscrive, e `--check` lo blocca solo se passa il gate di `sic lock` con l'incidente come caso in più e se l'incidente, rigiocato, non fallisce più |
| del pack del target (generatore o runtime) | l'interprete risponde, il target fallisce altrove | scrive la riproduzione, un test per chi mantiene il pack |
| della specifica | anche l'interprete fallisce: la specifica non dice cosa succede | scrive la riproduzione, un esempio da completare e aggiungere alla specifica |

Le regole di autonomia sono quelle della roadmap: l'AI corregge da sola solo i frammenti,
con un caso riprodotto; ogni modifica della specifica passa da una persona; una
correzione che non passa il gate resta una bozza, che `sic build` rifiuta.

## Le garanzie a runtime

Una `logic` è l'unico codice che nessuna regola della specifica descrive passo per
passo: la scrive l'AI, e il gate di `sic lock` la prova su casi generati. In
produzione può comunque arrivare un caso che il gate non ha visto. Per questo i target
controllano le `guarantees` di ogni `logic` su ogni risultato, come l'interprete:

```ts
const output = await OrderForShoppingImplementation(input, load)
  .catch((e: unknown) => { throw e instanceof SpecError ? e : Object.assign(
    new SpecError("internal", "OrderForShopping failed: " + String(e), "spec/ordering.md:45"), { cause: e }); });
if (!(/* aisles_ascending */)) throw new SpecError("internal", "OrderForShopping broke its guarantee aisles_ascending", "spec/ordering.md:55");
return output;
```

Una garanzia rotta è un errore `internal`, con la riga della garanzia come `at`;
un frammento che lancia un'eccezione (TypeScript) o va in panic (Rust) dà un errore
`internal` con la riga della `logic`. Nella IR ogni garanzia ha la sua riga
(`logic.<L>.guarantees.<g>.at`, [ir.md](ir.md)).

Il controllo costa quanto le garanzie: per quelle della lista della spesa, una passata
sulla lista ordinata.

## Gli incidenti

Per ogni chiamata che fallisce in modo inatteso (`internal`), un'operazione, una query o
un'attività pianificata, e per ogni reazione che fallisce così dopo il commit della sua
operazione, il servizio di ogni target prepara un incidente: un documento `sic-incident/0.1`, il
contratto che `sic fix` legge. Contiene ciò che serve a rifarla, e dei dati solo quelli
che la richiesta ha letto:

```json
{
 "incident": "sic-incident/0.1",
 "target": "rust@0.1",
 "time": "2026-12-04T09:12:44.120Z",
 "at": "spec/ordering.md:55",
 "error": "internal: OrderForShopping broke its guarantee aisles_ascending",
 "request": {"kind": "call", "name": "ShoppingRoute", "user": 1, "now": "2026-05-01T10:00:00Z",
             "input": {"list": 1}},
 "data": {"User": [...], "Household": [...], "ShoppingList": [...], "Item": [...]}
}
```

| Campo | |
| --- | --- |
| `at` | la riga della specifica: della regola nell'errore, se c'è, altrimenti del passo che stava girando |
| `error` | il messaggio, con lo stack trace (TypeScript) o il testo del panic (Rust) |
| `request` | cosa è stato chiesto (`call` o `schedule`, il nome, l'input), da chi e quando: ciò che serve a rifarlo, senza niente del trasporto |
| `data` | i record letti dalla richiesta, e solo quelli, riletti dopo di lei in una transazione di sola lettura: com'erano prima, perché la sua transazione è stata annullata; nel formato di `dump` del driver ([driver.md](driver.md)): vedi sotto |
| `reaction` | solo per una reazione che è fallita dopo il commit della sua operazione: il nome della reazione. L'operazione ha risposto, `request` è la sua, `at` e `error` sono della reazione |

Dove finisce l'incidente lo decide il progetto: il servizio lo passa all'opzione
`report` ([native.md](native.md)), che il progetto scrive (negli esempi
`native/typescript/incidents.ts` e `native/rust/src/incidents.rs`) e che lo tiene dove
vuole (un file, un bucket, una tabella, il servizio di error tracking del progetto) e per
quanto vuole. Senza `report` l'incidente non si prepara. Se `report` fallisce, o i record non
si leggono, l'incidente si perde e la chiamata risponde comunque: i log sono del progetto. Se il progetto vuole legare
l'incidente a una traccia, lo fa nel suo `report`. Gli esempi scrivono un file JSON per incidente nella cartella `INCIDENTS_DIR`:
`sic fix` prende un file. Sotto i controlli di `sic` (`SIC_DRIVER` presente,
[driver.md](driver.md)) le richieste sono di `sic`, e gli esempi non tengono niente:
così `sic fix`, che rigioca l'incidente, non ne scrive uno nuovo.

### Quali record

Durante una richiesta lo store annota i record che dà al codice: quelli letti per id,
quelli di cui controlla l'esistenza (un riferimento in ingresso, l'utente), quelli che
cambia o cancella, e quelli che una lettura tiene. Una lettura che scorre i candidati
dimentica ciò che ha letto per un candidato che poi scarta: nella riproduzione quel
record non c'è, e il risultato non cambia. L'incidente tiene i record annotati, l'utente
della richiesta e, ripetutamente, i record a cui questi puntano. Questi ultimi servono
quando la lettura l'ha fatta il database: la condizione `item.list.household ==
input.household` su Postgres segue i riferimenti in SQL, sulla memoria li legge record
per record.

Nella lista della spesa, il percorso di una lista tiene l'utente, la sua famiglia, la
lista e i suoi prodotti; le altre famiglie, le loro liste e i loro membri restano fuori.
Se quello ridotto non si riproduce, il progetto può aggiungere altri record a `data` nel
suo `report` (con il formato di `dump`): `sic fix` li scrive tutti.

**Privacy.** Un incidente contiene comunque dati personali: quelli di chi ha fatto la
richiesta e di ciò che ha toccato. Va tenuto dove possono stare i dati del database
(stessi permessi, stessa conservazione): è il `report` del progetto a sceglierlo.

L'incidente di un'operazione che crea record di un'entità `unlinkable` non nomina chi
chiama (`user` è `null`) e non porta record (`data` è vuoto), perché quei record non si
collegano a chi li crea (D40). Resta la richiesta con il suo input, la riga e l'errore:
`sic fix` lo rigioca senza utente e senza dati, e se l'errore dipendeva da quelli non si
riproduce.

Un panic in Rust ora annulla la transazione in corso prima di rispondere: prima restava
aperta (memoria) o appesa (Postgres).

## `sic fix`

```sh
sic fix <progetto> <incidente.json> [--cases N] [--shrink-seconds N]
sic fix <progetto> <incidente.json> --check [--cases N]
```

1. **Riproduce.** I dati diventano record scritti direttamente (`seed` del driver), ognuno
   dopo quelli a cui punta, e la richiesta l'ultimo passo. Gli id dell'incidente
   diventano quelli che il target assegna, nei riferimenti, negli input e
   nell'utente. I passi vanno all'interprete di riferimento e al driver del target,
   costruito dal progetto com'è (lockfile compreso), sulla memoria. L'ultimo passo deve fallire anche lì; se non fallisce, `sic fix` lo dice
   (`NOT REPRODUCED`) ed esce con 2.
2. **Restringe.** I record che non servono a far fallire la richiesta vengono tolti, con
   lo stesso ddmin di `sic verify` ([verify.md](verify.md)). Un riferimento a un record
   tolto punta a un id che non esiste.
3. **Classifica**, dalla risposta dell'interprete e dalla riga dell'errore: `SPEC` se
   anche l'interprete fallisce; `LOGIC` se la riga è di una garanzia o di una `logic`;
   altrimenti `PACK`. Per `LOGIC` dice quale file del lockfile riscrivere, dove trovare il
   brief (`sic lock --brief`) e la riproduzione.
4. **Prova la correzione**, con `--check`, dopo che l'AI ha riscritto il frammento: il
   gate di `sic lock` sui suoi casi più l'incidente, che deve passare senza errori; poi il
   target si ricostruisce da zero e l'incidente si rigioca. Il frammento è bloccato solo
   se entrambi passano (`FIXED`); altrimenti resta una bozza (`NOT FIXED`).

Quello che trova va in `<progetto>/.sic/fix/<incidente>/`:

| File | |
| --- | --- |
| `reproduction.yaml` | la riproduzione ristretta, come esempio della specifica (`given`, `when`); per `SPEC` e `PACK` è il caso da cui parte una persona |
| `incident.json` | l'incidente |
| `fixed` | per `FIXED`, il file del lockfile cambiato |

| Uscita | |
| --- | --- |
| 0 | corretto (`FIXED`, con `--check`): resta da rivedere il diff del lockfile e rilasciare |
| 1 | trovato: un frammento da riscrivere (`LOGIC`, o `NOT FIXED` dopo `--check`), o serve una persona (`SPEC`, `PACK`) |
| 2 | non riprodotto, o il progetto non si costruisce |

`sic fix` non tocca mai la specifica e non rilascia niente: il lockfile corretto è un
diff da rivedere come gli altri.

## La prova

`tests/check_autofix.py` (criterio 8 in [`targets.md`](targets.md#la-verifica)), su una copia della
lista della spesa, per i due target: un programma del progetto fa la produzione, il
servizio con il `report` degli esempi (`INCIDENTS_DIR`), una famiglia con
quattro prodotti e un'altra famiglia con la sua lista, la richiesta del percorso che
fallisce e scrive l'incidente (che deve tenere la prima famiglia e non la seconda), poi
`sic fix`; dove serve, la prova fa la parte dell'AI e riscrive il frammento prima di
`sic fix --check`:

| Caso | Atteso |
| --- | --- |
| il frammento percorre le corsie al contrario | `LOGIC ... broke its guarantee aisles_ascending`; riscritto, `FIXED`, lockfile corretto |
| lo stesso, ma riscritto con lo stesso errore | `NOT FIXED`, il frammento resta una bozza |
| il frammento lancia un'eccezione / va in panic | `LOGIC ... failed`; riscritto, `FIXED` |
| il generatore del pack inserisce un errore nel passo che chiama la `logic` | `PACK`, lockfile invariato |
| il primo caso, col servizio su Postgres (con `SIC_DATABASE_URL`) | gli stessi record nell'incidente, `FIXED` |

In tutti i casi la specifica non cambia e la riproduzione viene scritta.

## Limiti e lavoro aperto

- **Cancellazioni a cascata.** Una cancellazione annota il record cancellato, non quelli
  che la cascata raggiunge sul database (Rust su Postgres lascia la cascata alle chiavi
  esterne): un errore che dipende da loro non si riproduce se il `report` del progetto
  non aggiunge quei record.
- **Errori dopo il commit.** Se una reazione fallisce in modo inatteso dopo il commit,
  i dati dell'incidente sono già quelli dopo la richiesta.
- **Ordine dei record.** I record si scrivono nell'ordine delle entità di `sic verify`:
  un ciclo di riferimenti obbligatori non si riproduce.
- **Cosa non si riproduce.** Un errore che dipende dal database (Postgres che cade, un
  timeout) o da un'integrazione esterna non si riproduce sulla memoria: `sic fix` lo
  dice e non tocca niente.
- **`SPEC` e `PACK`** restano a una persona: la riproduzione è il punto di partenza, non
  la correzione.
