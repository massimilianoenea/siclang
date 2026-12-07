# Il gate di verifica — `sic verify` (bozza)

`sic verify` è il gate che controlla che il backend di un progetto faccia quello che dice la
specifica. Questa pagina elenca cosa esegue, cosa controlla su ogni risposta, come segnala
un fallimento e cosa non sa fare. La leggono quelli che scrivono un backend e quelli che
vogliono sapere cosa vuol dire «verificato».

Il backend è codice del progetto, in qualunque linguaggio ([`native.md`](native.md)). `sic`
non lo legge mai: gli parla attraverso i driver che il manifest dichiara
([`driver.md`](driver.md)). Manda ai driver e all'interprete di riferimento le stesse
richieste e confronta risposte e dati. Non sa niente del progetto: ricava tutto dalla IR.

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

| Opzione | Cosa | Default |
| --- | --- | --- |
| `--driver` | uno o più driver da controllare | tutti i driver del manifest |
| `--cases` | casi per ogni `logic` | 40 |
| `--sessions` | sessioni casuali | 3 |
| `--steps` | richieste per sessione, dopo i record iniziali | 300 |
| `--seed` | stesso seme, stesse richieste | 0 |
| `--shrink-seconds` | tempo massimo per ridurre un errore | 120 |

Un progetto senza `backend:` nel manifest non ha niente da verificare: `sic test` esegue i
suoi esempi sull'interprete. Il codice d'uscita è 1 se qualcosa è fallito.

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

Una riga per driver e fase, poi un riepilogo delle sessioni.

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
  abbastanza spesso da arrivare in profondità;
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
  - ogni tanto gli id si scrivono come float interi.

## Quando qualcosa non va

Il gate riduce la sequenza alla più corta che fallisce ancora allo stesso modo (delta
debugging: toglie pezzi di richieste e riprova su driver nuovi) e la stampa. Le richieste
nominano i record con il loro id, e gli id seguono l'ordine in cui i record sono creati:
quando si toglie una richiesta che creava record, quelle che restano vengono spostate sui
record che crea la loro esecuzione, così un record che all'errore non serve non resta solo
per tenere un id. Se la sequenza è fatta di record iniziali più una sola richiesta, la
stampa anche come esempio della specifica, con il risultato dell'interprete:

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

`tests/check_edges.py` costruisce 20 backend, ognuno l'interprete reso sbagliato in un modo
su uno dei due esempi: un confronto con `now` sbagliato di uno sul suo bordo, una somma di
`Integer` senza il controllo dell'intervallo, testi che differiscono per le maiuscole
trattati come diversi, una chiave `unique` e un ordine, uno spareggio rovesciato o tolto, il
trim, la lunghezza e l'ordine dei testi di JavaScript, i timestamp di `Date.parse`, il
permesso controllato prima dell'input. Ognuno deve fallire il `sic verify` **di default** (3
sessioni da 300 richieste, seme 0). I confronti con `now` li trovano solo le sessioni
casuali; gli altri falliscono almeno nella fase della semantica.

Una misura precedente, prima che il gate eseguisse gli esempi e i dati sui bordi: un backend
della lista della spesa scritto a mano, rotto apposta in 64 modi. Gli esempi da soli ne hanno
presi 20, le sessioni casuali di default 53 (tutte le 17 alterazioni di permessi e
controlli), esempi e sessioni 56, e più sessioni su più semi 63. Quello che è sfuggito
chiedeva dati che il caso fa di rado. L'unica alterazione che niente ha preso (`<=` al posto
di `<` nella condizione di tempo di un'attività pianificata) ora è in
`tests/check_edges.py` ed è presa dal gate di default.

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
