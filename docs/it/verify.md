# Il gate di verifica — `sic verify` (bozza)

`sic verify` è il gate che controlla che il backend di un progetto faccia quello che dice la
specifica. Esegue tutto il gate in un solo comando: prima quello che non ha bisogno del
backend (`sic check`, gli esempi sull'interprete di riferimento, i mutanti che nessuna fase
coglie), poi il backend; si ferma alla prima fase che fallisce. Questa pagina elenca cosa esegue, cosa controlla su ogni risposta, come segnala
un fallimento e cosa non sa fare. La leggono quelli che scrivono un backend e quelli che
vogliono sapere cosa vuol dire «verificato».

Il backend è codice del progetto, in qualunque linguaggio ([`native.md`](native.md)). `sic`
non lo legge mai: gli parla attraverso i driver che il manifest dichiara
([`driver.md`](driver.md)). Manda ai driver e all'interprete di riferimento le stesse
richieste e confronta risposte e dati. Non sa niente del progetto: ricava tutto dalla IR.

```bash
uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python --with gherkin-official python tools/sic.py verify examples/shopping-list
```

```text
OK   sic check: 41 declarations, 0 warnings
OK   the spec's examples on the interpreter (15 examples)
WARN mutants: 4 of 86 survive, each a rule the gate cannot tell apart from this change: give it an example on its edge, or leave it if no request can see it
     spec/households.md:59  InviteMember: unknown_user checked after already_member
     spec/lists.md:130  AddItem: the step emit dropped
     spec/ordering.md:79  ShoppingRoute: order by `item.name` descending
     spec/ordering.md:30  LocateNewItem: the step update dropped
OK   build: npm ci --prefix native/typescript --no-audit --no-fund
OK   memory: the spec's examples (15 examples)
OK   memory: logic OrderForShopping: 40 cases meet its guarantees
OK   memory: the language's semantics (262 cases)
OK   memory: random sessions
OK   sqlite: the spec's examples (15 examples)
OK   sqlite: logic OrderForShopping: 40 cases meet its guarantees
OK   sqlite: the language's semantics (262 cases)
OK   sqlite: random sessions
3 sessions, seed 0: 1906 requests (998 answered with an error, 484 naming the rule), 1906 answers and as many dumps compared, 0 failing
```

| Opzione | Cosa | Default |
| --- | --- | --- |
| `--driver` | uno o più driver da controllare | tutti i driver del manifest |
| `--cases` | casi per ogni `logic` | 40 |
| `--sessions` | sessioni casuali | 3 |
| `--steps` | richieste per sessione, dopo i record iniziali | 300 |
| `--seed` | stesso seme, stesse richieste | 0 |
| `--shrink-seconds` | tempo massimo per ridurre un errore | 120 |
| `--mutants` | misura invece il gate sulla specifica ([Quanto vale il gate](#quanto-vale-il-gate)) | |
| `--jobs` | con `--mutants`, processi insieme | uno per CPU |

Un progetto senza `backend:` nel manifest si ferma dopo le fasi che non hanno bisogno del
backend, con codice d'uscita 2. Il codice d'uscita è 1 se qualcosa è fallito.

## Cosa prova

```mermaid
flowchart LR
    B["build<br/>(una volta)"] --> E
    subgraph D ["per ogni driver, su uno store suo"]
        direction LR
        E["1. gli esempi<br/>della specifica"] --> L["2. i casi<br/>della logica"]
        L --> M["3. la semantica<br/>del linguaggio"]
        M --> R["4. sessioni<br/>casuali"]
    end
```

**La build.** Se il manifest ne dichiara una, `sic` scrive la IR (`<progetto>/.sic/ir.json`,
passata come `SIC_IR`) e lancia la build una volta, nella cartella del progetto. Se
fallisce, `sic verify` mostra la fine del suo output e si ferma.

Poi, per ogni driver, su uno store suo:

1. **Gli esempi della specifica.** Ogni esempio gira su un driver nuovo. I record di `given`
   diventano richieste `seed`, poi viene la `call`, lo `schedule` o la `logic` di `when`.
   Ogni risposta e, dopo ogni richiesta, tutti i dati (`dump`) devono essere quelli
   dell'interprete. Il `then` dell'esempio si controlla sull'interprete, quindi il backend
   deve finire nello stesso stato. Nessuno traduce gli esempi in test del backend.
2. **I casi della logica.** Per ogni `logic`, `sic` ricava casi dalla IR (record e input che
   rispettano `requires` e i vincoli, liste lunghe, testi in maiuscolo e minuscolo) e li
   manda con la richiesta `logic` del driver. Ogni risposta deve rispettare ogni garanzia.
   Un fallimento stampa il caso e, quando le garanzie ammettono un solo risultato, quel
   risultato.
3. **La semantica del linguaggio.** Un elenco fisso di richieste costruite dalla IR sulle
   regole di [`runtime.md`](runtime.md), su un driver nuovo, ognuna confrontata con
   l'interprete come ogni altra richiesta. È deterministica. Fissa quello che un runtime
   scritto a mano sbaglia più facilmente, e di poco:
   - lo spazio bianco tolto da `trim`, le lunghezze in code point, il confronto e l'ordine
     dei testi senza maiuscole;
   - i timestamp accettati e rifiutati;
   - i bordi di `Integer` e `Duration`;
   - gli id scritti come float interi (`3.0`);
   - l'ordine dei controlli (richieste sbagliate in due modi insieme).

   Dopo un caso i cui dati differiscono la fase si ferma, perché i successivi
   confronterebbero dati diversi. Stampa `OK   <driver>: the language's semantics (N cases)`.
4. **Sessioni casuali.** Le stesse richieste casuali vanno al driver e all'interprete, mirate
   ai bordi della specifica ([le richieste](#le-richieste)). Dopo ogni richiesta si
   confrontano la risposta e tutti i dati: è il test differenziale. Su ogni risposta, del
   backend e dell'interprete, si controllano le proprietà che vengono dalle regole della
   specifica: è il test basato sulle proprietà. Ogni tanto alcune chiamate vanno insieme
   (`together`), e risposte e dati devono essere quelli di un loro ordine seriale.

Una riga per driver e fase, poi un riepilogo delle sessioni. Una fase che fallisce stampa
ciò che differisce nel modo più breve che permetta ancora di agire: di un record, solo i
campi diversi (`Loan#9.returned_at: the interpreter null, it absent`); i fallimenti con la
stessa causa, tolti id e righe, una volta sola, seguiti dagli esempi o dai casi che la
condividono; al massimo tre cause, poi quante altre.

**Id.** Gli id sono opachi ([`driver.md`](driver.md)): ogni backend numera i suoi record
come vuole. Per ogni driver il gate tiene una corrispondenza uno a uno, per entità, tra gli
id dell'interprete e quelli del backend. Dopo ogni richiesta abbina i record che i due hanno
creato, per contenuto (riferimenti compresi) e poi per ordine degli id, manda al backend i
suoi id e confronta risposte e dati. `tests/check_ids.py` lo prova con un backend che numera
i record in un altro modo (passa) e con uno che collega un record a quello sbagliato (non
passa).

**Ordine.** Una query che restituisce una lettura `all` senza `order_by` dà un insieme
([`syntax.md`](syntax.md)): la risposta si confronta senza guardare l'ordine. Per
un'entità `unlinkable` (D40) il gate controlla anche gli id: con almeno 8 record abbinati,
gli id del backend non devono seguire l'ordine in cui i record sono nati. Per caso
succederebbe meno di una volta su 40.000.

**Errori.** Una risposta d'errore si confronta anche sulla regola: codice e riga (`at`)
devono essere quelli dell'interprete ([`runtime.md`](runtime.md#gli-errori-e-la-loro-riga)).
Tranne sulle richieste proprie del gate (D58): una richiesta sbagliata prima di arrivare
alla logica dell'applicazione (la riga della richiesta, l'orario, un utente che non è uno
`User`, un nome sconosciuto, i valori e lo stato di un `seed`) deve fallire, con un errore
qualsiasi, perché nessun utente dell'applicazione può mandarla. La transazione di un `seed`
(i vincoli dei campi, le chiavi e le invarianti) si confronta come ogni altra.

**Cosa il gate non chiede.** Non chiede né un trasporto né un login: come raggiungere il
backend e chi è l'utente sono scelte del progetto. Passare dal driver rende il gate
indipendente dal linguaggio: un backend in qualunque linguaggio che implementa
`sic-driver@0.1` si verifica con gli stessi test.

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

Le proprietà si controllano anche sull'interprete. Se è lui a violarne una, il problema sta
nella semantica o nella specifica, e il gate lo dice una volta sola, per tutti i driver.

## Le richieste

Le genera la IR del progetto:

- **i record iniziali**: qualcuno per entità, prima quelli a cui gli altri puntano, tutti
  validi;
- **operazioni e query**, con input presi dai tipi e dai vincoli, spinti verso i bordi
  (`min - 1`, `max + 1`, lunghezza massima più uno, maiuscole, spazi) e verso le collisioni
  (pochi testi, presi dagli esempi; poche email; i record che esistono). L'utente della
  richiesta è spesso uno di quelli a cui portano i record dell'input (i membri della
  famiglia di una lista, l'organizzatore di una prenotazione), così i permessi passano
  abbastanza spesso da arrivare in profondità. Alcune chiamate valide di ogni operazione
  vengono rimandate subito dopo senza utente, così ogni permesso si vede rifiutare;
- **richieste rotte**: campi mancanti, in più o del tipo sbagliato, valori appena fuori dal
  tipo (`2.5` per un intero, `2026-02-30`), input che non sono oggetti, righe che non sono
  JSON, record che non esistono, utenti e orari malformati. Non sono lasciate al caso: ogni
  campo di ogni operazione e di ogni entità viene a turno tolto e riempito con un valore
  quasi valido, e ogni valore quasi valido di un tipo esce prima che uno si ripeta, così
  ogni sessione li prova tutti;
- **record scritti direttamente** (validi e rotti), **attività pianificate**, **nomi che non
  esistono** e **chiamate insieme**;
- **dati sui bordi della specifica**, letti dalle espressioni, dai tipi e dai vincoli della
  IR ([`tools/sic_edges.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_edges.py)):
  - un `Timestamp` confrontato con `now` o con `now ± intervallo` (`item.bought_at < now -
    days(7)`): una richiesta gira esattamente sul bordo per un record, o 1 ms prima o dopo,
    dopo aver scritto un record sul bordo se non ce n'è;
  - due orari sono spesso a un intervallo costante di distanza, o 1 ms in più o in meno;
  - gli operandi `Integer` di un `+` o di un `-` prendono spesso ±(2^53 - 1), così un
    risultato fuori intervallo viene scritto;
  - un campo o un input `case: insensitive` prende spesso un'altra grafia di un testo già
    nei dati, prima sotto lo stesso genitore;
  - i campi su cui ordinano un `order_by` o le garanzie di una logica prendono spesso un
    valore che un record ha già, così decide lo spareggio;
  - un input confrontato con un campo (`room.price_per_hour <= input.max_price`) prende
    spesso un valore di quel campo nei dati;
  - due input confrontati tra loro, magari a un intervallo di distanza (`input.ends_at >
    input.starts_at`, `input.ends_at <= input.starts_at + hours(8)`), e un input confrontato
    con una costante (`input.by > minutes(0)`): una chiamata valida viene spesso rimandata
    subito dopo con loro esattamente sul bordo, o 1 (1 ms) più in qua o più in là. Anche la
    chiamata com'era estratta viene eseguita, così i controlli dopo il bordo si raggiungono
    ancora;
  - ogni tanto gli id si scrivono come float interi.

## Quando qualcosa non va

Il gate riduce la sequenza alla più corta che fallisce ancora allo stesso modo (delta
debugging: toglie pezzi di richieste e riprova su driver nuovi) e la stampa. Le richieste
nominano i record con il loro id, e gli id seguono l'ordine in cui i record sono creati:
quando si toglie una richiesta che creava record, quelle che restano vengono spostate sui
record che crea la loro esecuzione, così un record che all'errore non serve non resta solo
per tenere un id. Se la sequenza è fatta di record iniziali più una sola richiesta, la
stampa anche come esempio della specifica, con il risultato dell'interprete:

```gherkin
Feature: found by sic verify

  Scenario: found by sic verify (seed 0)
    Given this User exists:
      | as     | email            |
      | user_1 | anna@example.com |
    And this Household exists:
      | as          | name | members  |
      | household_2 | Home | [user_1] |
    And I am user_1
    And it is 2026-01-03T10:00:00.000Z
    When I call CreateShoppingList with { name: Groceries, household: household_2 }
    Then there is 1 ShoppingList
```

Aggiunto alla specifica, diventa un esempio che ogni esecuzione controlla: ogni incidente
diventa un esempio. `sic fix` ([`autofix.md`](autofix.md)) usa la stessa riduzione e la
stessa stampa per gli incidenti di produzione.

## Cosa ha trovato

Alle prime esecuzioni ha trovato lacune nella specifica e nella IR: errori che
un'operazione poteva dare senza dichiararli, un `Integer` che andava in overflow in una
somma, dettagli del `crud`. Sui backend scritti a mano (6 dicembre 2026) ha trovato tutti i
difetti di una prima versione, tutti bordi del protocollo e del modello degli errori: quale
riga porta un errore d'input, l'ordine dei controlli, la forma di un'email, id fuori
intervallo. [`runtime.md`](runtime.md) ora li fissa.

## Quanto vale il gate

`sic verify --mutants` lo misura sulla specifica del progetto, senza backend:

```bash
uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python --with gherkin-official python tools/sic.py verify examples/meeting-rooms --mutants
```

```text
139 mutants of the specification; each phase of the gate runs on each, 3 sessions of 300 steps, seed 0
  the spec's examples        catch 59/139 (42%)
  the language's semantics   catch 58/139 (42%)
  random sessions            catch 110/139 (79%)
  the gate                   catches 133/139 (96%)
  by operator: bound 14/14, invariant 2/2, edge 14/15, number 4/6, transition 2/2, unique 1/1, flip 31/31, allow 15/15, drop 20/20, error 8/8, line 9/9, move 3/4, order 10/12

6 mutant(s) no phase catches: a rule the gate cannot tell apart from this change. Give it an example on its edge, or it is equivalent (no request can see it):
  spec/bookings.md:38  `booking.ends_at <= booking.starts_at + hours(8)` with 9 for 8
  ...
```

Un mutante è la specifica con un piccolo cambiamento, fatto sull'IR da operatori fissi:

| Operatore | Il cambiamento |
| --- | --- |
| `edge` | un confronto dall'altra parte del bordo: `<` al posto di `<=`, `>=` al posto di `>` |
| `flip` | `==` al posto di `!=`, `&&` al posto di `\|\|`, e viceversa |
| `number` | un `Integer` scritto in un'espressione, uno in più |
| `drop` | un passo `require`, `update`, `delete`, `apply` o `emit` tolto |
| `move` | un `require` controllato dopo quello che lo segue |
| `error` | un `require` che risponde un altro errore della stessa operazione |
| `line` | un errore che indica la riga sotto la sua |
| `allow` | un permesso allargato: chiunque abbia fatto l'accesso al posto di una regola, chiunque al posto di `authenticated` |
| `bound` | un vincolo allargato di uno (`min`, `max`, `length`) o tolto (`trim`, `case`), in tutti i punti in cui sta |
| `order` | una chiave di `order_by` rovesciata, l'ultimo spareggio tolto |
| `unique`, `invariant` | una chiave o un invariante tolti |
| `transition` | una transizione che non parte più da uno dei suoi stati |

Ogni mutante sta dietro il contratto del driver al posto di un backend, mentre l'oracolo
tiene la specifica com'è scritta; ogni fase di `sic verify` gira su ogni mutante per conto
suo. La stessa specifica, lo stesso seme, le stesse sessioni e gli stessi passi danno lo
stesso rapporto. `--jobs` dice quanti processi girano insieme (di default uno per CPU);
`--sessions`, `--steps` e `--seed` sono quelli di `sic verify`.

Un mutante che nessuna fase prende è una regola che il gate non distingue da una appena
diversa. O le serve un esempio sul suo bordo (esattamente al limite, due record che si
toccano), o il cambiamento è equivalente: nessuna richiesta lo può vedere (un controllo che
può fallire solo dopo che ne è già fallito un altro, un ordine che poi una `logic` decide da
sola). Il backend del progetto non viene mai letto né eseguito: il numero dipende dalla
specifica e dal gate, non dal linguaggio in cui è scritto il backend. Per mutare il codice
del backend, strumenti affermati (mutmut, Stryker, PIT...) possono usare `sic verify` come
comando di test.

Sui due esempi (7 dicembre 2026, seme 0):

| | Mutanti | Gate di default (3 sessioni) | 20 sessioni | Rimasti a 20 sessioni |
| --- | --- | --- | --- | --- |
| lista della spesa | 86 | 82 (95%) | 82 (95%) | 4, tutti equivalenti |
| sale riunioni | 139 | 133 (96%) | 138 (99%) | 1, uno spareggio di `RoomBookings` che i dati casuali raggiungono di rado |

Gli esempi e i casi della semantica ne prendono circa il 40% ciascuno; il grosso lo fanno le
sessioni casuali. Un seme è un'estrazione: sui semi da 0 a 4 il gate di default prende in
media 78 degli 86 mutanti della lista della spesa (390 esecuzioni su 415) e 133 dei 139 delle
sale riunioni (665 su 690). Le chiamate senza utente e quelle con gli input sul bordo dei
loro confronti (vedi le richieste) l'hanno alzato da 386 e 653: ogni permesso allargato ora
è preso con ogni seme. La prima misura ha trovato quattro buchi veri nella specifica delle sale
riunioni (due prenotazioni che si toccano, un'estensione a otto ore esatte, lo spareggio
dell'agenda e il suo inizio): ora ognuno ha un esempio. I quattro della lista della spesa sono
equivalenti: un utente sconosciuto non può essere già membro, quindi l'ordine di quei due
controlli non si vede; la posizione di un nuovo articolo viene da un'integrazione, che nel
gate fallisce sempre (vedi i limiti), quindi togliere il suo evento o il suo aggiornamento
non cambia niente che il gate possa vedere; e `ShoppingRoute` ordina articoli che poi la sua
`logic` mette in ordine da sola.

`tests/check_edges.py` aggiunge 20 backend, ognuno l'interprete reso sbagliato in un modo nel
runtime invece che nella specifica (il trim, la lunghezza e l'ordine dei testi di
JavaScript, i timestamp di `Date.parse`, una somma di `Integer` senza il controllo
dell'intervallo, il permesso controllato prima dell'input...): ognuno deve fallire il
`sic verify` di default.

## Limiti

- Gli errori inattesi non escono dalle sessioni casuali (nessuna risposta è `internal`), e il
  gate non può iniettarne uno nel codice del progetto. `tests/check_autofix.py` rompe apposta
  i backend degli esempi e segue l'incidente fino a `sic fix`.
- Le integrazioni falliscono sempre nell'interprete e nei driver, che non le collegano: il
  gate prova solo il ripiego (`on_failure`). Il collegamento lo provano i test del progetto.
- Il gate verifica gli store su cui girano i driver: uno store usato in produzione dovrebbe
  avere il suo driver nel manifest. Quello che i driver non fanno girare (trasporto, login,
  scheduler, avvio) lo provano i test del progetto e, per il trasporto, il gate delle
  schermate ([`screens.md`](screens.md)).
- `together` controlla piccoli gruppi di chiamate cercando un ordine seriale. Non è un test
  di carico.
- Una regola che i dati casuali raggiungono di rado e che i bordi non nominano (una
  combinazione rara di stati, un valore a cui nessun vincolo o confronto punta) chiede un
  esempio.
