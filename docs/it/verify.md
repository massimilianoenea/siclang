# Il gate di verifica — `sic verify` (bozza)

`sic verify` controlla che ogni target di un progetto faccia quello che dice la
specifica, con gli stessi test per tutti, qualunque sia il linguaggio. Non sa niente del
progetto: tutto quello che prova lo ricava dalla IR.

```bash
uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py verify examples/shopping-list
```

```text
OK   typescript: build and tsc --strict
OK   rust: build
OK   typescript: the spec's examples on memory (8 examples)
OK   typescript: the spec's examples on postgres (8 examples)
OK   rust: the spec's examples on memory (8 examples)
OK   rust: the spec's examples on postgres (8 examples)
OK   typescript/memory: random sessions
OK   typescript/postgres: random sessions
OK   rust/memory: random sessions
OK   rust/postgres: random sessions
3 sessions, seed 0: 949 requests (579 answered with an error, 289 naming the rule), 3796 answers and as many dumps compared, 0 failing
```

Con `SIC_DATABASE_URL` prova anche Postgres, se il manifest lo usa. Le opzioni:
`--target` (uno o più; di default tutti i pack), `--sessions` (3), `--steps` (300
richieste per sessione, dopo i record iniziali), `--seed` (0: stesso seme, stesse
richieste) e `--shrink-seconds` (120, il tempo massimo per ridurre un errore).

## Cosa prova

1. **La build.** Ogni target viene generato in `<progetto>/.sic/verify/<target>`, con
   il suo driver ([`driver.md`](driver.md)) e il codice del progetto, e compilato:
   `tsc --strict` per TypeScript, `cargo build` per Rust. Il compilatore deve essere nel
   `PATH` (Node.js, o un toolchain Rust con `cargo`): se manca, `sic verify` lo dice. Se
   la build non passa mostra gli errori del compilatore, ognuno intero (i primi dodici), e
   la cartella dove rilanciarlo per vederli tutti.
2. **Gli esempi della specifica**, compilati nei test di ogni target (`node --test`,
   `cargo test`), in memoria e su Postgres.
3. **Sessioni casuali**, attraverso il driver. Le stesse richieste vanno a ogni
   target e all'interprete di riferimento. Dopo ogni richiesta si confrontano la
   risposta e tutti i dati (`dump`): è il test differenziale. E su ogni risposta,
   di ogni target e dell'interprete, si controllano le proprietà che vengono dalle
   regole della specifica: è il test basato sulle proprietà.

Gli id sono opachi ([`driver.md`](driver.md)): ogni target numera i suoi record come vuole
(un contatore solo, uno per entità, una sequenza di Postgres che salta i numeri). Per
ogni target il gate tiene una corrispondenza uno a uno, per entità, tra gli id
dell'interprete e i suoi: dopo ogni richiesta abbina i record che i due hanno creato,
per contenuto (riferimenti compresi) e poi per ordine degli id, manda le richieste al
target con i suoi id e confronta risposte e dati con quelli dell'interprete.
`tests/check_ids.py` lo prova con un pack che numera ogni entità per conto suo (passa) e
con lo stesso pack che collega un record a quello sbagliato (non passa).

Una query che restituisce una lettura `all` senza `order_by` dà un insieme
([`syntax.md`](syntax.md)): la sua risposta si confronta senza guardare l'ordine, perché
l'ordine dei record di un target segue i suoi id. Per un'entità `unlinkable` (D40) il
gate controlla anche gli id: quando i record abbinati sono almeno 8, gli id del target
non devono seguire l'ordine in cui i record sono nati, che è quello degli id
dell'interprete. Per caso succederebbe meno di una volta su 40.000. `tests/check_ids.py`
lo prova con un'entità `unlinkable` sulla lista della spesa: con gli id a caso passa, con
lo stesso pack che li dà in ordine non passa.

Il gate non chiede telemetria né un trasporto: come raggiungere il servizio e cosa
osservarne sono scelte del progetto ([`native.md`](native.md),
[`observability.md`](observability.md)), e i driver di `verify` girano senza.

Una risposta d'errore si confronta anche nella regola: il codice e la riga della regola
(`at`, in ogni risposta del driver) devono essere quelli dell'interprete.

Passare dal driver rende il gate indipendente dal linguaggio e dal trasporto: un target
nuovo che implementa `sic-driver@0.1` si verifica con gli stessi test, senza scriverne di
nuovi.

## Le proprietà

Valgono per qualunque richiesta, valida o no:

| Proprietà | Da dove viene |
| --- | --- |
| un'operazione fallisce solo con un errore che dichiara (`errors` nella IR) o con uno del driver (`invalid_input`, `unauthenticated`, `no_such_call`) | i `require`, gli input, i vincoli |
| un errore delle regole dell'operazione nomina la sua regola (`at`) | la IR: ogni regola ha la sua riga |
| nessuna risposta è `internal` | |
| una richiesta fallita e una query non cambiano nessun dato | le transazioni |
| i dati rispettano sempre tipi, vincoli, chiavi `unique` e `invariants`, e puntano solo a record che esistono | le entità |
| uno stato cambia solo con una transizione dichiarata | `states.transitions` |

Le proprietà si controllano anche sull'interprete: se è lui a violarne una, il problema
sta nella semantica o nella specifica, e il gate lo dice così.

## Le richieste

Le genera la IR del progetto:

- **i record iniziali**: qualche record per entità, prima quelli a cui gli altri
  puntano, tutti con valori validi;
- **le operazioni e le query**, con input presi dai tipi e dai vincoli, spinti verso i
  bordi (`min - 1`, `max + 1`, lunghezza massima più uno, maiuscole, spazi) e verso le
  collisioni: pochi testi, presi dagli esempi della specifica, poche email, i record che
  esistono. L'utente della richiesta è spesso uno di quelli a cui portano i record
  dell'input (i membri della famiglia di una lista, l'organizzatore di una
  prenotazione), così i permessi passano abbastanza spesso da arrivare in profondità;
- **richieste rotte**: campi mancanti, in più o del tipo sbagliato, valori appena fuori
  dal tipo (`2.5` per un intero, `2026-02-30`), input che non sono oggetti, righe che non
  sono JSON, record
  che non esistono, utenti e orari malformati. Non sono lasciate al caso: ogni campo di
  ogni operazione e di ogni entità viene a turno tolto e riempito con un valore quasi
  valido, e ogni valore quasi valido di un tipo esce prima che uno si ripeta, così ogni
  sessione li prova tutti;
- **record scritti direttamente**, validi e rotti, **attività pianificate** e **nomi
  che non esistono**.

## Quando qualcosa non va

Il gate riduce la sequenza alla più corta che fallisce ancora allo stesso modo (delta
debugging: toglie pezzi di richieste e riprova su driver nuovi) e la stampa. Se la
sequenza è fatta di record iniziali più una sola richiesta, la stampa anche come esempio
della specifica, con il risultato dell'interprete:

```yaml
example: found by sic verify (seed 0)
given:
  - create: User
    as: user_1
    set: { email: anna@example.com }
  - create: Household
    as: household_2
    set: { name: Home, members: [user_1] }
actor: user_1
now: "2026-01-03T10:00:00.000Z"
when:
  call: CreateShoppingList
  with: { name: Groceries, household: household_2 }
then:
  - count: ShoppingList
    equals: 1
```

Aggiunto alla specifica, diventa un test in ogni target: ogni incidente diventa un
esempio. `sic fix` ([`autofix.md`](autofix.md)) usa la stessa riduzione e la stessa
stampa per gli incidenti di produzione.

## Cosa ha trovato

Alla prima esecuzione, su progetti che passavano già tutti i test della fase 1:

- `CreateShoppingList` può fallire con `not_found` (una famiglia che non esiste), ma la
  IR non lo dichiarava: ora ogni operazione con un input che punta a record lo dichiara,
  anche dentro liste e struct;
- con il secondo progetto di prova, [`examples/meeting-rooms`](https://github.com/massimilianoenea/siclang/tree/main/examples/meeting-rooms),
  il controllo non accettava negli esempi le operazioni del `crud`, `DeleteX` non
  dichiarava `restricted` e i generatori sbagliavano su costrutti che la lista della
  spesa non usa;
- l'operazione `UpdateRoom` del `crud` rimetteva in servizio le sale: un campo assente
  prendeva il suo `default` invece di restare com'era;
- lo schema SQL del Rust creava le tabelle in ordine alfabetico, con le chiavi esterne
  dentro `CREATE TABLE`: su Postgres `Booking` puntava a `Room` prima che esistesse;
- `AddItem` su un articolo già in lista somma le quantità: con una quantità di
  2^53 - 1 il totale usciva dal range degli interi e finiva nei dati, nell'interprete e
  nei due target. Ora `Integer` ha quel range in ogni implementazione, non solo nel
  contratto.

## Quanto vale il gate

Per misurarlo si rompono a mano i runtime, i generatori e l'interprete di riferimento, un
pezzo alla volta, e si guarda se il gate se ne accorge. Su 20 alterazioni (interi con
la virgola accettati, orari con l'ora 24 o il minuto 60, campi obbligatori lasciati
vuoti, codici d'errore sbagliati, corpi vuoti, stati inesistenti nei seed, confronti tra
testi senza maiuscole, valori mancanti negli ordinamenti, id con la virgola
nell'interprete) `sic verify examples/meeting-rooms --sessions 2` ne nota 18. Le altre
2 non cambiano il comportamento: lo stesso valore lo rifiuta un controllo successivo.
Lo stesso per la fase 3: una transizione segnalata alla riga dell'entità invece che alla
sua, in TypeScript, la nota il confronto delle regole (ridotta a 21 richieste).

## Limiti

- Gli errori inattesi non escono dalle sessioni casuali (nessuna risposta è `internal`): li
  prova `tests/check_telemetry.py`, iniettandone uno in ogni target.
- Le logiche libere (`logic`) non si chiamano da fuori: le prova il gate di `sic lock`.
- Le integrazioni nell'interprete falliscono sempre, e così i driver dei target,
  che non le collegano: il gate prova solo il ripiego (`on_failure`).
- La riduzione riavvia i driver a ogni tentativo: con Postgres può richiedere un minuto.
