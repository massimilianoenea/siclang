# Il gate di verifica — `sic verify` (bozza)

`sic verify` è il gate che controlla che il backend di un progetto faccia quello che dice
la specifica. Questa pagina elenca cosa esegue, cosa controlla su ogni risposta, come
segnala un fallimento e quanto ci si può fidare del gate. La leggono quelli che scrivono
un backend e quelli che vogliono sapere cosa vuol dire «verificato».

Il backend è codice del progetto, in qualunque linguaggio ([`native.md`](native.md)); `sic`
non lo legge mai. Gli parla solo attraverso i driver che il manifest dichiara
([`driver.md`](driver.md)). Manda ai driver e all'interprete di riferimento le stesse
richieste, e confronta le risposte e i dati. Non sa niente del progetto: tutto quello che
prova lo ricava dalla IR.

```bash
uv run --no-project --with ruamel.yaml --with jsonschema --with cel-python python tools/sic.py verify examples/shopping-list
```

```text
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

Le opzioni: `--driver` (uno o più; di default tutti i driver del manifest), `--cases`
(40: i casi di ogni `logic`), `--sessions` (3), `--steps` (300 richieste per sessione,
dopo i record iniziali), `--seed` (0: stesso seme, stesse richieste) e
`--shrink-seconds` (120, il tempo massimo per ridurre un errore). Un progetto senza
`backend:` nel manifest non ha niente da verificare: `sic test` gira i suoi esempi
sull'interprete.

## Cosa prova

1. **La build.** Se il manifest ne dichiara una, `sic` scrive la IR
   (`<progetto>/.sic/ir.json`, passata come `SIC_IR`) e lancia la build una volta, nella
   cartella del progetto. Se fallisce, `sic verify` mostra la fine del suo output e si
   ferma.
2. Per ogni driver, su uno store tutto suo:
   1. **Gli esempi della specifica.** `sic` gira ogni esempio da sé, ognuno su un driver
      nuovo: i record di `given` diventano richieste `seed`, poi la `call`, lo
      `schedule` o la `logic` di `when`. Ogni risposta e, dopo ogni richiesta, tutti i
      dati (`dump`) devono essere quelli dell'interprete: il `then` dell'esempio si
      controlla sull'interprete, e il backend deve finire nello stesso stato. Nessuno
      traduce gli esempi nei test del backend.
   2. **I casi della logica.** Per ogni `logic`, `sic` ricava casi dalla IR (record e
      input che rispettano `requires` e i vincoli, liste lunghe, testi in maiuscolo e
      minuscolo) e li manda con la richiesta `logic` del driver: ogni risposta deve
      rispettare ogni garanzia. Un fallimento stampa il caso e, quando le garanzie
      ammettono un solo risultato, quel risultato.
   3. **La semantica del linguaggio.** Un elenco fisso di richieste che `sic` costruisce
      dalla IR sulle regole di [`runtime.md`](runtime.md), su un driver nuovo, ognuna
      confrontata con l'interprete come ogni altra richiesta (la risposta con il suo
      `at`, poi tutti i dati). È deterministica: la stessa IR dà le stesse richieste.
      Fissa quello che un runtime scritto a mano sbaglia più facilmente, e di poco:
      - lo spazio bianco che toglie `trim` (lo `str.strip()` di Python: `U+001C`–`U+001F`
        e `U+0085` sono spazio bianco, `U+FEFF` e `U+200B` no);
      - le lunghezze in code point;
      - il confronto senza distinguere le maiuscole, come lo fa l'interprete (il suo
        minuscolo: `ß` non è `SS`, una `Σ` finale, `İ`);
      - l'ordine dei testi per code point (e per il loro minuscolo quando le maiuscole
        non contano, con i valori mancanti e le parità sulle prime chiavi);
      - i timestamp accettati (da 0 a 3 cifre di frazione, `Z`) e rifiutati (un offset,
        quattro cifre, il minuscolo, il 29 febbraio di un anno non bisestile, l'ora 24,
        il secondo 60, l'anno 0);
      - i bordi di `Integer` e `Duration` (±(2^53 - 1) accettato, uno in più rifiutato,
        `5.0` vale `5`, una somma fuori intervallo, un intervallo che esce dagli anni da
        1 a 9999);
      - gli id scritti come float interi (`3.0`, negli input, nei campi e nell'utente);
      - l'ordine dei controlli (richieste sbagliate in due modi insieme).

      Dopo un caso i cui dati differiscono la fase si ferma, perché i successivi
      confronterebbero dati diversi. Stampa `OK   <driver>: the language's semantics (N cases)`.
   4. **Sessioni casuali.** Le stesse richieste casuali vanno al driver e
      all'interprete, mirate ai bordi della specifica ([le richieste](#le-richieste)).
      Dopo ogni richiesta si confrontano la risposta e tutti i dati: è il test
      differenziale. Su ogni risposta, del backend e dell'interprete, si controllano le
      proprietà che vengono dalle regole della specifica: è il test basato sulle
      proprietà. Ogni tanto alcune chiamate vanno insieme (`together`), e
      le risposte e i dati devono essere quelli di un loro ordine seriale.
3. Una riga per driver e fase, e un riepilogo delle sessioni. Il codice d'uscita è 1 se
   qualcosa è fallito.

Gli id sono opachi ([`driver.md`](driver.md)): ogni backend numera i suoi record come
vuole (un contatore solo, uno per entità, a caso, testi). Per ogni driver il gate tiene
una corrispondenza uno a uno, per entità, tra gli id dell'interprete e quelli del
backend: dopo ogni richiesta abbina i record che i due hanno creato, per contenuto
(riferimenti compresi) e poi per ordine degli id, manda le richieste al backend con i
suoi id e confronta risposte e dati con quelli dell'interprete. `tests/check_ids.py` lo
prova con un backend che numera i suoi record in un altro modo (passa) e con uno che
collega un record a quello sbagliato (non passa).

Una query che restituisce una lettura `all` senza `order_by` dà un insieme
([`syntax.md`](syntax.md)): la sua risposta si confronta senza guardare l'ordine. Per
un'entità `unlinkable` (D40) il gate controlla anche gli id: quando i record abbinati
sono almeno 8, gli id del backend non devono seguire l'ordine in cui i record sono nati,
che è l'ordine degli id dell'interprete. Per caso succederebbe meno di una volta su
40.000.

Una risposta d'errore si confronta anche nella regola: il codice e la riga della regola
(`at`) devono essere quelli dell'interprete
([`runtime.md`](runtime.md#gli-errori-e-la-loro-riga)).

Il gate non chiede né un trasporto né un login: come raggiungere il backend e chi è
l'utente sono scelte del progetto, e i driver girano senza. Passare dal driver rende il
gate indipendente dal linguaggio: un backend in qualunque linguaggio che implementa
`sic-driver@0.1` si verifica con gli stessi test, senza scriverne di nuovi.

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
sta nella semantica o nella specifica, e il gate lo dice una volta sola, per tutti i
driver.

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
  sono JSON, record che non esistono, utenti e orari malformati. Non sono lasciate al
  caso: ogni campo di ogni operazione e di ogni entità viene a turno tolto e riempito con
  un valore quasi valido, e ogni valore quasi valido di un tipo esce prima che uno si
  ripeta, così ogni sessione li prova tutti;
- **record scritti direttamente**, validi e rotti, **attività pianificate**, **nomi che
  non esistono** e **chiamate insieme**;
- **dati sui bordi della specifica**, letti dalle espressioni, dai tipi e dai vincoli
  della IR ([`tools/sic_edges.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_edges.py)):
  per un `Timestamp` confrontato con `now` o con `now ± intervallo` (`item.bought_at <
  now - days(7)`), una richiesta gira esattamente all'istante sul bordo per un record, o
  1 ms prima o dopo, dopo aver scritto prima un record sul bordo quando non ce n'è; due
  orari sono spesso a un intervallo costante di distanza, o 1 ms in più o in meno; gli
  operandi `Integer` di un `+` o di un `-` prendono spesso ±(2^53 - 1), così che un
  risultato fuori intervallo venga scritto; un campo o un input `case: insensitive`
  prende spesso un'altra grafia di un testo già nei dati, prima sotto lo stesso
  genitore; i campi su cui ordinano un `order_by` o le garanzie di una logica prendono
  spesso un valore che un record ha già, così che decida lo spareggio; un input
  confrontato con un campo (`room.price_per_hour <= input.max_price`) prende spesso un
  valore di quel campo nei dati; ogni tanto gli id si scrivono come float interi.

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

Aggiunto alla specifica, diventa un esempio che ogni esecuzione controlla: ogni
incidente diventa un esempio. `sic fix` ([`autofix.md`](autofix.md)) usa la stessa
riduzione e la stessa stampa per gli incidenti di produzione.

## Cosa ha trovato

Alle prime esecuzioni, quando i backend erano ancora generati dai pack:

- `CreateShoppingList` può fallire con `not_found` (una famiglia che non esiste), ma la
  IR non lo dichiarava: ora ogni operazione con un input che punta a record lo dichiara,
  anche dentro liste e struct;
- con il secondo progetto di prova, [`examples/meeting-rooms`](https://github.com/massimilianoenea/siclang/tree/main/examples/meeting-rooms),
  il controllo non accettava negli esempi le operazioni del `crud` e `DeleteX` non
  dichiarava `restricted`;
- l'operazione `UpdateRoom` del `crud` rimetteva in servizio le sale: un campo assente
  prendeva il suo `default` invece di restare com'era;
- `AddItem` su un articolo già in lista somma le quantità: con una quantità di
  2^53 - 1 il totale usciva dal range degli interi e finiva nei dati. Ora `Integer` ha
  quel range ovunque, controllato in scrittura.

Sui backend scritti a mano (6 dicembre 2026), i difetti di una prima versione erano
tutti bordi del protocollo e del modello degli errori (quale riga porta un errore
d'input, l'ordine dei controlli fuori dalle chiamate, la forma di un'email, id fuori
range): `sic verify` li ha trovati tutti, e [`runtime.md`](runtime.md) ora li fissa.

## Quanto vale il gate

`tests/check_edges.py` prova i bordi e la fase della semantica: 20 backend, ognuno
l'interprete reso sbagliato in un modo su uno dei due esempi (un confronto con `now`
sbagliato di uno sul suo bordo nel `where` di un'attività pianificata e in un `require`,
una somma di `Integer` senza il controllo dell'intervallo, testi senza maiuscole
distinti in un'unione, in una chiave `unique` e in un ordine, uno spareggio rovesciato o
tolto, il trim, la lunghezza e l'ordine dei testi di JavaScript, i timestamp di
`Date.parse`, ogni input controllato intero a turno, il permesso prima dell'input), e
ognuno deve fallire il `sic verify` **di default** (3 sessioni da 300 richieste, seme
0). I confronti con `now` li possono trovare solo le sessioni casuali; gli altri
falliscono almeno nella fase della semantica.

Prima, un backend scritto a mano per la lista della spesa è stato rotto apposta,
un pezzo alla volta, con 64 alterazioni (permessi, vincoli, codici d'errore, testi
confrontati senza maiuscole, numeri, ordinamento e pagine, valori mancanti, transazioni, reazioni e
attività pianificate, effetti collaterali, righe degli errori), e si è guardato se il
gate se ne accorgeva. Quella prova è stata fatta su una versione precedente del gate,
prima che girasse gli esempi da sé e prima dei dati ai confini:

| Cosa girava | Prese |
| --- | --- |
| gli esempi da soli | 20 su 64 |
| le sessioni casuali, di default | 53 su 64, e tutte le 17 alterazioni di permessi e controlli |
| esempi e sessioni | 56 su 64 |
| più 20 sessioni su tre semi, e i casi della logica | 61 su 64 |
| più 20 sessioni da 1.000 richieste su altri cinque semi | 63 su 64 |

Quello che le sessioni di default non hanno visto chiedeva dati che il caso fa di rado:
una quantità vicina a 2^53 su un articolo che esiste, due nomi che differiscono solo per
le maiuscole nella stessa lista, due articoli nella stessa corsia pari. L'unica
alterazione che niente ha preso, in circa 100.000 richieste, era `<=` al posto di `<`
nella condizione di tempo di un'attività pianificata: la mostra solo un `bought_at`
esattamente sette giorni prima di `now`. Sono i casi a cui ora mirano i bordi e la fase
della semantica: quell'alterazione e le altre simili sono in `tests/check_edges.py`,
prese dal gate di default.
Righe e rami di quel backend eseguiti dal gate di default: circa 95% e 88%.

## Limiti

- Gli errori inattesi non escono dalle sessioni casuali (nessuna risposta è `internal`),
  e il gate non può iniettarne uno nel codice del progetto: `tests/check_autofix.py`
  rompe apposta i backend degli esempi e segue l'incidente fino a `sic fix`.
- Le integrazioni falliscono sempre nell'interprete e nei driver, che non le collegano:
  il gate prova solo il ripiego (`on_failure`). Il collegamento del progetto lo provano
  i test del progetto.
- Il gate verifica gli store su cui girano i driver: uno store usato in produzione
  dovrebbe avere il suo driver nel manifest. Quello che i driver non fanno girare (il
  trasporto, il login, lo scheduler, l'avvio) lo provano i test del progetto e, per il
  trasporto, il gate delle schermate ([`screens.md`](screens.md)).
- `together` controlla piccoli gruppi di chiamate cercando un ordine seriale; non è un
  test di carico dell'isolamento dello store sotto il traffico di produzione.
- Una regola che i dati casuali raggiungono di rado e che i bordi non nominano (una
  combinazione rara di stati, un valore a cui nessun vincolo o confronto punta) chiede
  un esempio della specifica.
