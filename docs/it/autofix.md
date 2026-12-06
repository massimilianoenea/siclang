# Auto-fix — v0.1 (bozza)

`sic fix` prende un errore avvenuto in produzione e dice di chi è il bug. Questa pagina spiega
il formato dell'incidente, il comando e cosa vuol dire ogni risposta. La leggono quelli che
gestiscono un backend in produzione e quelli che scrivono il codice che registra gli
incidenti.

Un errore in produzione diventa un caso riproducibile, attribuito a chi deve correggerlo. Se il
bug è nel backend, che è codice del progetto ([`native.md`](native.md)), lo corregge l'AI che
lavora sul progetto e `sic fix --check` prova la correzione contro l'incidente. `sic` non
chiama mai un modello. Se il bug è nella specifica, decide una persona: ogni modifica della
specifica la decide una persona.

| Di chi è il bug | Come si riconosce | Cosa fa `sic fix` |
| --- | --- | --- |
| del codice di una `logic` (`LOGIC`) | il backend rompe una garanzia della `logic`, o il codice della logica fallisce (un'eccezione, un crash): la riga dell'incidente è quella della garanzia o della `logic` | dice quale `logic` e perché; l'AI ne riscrive il codice, e `--check` accetta la correzione solo se l'incidente, rigiocato, non fallisce più e i casi della logica rispettano le sue garanzie |
| del resto del backend (`BACKEND`) | l'interprete risponde, il backend fallisce altrove | scrive la riproduzione; l'AI corregge il backend, e `--check` rigioca l'incidente |
| della specifica (`SPEC`) | anche l'interprete fallisce: la specifica non dice cosa succede | scrive la riproduzione, un esempio da completare e aggiungere alla specifica |

Le regole di autonomia sono quelle di D21: l'AI corregge da sola solo il codice del progetto,
con un caso riprodotto. Ogni modifica della specifica passa da una persona. Una correzione che
non passa `--check` non è accettata.

## Le garanzie a runtime

Una `logic` è l'unico codice che nessuna regola della specifica descrive passo per passo. La
scrive l'AI, e `sic verify` la prova su casi ricavati dalla IR ([`verify.md`](verify.md)). In
produzione può comunque arrivare un caso che quelli non hanno coperto.

Se il backend controlla le `guarantees` di ogni `logic` su ogni risultato lo sceglie il
progetto. Gli esempi lo fanno, come l'interprete. Allora:

- una garanzia rotta è un errore `internal` con la riga della garanzia come `at`;
- una logica il cui codice fallisce è un errore `internal` con la riga della `logic`
  ([`runtime.md`](runtime.md#gli-errori-e-la-loro-riga)).

Nella IR ogni garanzia ha la sua riga (`logic.<L>.guarantees.<g>.at`, [ir.md](ir.md)). Queste
due righe sono quello che `sic fix` legge per dire `LOGIC`. Il controllo costa quanto le
garanzie: per quelle della lista della spesa, una passata sulla lista ordinata.

## Gli incidenti

Per una chiamata che fallisce in modo inatteso (`internal`), un'operazione, una query o
un'attività pianificata, e per una reazione che fallisce così dopo il commit della sua
operazione, il backend può preparare un incidente: un documento `sic-incident/0.1`, il
contratto che `sic fix` legge. Contiene ciò che serve a rifare la chiamata, e dei dati solo
quelli che la richiesta ha letto:

```json
{
 "incident": "sic-incident/0.1",
 "target": "shopping-list/typescript",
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
| `target` | testo libero che nomina il backend, come nella riga `ready` del driver |
| `at` | la riga della specifica: della regola nell'errore, se c'è, altrimenti del passo che stava girando, o dell'unità |
| `error` | il messaggio, con quello che il backend sa (uno stack trace) |
| `request` | cosa è stato chiesto (`call` o `schedule`, il nome, l'input), da chi e quando: ciò che serve a rifarlo, senza niente del trasporto |
| `data` | i record che la richiesta ha letto, il suo utente, e i record a cui questi puntano, come sono dopo il fallimento (la transazione è stata annullata, quindi com'erano prima); nel formato di `dump` del driver ([driver.md](driver.md)) |
| `reaction` | solo per una reazione che è fallita dopo il commit della sua operazione: il nome della reazione. L'operazione ha risposto, `request` è la sua, `at` e `error` sono della reazione |

**Dove finisce** lo decide il progetto. Gli esempi scrivono un file JSON per incidente nella
cartella `INCIDENTS_DIR` (`native/typescript/incidents.ts`, `native/python/incidents.py`); un
altro progetto lo tiene in un bucket, in una tabella o nel suo servizio di error tracking, per
quanto vuole. Se tenerlo fallisce, l'incidente si perde e la chiamata risponde comunque: i log
sono del progetto. Sotto i controlli di `sic` (`SIC_DRIVER` presente, [driver.md](driver.md))
le richieste sono di `sic` e gli esempi non tengono niente, così `sic fix`, che rigioca
l'incidente, non ne scrive uno nuovo.

**Quali record.** Meno sono, meglio è, purché il fallimento si riproduca. Gli esempi tengono i
record che la richiesta ha letto, il suo utente e, ripetutamente, i record a cui questi
puntano. Nella lista della spesa, il percorso di una lista tiene l'utente, la sua famiglia, la
lista e i suoi prodotti; le altre famiglie, le loro liste e i loro membri restano fuori. Se
l'insieme ridotto non si riproduce, il progetto può aggiungere record a `data`: `sic fix` li
scrive tutti e li restringe da sé.

**Privacy.** Un incidente contiene comunque dati personali: quelli di chi ha fatto la richiesta
e di ciò che ha toccato. Va tenuto dove possono stare i dati del database (stessi permessi,
stessa conservazione). Lo sceglie il progetto.

**Entità `unlinkable`.** L'incidente di un'operazione che crea record di un'entità `unlinkable`
non nomina chi chiama (`user` è `null`) e non porta record (`data` è vuoto), perché quei record
non si collegano a chi li crea (D40). Restano la richiesta con il suo input, la riga e
l'errore. `sic fix` lo rigioca senza utente e senza dati; se l'errore dipendeva da quelli, non
si riproduce.

## `sic fix`

```sh
sic fix <project> <incident.json> [--driver NAME] [--cases N] [--shrink-seconds N]
sic fix <project> <incident.json> --check [--driver NAME] [--cases N]
```

1. **Riproduce.** I dati diventano record scritti direttamente (`seed` del driver), ognuno dopo
   quelli a cui punta, e la richiesta è l'ultimo passo. Gli id dell'incidente diventano quelli
   che il backend assegna, nei riferimenti, negli input e nell'utente. I passi vanno
   all'interprete di riferimento e al backend, costruito come lo è il progetto e fatto girare
   attraverso uno dei suoi driver (il primo che il manifest nomina, o `--driver`). Anche lì
   l'ultimo passo deve fallire. Se non fallisce, `sic fix` dice `NOT REPRODUCED` ed esce con 2.
2. **Restringe.** I record che non servono a far fallire la richiesta vengono tolti, con lo
   stesso ddmin di `sic verify` ([verify.md](verify.md)). Un riferimento a un record tolto
   punta a un id che non esiste.
3. **Classifica**, dalla risposta dell'interprete e dalla riga dell'errore: `SPEC` se anche
   l'interprete fallisce; `LOGIC` se la riga è di una garanzia o di una `logic`; altrimenti
   `BACKEND`. Dice cosa correggere e dov'è la riproduzione.
4. **Prova la correzione**, con `--check`, dopo che l'AI ha cambiato il backend. Il backend si
   ricostruisce dal progetto com'è, e l'incidente si rigioca su un driver nuovo, dove deve
   rispondere come l'interprete. Se l'incidente nomina una `logic`, i casi della logica
   (quelli di `sic verify`) passano dalla richiesta `logic` del driver e devono rispettare le
   sue garanzie. `FIXED` solo se passa tutto; altrimenti `NOT FIXED`, con il motivo.

Quello che trova va in `<progetto>/.sic/fix/<incidente>/`:

| File | |
| --- | --- |
| `reproduction.yaml` | la riproduzione ristretta, come esempio della specifica (`given`, `when`); per `SPEC` è il caso da cui parte una persona |
| `incident.json` | l'incidente |
| `fixed` | per `FIXED`, il nome del driver su cui la correzione è passata |

| Uscita | |
| --- | --- |
| 0 | corretto (`FIXED`, con `--check`): resta da rivedere il diff del backend e rilasciare |
| 1 | trovato: codice da correggere (`LOGIC`, `BACKEND`, o `NOT FIXED` dopo `--check`), o serve una persona (`SPEC`) |
| 2 | non riprodotto, o il backend non si costruisce o non parte |

`sic fix` non tocca mai la specifica né il codice del progetto, e non rilascia niente: la
correzione è un diff da rivedere come gli altri.

## La prova

`tests/check_autofix.py`, su copie dei due esempi: un programma del progetto fa la produzione,
il suo backend con gli incidenti degli esempi (`INCIDENTS_DIR`), guidato riga per riga. Il suo
codice è rotto apposta, una richiesta fallisce con `internal`, e l'incidente viene scritto. Poi
`sic fix`; dove serve, la prova fa la parte dell'AI e corregge il codice prima di
`sic fix --check`:

| Caso | Atteso |
| --- | --- |
| lista della spesa: `ordering.ts` percorre le corsie al contrario | `LOGIC ... broke its guarantee aisles_ascending`; l'incidente tiene la prima famiglia e non l'altra; corretto, `FIXED` |
| lo stesso, riscritto con lo stesso errore | `NOT FIXED`: l'incidente fallisce ancora |
| lo stesso, riscritto con un errore che l'incidente non mostra | `NOT FIXED`: l'incidente passa, i casi della logica no |
| `ordering.ts` lancia un'eccezione | `LOGIC ... failed`; corretto, `FIXED` |
| `app.ts` lancia un'eccezione prima del passo che chiama la `logic` | `BACKEND`; corretto, `FIXED` |
| sale riunioni: `app.py` fallisce confermando una prenotazione | `BACKEND`; corretto, `FIXED` |

In tutti i casi la specifica non cambia e la riproduzione viene scritta.

## Limiti e lavoro aperto

- **Cancellazioni a cascata.** Se il backend annota solo il record cancellato, non quelli che
  la cascata raggiunge, un errore che dipende da loro non si riproduce, a meno che l'incidente
  non porti quei record.
- **Errori dopo il commit.** Se una reazione fallisce in modo inatteso dopo il commit, i dati
  dell'incidente sono già quelli dopo la richiesta.
- **Ordine dei record.** I record si scrivono nell'ordine delle entità di `sic verify`: un ciclo
  di riferimenti obbligatori non si riproduce.
- **Cosa non si riproduce.** Un errore che dipende dallo store di produzione (un database che
  cade, un timeout), dalla concorrenza o da un'integrazione esterna non si riproduce su un
  driver. `sic fix` lo dice e non tocca niente.
- **`SPEC`** resta a una persona: la riproduzione è il punto di partenza, non la correzione.
