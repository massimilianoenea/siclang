# Le schermate — contratto ui@0.1

Questa pagina è il contratto tra `sic` e l'interfaccia di un progetto: cosa deve offrire
l'interfaccia perché il gate possa eseguire attraverso di lei gli esempi della specifica.
La leggono l'AI che scrive le schermate e quelli che le rivedono. Basta da sola: `sic
design` dà la pagina intera all'AI, dentro il suo brief.

L'interfaccia di un progetto è **codice del progetto**: la scrive l'AI, nello stack e con
le librerie scelte per quel progetto (React o Angular, shadcn/ui o Material, ...), in una
cartella accanto a `spec/`. SicLang non disegna niente e non ha componenti suoi: dà la
struttura (vedi il principio in [`CLAUDE.md`](https://github.com/massimilianoenea/siclang/blob/main/CLAUDE.md)). All'interfaccia chiede
solo due cose, che insieme fanno il contratto `ui@0.1`:

- una **mappa**, `ui/screens.yaml`: come si avvia l'interfaccia, le sue schermate con
  indirizzo e parametri, le operazioni che ognuna offre e le query che mostra;
- qualche **segno nella pagina** (`data-sic-op`, `data-sic-input`, ...): quelli che il
  gate segue per eseguire gli esempi della specifica attraverso le schermate.

Il resto è libero. Il confine con la specifica resta quello di sempre: se una scelta
cambia ciò che dice un esempio, è specifica.

## La mappa

`project.yaml` nomina la cartella dell'interfaccia:

```yaml
ui: ui
```

e la cartella ha la sua mappa, `ui/screens.yaml`:

```yaml
contract: ui@0.1
install: npm install --no-audit --no-fund --silent
dev: npx vite --port {port} --strictPort --host 127.0.0.1
check: npx tsc -p .
screens:
  Home:
    path: /
    home: true
    shows: [MyLists]
  ShoppingList:
    path: /lists/:list
    params: {list: ShoppingList}
    shows: [GetShoppingList, ItemsToBuy]
    offers: [AddItem, MarkBought, RemoveItem]
```

| Chiave | Cosa |
| --- | --- |
| `contract` | la versione del contratto, `ui@0.1` |
| `dev` | il comando che avvia l'interfaccia in sviluppo, con `{port}` dove va la porta; riceve l'indirizzo dell'API in `SIC_API`: quello che restituisce l'aggancio `serve` del progetto (con il suo schema e il suo percorso, `https://…/api` per esempio) |
| `url` | dove risponde l'interfaccia, con `{port}` (facoltativo; se manca `http://127.0.0.1:{port}`): `http://localhost:{port}/app` per un'interfaccia su `localhost` con un percorso base. È pronta alla prima risposta HTTP, anche un errore, entro 90 secondi |
| `install` | il comando che installa le dipendenze, se `node_modules` non c'è (facoltativo) |
| `check` | il controllo dell'interfaccia, come il type checker (facoltativo) |
| `generated` | i file dell'interfaccia che scrive uno strumento (la descrizione dell'API del progetto, il client tipato da lì): `sic design` rifiuta un loro cambio a mano (facoltativo) |
| `ignore` | le cartelle e i file dell'interfaccia che non sono sorgenti (build, cache: `dist`, `.next`, `.angular`), oltre a `node_modules` e a quello che git ignora: `sic design` non li confronta (facoltativo) |
| `screens` | le schermate, per nome (PascalCase) |
| `path` | l'indirizzo, con un `:param` per ogni parametro |
| `params` | i parametri: nome ed entità; nell'indirizzo c'è l'id del record |
| `offers` | le operazioni che la schermata permette di eseguire; una voce può dire quale input riceve un parametro: `{ MoveToTheme: { theme: none } }` (il tema della pagina non è il tema di destinazione), `{ DeleteRoom: { room: record } }` |
| `shows` | le query che la schermata mostra |
| `home` | `true` per la schermata iniziale |

## I segni nella pagina

| Segno | Dove | Cosa |
| --- | --- | --- |
| `data-sic-op="Op"` | un `<form>` o un `<button>` | ciò che esegue l'operazione: il form con il suo unico bottone di invio, o il bottone. Un form può eseguirne più d'una sugli stessi campi (`data-sic-op="SaveProposal SubmitToFounders"`) |
| `data-sic-submit="Op"` | un bottone di invio | in un form con più bottoni di invio, quello che esegue `Op` |
| `data-sic-input="nome"` | dentro l'elemento di un'operazione | il campo di un input |
| `data-sic-for="Op"` | su un `data-sic-input` fuori dall'elemento dell'operazione | un campo di quell'operazione lo stesso: le caselle nelle voci di una lista con cui si scelgono i record di un input `many<...>` |
| `data-sic-unit="minutes"` | sul campo di una durata | l'unità in cui si scrive: `minutes`, `hours`, `days` |
| `data-sic-format="dd/MM/yyyy HH:mm"` | sul campo di un istante o di una durata | come lo scrive il campo: per un istante `yyyy`, `MM`, `dd`, `HH`, `mm` nel fuso del progetto; per una durata `d`, `H`, `m` (la più grande prende il totale, le altre quello che resta; `mm` con lo zero davanti). Vale anche per i valori delle opzioni di una scelta. Più campi con lo stesso `data-sic-input`, ognuno con il suo formato, prendono una parte ciascuno: il giorno e l'ora, le ore e i minuti |
| `data-sic-record="id"` | un elemento che mostra un record (la voce di una lista) | un'operazione al suo interno prende quel record per l'input che i campi non danno |
| `data-sic-query="Q"` | l'elemento che mostra una query | i suoi record, in ordine, sono i `data-sic-record` al suo interno |
| `data-sic-opens="Op"` | un bottone | apre il form nascosto di un'operazione («Modifica la sala») |
| `data-sic-select` | un bottone o un link in una voce | mostra il record della voce accanto alla lista, nella stessa schermata: il dettaglio porta `data-sic-record` del record mostrato, e le operazioni al suo interno lo prendono |
| `data-sic-confirm` | un bottone in un `alertdialog` | il bottone che conferma |
| `data-sic-error="codice"` | un elemento visibile | mostra un errore che l'API ha risposto |
| `data-sic="nome"` | qualsiasi elemento | un nome da indicare all'AI nel canvas |

E tre cose di ARIA, che servono comunque a chi usa un lettore di schermo: un `<main>`,
`aria-busy="true"` mentre si carica qualcosa, `aria-invalid="true"` sui campi di cui
parla un errore (la specifica lo dice: `error_fields` nella IR, che il brief di `sic
design` riporta come «errors tied to inputs»).

Il gate compila i campi come farebbe una persona, attraverso il loro ruolo: vanno bene i
controlli nativi e i widget ARIA delle librerie di componenti (Radix, React Aria,
Material...), o quelli scritti dal progetto. Un'opzione o una casella dice quale valore
dell'API rappresenta con `data-sic-value`, `value` o `data-value` (il valore di un enum,
l'id di un record):

| Tipo | Controllo |
| --- | --- |
| testo, numero | `<input>`, `<textarea>`, un `textbox` o uno `spinbutton` ARIA, un elemento `contenteditable` |
| `Boolean` | `<input type="checkbox">`, un `checkbox` o uno `switch` ARIA (`aria-checked`), un bottone `aria-pressed`; o un gruppo di due radio o di due bottoni `aria-pressed` con i valori `true` e `false` (un «Sì / No») |
| `Timestamp` | `<input type="datetime-local">` (o `date`, `time`), scritto come lo scrive una persona nel fuso del progetto (`timezone` in `project.yaml`); un campo di testo con `data-sic-format`; un bottone o un `combobox` che apre una griglia di giorni ARIA (`aria-haspopup`, `role="grid"`), con il giorno in `data-sic-value` (`yyyy-MM-dd`) su ogni cella: il gate arriva al mese con PagGiù e PagSu, come nel date picker delle ARIA Authoring Practices |
| `Duration` | `<input type="number" data-sic-unit="minutes">`; un campo, o più campi, con `data-sic-format` (`H` e `mm`: ore e minuti); una scelta tra durate, con i valori nell'unità o nel formato del campo |
| enum, record | `<select>`; un `combobox` che apre un `listbox` di `option` (con `aria-controls`, o il `listbox` visibile); un `listbox`; un gruppo di radio, native o ARIA |
| lista di enum o di record | `<select multiple>`; un `listbox` con più `option` scelte; un gruppo (`<fieldset>`) di caselle, native o ARIA |

Questi sono i controlli che il gate sa usare, non quelli che l'interfaccia deve usare:
la forma delle schermate (quante pagine, che controllo, dove sta un form, quali indirizzi)
la sceglie il progetto. Un esempio, non una regola: una decisione fatta di domande («Si
fa? Entro quando?») si scrive nella specifica con le risposte come input (`Boolean`,
enum, date) e le regole che le legano; la schermata può mostrarla come preferisce, una
domanda alla volta con i suoi «Sì / No», e il gate la compila nell'ordine in cui le
domande compaiono.

## L'API del progetto

L'interfaccia parla al trasporto del progetto, quello che l'AI ha scritto in `native/`
([`native.md`](native.md)), all'indirizzo che riceve in `SIC_API`. Chi agisce lo dice il
login del progetto, che l'AI collega con una libreria; la descrizione dell'API per un
client tipato (negli esempi `ui/openapi.json`, da cui openapi-typescript scrive i tipi) è
anch'essa del progetto, perché descrive il suo trasporto.

Il gate avvia il trasporto attraverso uno dei driver del backend (`serve`,
[`driver.md`](driver.md)): il primo che il manifest nomina, o quello che nomina
`--driver NOME`. Fissa l'attore e l'ora di ogni esempio (`pin`), così ogni chiamata della
schermata gira come l'esempio dice. Se il login del progetto ferma le
richieste prima del servizio, l'aggancio `session` del progetto
([`native.md`](native.md)) dà al gate le intestazioni, i cookie o le voci di
`localStorage` dell'attore, che il gate mette nel browser.

## I controlli

`sic check` controlla la mappa contro la specifica ([`tools/sic_ui.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_ui.py)):

| Codice | Cosa |
| --- | --- |
| E0600 | la mappa manca, non è YAML o non è un oggetto |
| E0601 | una chiave che la mappa non ha, un comando che manca o senza `{port}`, un `url` che non è un indirizzo http(s) con `{port}`, un nome di schermata non in PascalCase |
| E0602 | un indirizzo che non comincia con `/`, un `:param` non dichiarato o un parametro che non è nell'indirizzo, due schermate con lo stesso indirizzo |
| E0603 | un parametro che non è un'entità della specifica |
| E0604 | in `offers`, un nome che non è un'operazione della specifica |
| E0605 | in `shows`, un nome che non è una query della specifica |
| E0606 | un contratto che non esiste |
| E0607 | in `offers`, un legame che non regge: un parametro che la schermata non ha, un input che l'operazione non ha o di un'altra entità |

Il codice dell'interfaccia lo controlla il suo `check` (il type checker, con i tipi
dell'API). [`tests/check_screens.py`](https://github.com/massimilianoenea/siclang/blob/main/tests/check_screens.py) rompe la mappa della
lista della spesa un errore alla volta e controlla che ognuno abbia il suo codice.

## Il gate

`sic test <progetto> --screens [--driver NOME]` esegue gli esempi della specifica attraverso
l'interfaccia ([`tools/sic_ui_gate.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_ui_gate.py), con
[`tools/gate/runner.mjs`](https://github.com/massimilianoenea/siclang/blob/main/tools/gate/runner.mjs) in Chromium). Il trasporto e
l'interfaccia girano su due porte libere qualsiasi; dove la macchina ne permette solo
alcune (un firewall, più progetti insieme) `SIC_PORTS=40000-40099` dice tra quali
scegliere. Per ogni esempio che chiama un'operazione:

1. prende le schermate che la offrono, secondo la mappa;
2. apre la schermata come l'attore dell'esempio, con i suoi record come parametri: un
   parametro dà l'input che la mappa dice in `offers`, altrimenti quello con lo stesso
   nome, o l'unico input della sua entità (la sala di `Room` è il `record` di
   `DeleteRoom`); per gli altri prova i record dell'entità, prima quelli legati
   all'esempio;
3. cerca l'elemento dell'operazione: quello nella voce del record dell'esempio, se
   l'operazione prende un record di una lista, e con un campo per ogni altro input
   dell'esempio. Se il record si apre accanto alla lista, preme il suo `data-sic-select`;
   se il form è nascosto, preme il bottone che lo apre;
4. compila i campi nell'ordine della pagina, uno alla volta, come una persona: un campo
   che compare solo dopo una scelta (la nota di «Altro») lo aspetta. Compila solo gli
   input che l'esempio dà; quelli che non dà li porta al valore della specifica (il
   default, o niente) solo se il campo è già sulla pagina, senza aspettarlo. Un campo
   che resta nascosto è un errore che lo nomina;
5. preme, conferma se si apre una conferma, e aspetta le risposte dell'API e la pagina
   che le mostra.

Un valore che la schermata non offre (un'opzione che la tendina non ha, una casella che
manca) vale come un bottone che manca: la schermata non permette all'attore di farlo.

L'esempio gira due volte, su dati nuovi: sull'interprete di riferimento, come `sic
test`, e con la schermata, sul server del progetto.

Per la seconda esecuzione il gate esegue una volta il build del backend (con `SIC_IR`),
poi per ogni esecuzione avvia un driver nuovo, gli chiede di
servire il trasporto del progetto (`serve`), scrive i record dell'esempio (`seed`), fissa
l'attore e l'ora (`pin`), chiede la `session` dell'attore se il progetto ce l'ha, e apre
l'interfaccia su quel server. Un driver che risponde `no_such_call` a `serve` non ha un
trasporto, e il gate lo dice: le schermate raggiungono il backend solo attraverso il
trasporto del progetto. I dati dopo le due esecuzioni (`dump`) devono essere gli stessi,
a meno della numerazione degli id.
Ogni avvio del server può numerare i record
a modo suo (quelli di un'entità `unlinkable` hanno id a caso): il gate li appaia con quelli
dell'interprete, come `sic verify`, e apre ogni avvio con i suoi.

Se l'API risponde con un errore, la schermata deve mostrarlo (`data-sic-error`, e
`aria-invalid` sui campi di cui parla), oppure non offrire l'operazione a quell'utente.
Un esempio che chiama una query controlla l'elemento che la mostra: gli stessi record,
nello stesso ordine; se la lista sta in un form nascosto, il gate preme i bottoni
`data-sic-opens` fuori dalle voci finché la lista compare.

Ogni schermata visitata passa anche da axe, a larghezza di computer, e il gate guarda se
esce dallo schermo, al computer e al telefono. Sono la qualità dell'interfaccia, che
sceglie il progetto, non la specifica: il gate li riporta come avvisi (`warn`) e non
fallisce per loro.

Un esempio che nessuna schermata può fare è «non raggiungibile»: non è un errore, perché
non ogni operazione ha una schermata.
[`tests/check_screens_gate.py`](https://github.com/massimilianoenea/siclang/blob/main/tests/check_screens_gate.py) rompe l'interfaccia in
modi che il type checker non vede e controlla che il gate se ne accorga.

## Le modifiche a parole

Le schermate le cambia l'AI che lavora sul progetto, come chiede una persona; `sic` non
chiama mai un modello. `sic design` dà al lavoro un inizio e una fine
([`tools/sic_design.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_design.py)):

1. `sic design <progetto> "<richiesta>"` mette da parte l'interfaccia com'è
   (`.sic/design/base`) e scrive il brief per l'AI (`.sic/design/brief.md`): il
   contratto del lavoro `screens@0.4` ([`tools/prompts/screens.md`](https://github.com/massimilianoenea/siclang/blob/main/tools/prompts/screens.md)),
   la richiesta, questo documento e un riassunto di quello che l'interfaccia può usare
   (entità, operazioni e query con input, permessi ed errori);
2. l'AI cambia i file di `ui/` dove stanno: mai quelli che la mappa dice `generated`
   (negli esempi la descrizione dell'API, `openapi.json`, e il client tipato,
   `src/openapi.d.ts`), che seguono il trasporto del progetto e non le schermate; può
   aggiungere una dipendenza, con la versione esatta, e il lockfile cambia con lei. Se la
   richiesta tocca la specifica (un dato, una query, un ordine, una regola che non ci
   sono), non cambia niente, nemmeno la parte che si potrebbe fare: dice alla persona
   cosa servirebbe nella specifica;
3. `sic design <progetto> --check` prova il cambiamento su una copia: la mappa, il
   `check` dell'interfaccia e il gate. Dice anche quali esempi il gate raggiungeva prima
   e non dopo, perché una richiesta può togliere un bottone apposta, e quali raggiunge
   ora. Se qualcosa non passa, l'AI corregge e riprova;
4. `--accept` tiene il cambiamento, solo se l'ultimo `--check` è passato sui file come
   sono; `--discard` rimette l'interfaccia com'era.

## Il canvas

Chi chiede una modifica non legge il codice: guarda le schermate.
`sic canvas <progetto> [-o file.html] [--driver NOME]` ([`tools/sic_canvas.py`](https://github.com/massimilianoenea/siclang/blob/main/tools/sic_canvas.py))
esegue il gate sugli esempi e scrive una sola pagina HTML, senza dipendenze, con le foto
di ogni esempio: prima, al momento della conferma e dopo, al computer e al telefono.
Accanto alle foto ci sono i passi dell'esempio come li ha fatti il gate, chi agisce,
l'esito, e gli esempi che nessuna schermata permette di fare.

Gli elementi segnati portano il loro nome sulle foto: l'operazione di un form
(`RequestBooking`), un campo (`RequestBooking.title`), la query di una lista
(`RoomBookings`), o il nome che l'interfaccia dà con `data-sic`. Passando o toccando un
elemento se ne vede il nome, e un tocco lo copia: è il modo di indicare all'AI di cosa
si parla («sposta `AddItem` sotto `ItemsToBuy`»).

`sic design <progetto> --check --canvas` fotografa anche le schermate di prima e di
dopo, in `.sic/design/canvas.html`: per ogni esempio la versione nuova e quella di
prima, da scambiare con un tocco, perché la persona la guardi prima di dire di sì
(`--accept`).

## Gli esempi

Le interfacce dei due esempi, `examples/*/ui`, le ha scritte l'AI con React, Vite,
shadcn/ui e Tailwind, TanStack Query, openapi-fetch con i tipi di openapi-typescript e
wouter. Sono scelte di quei progetti, non di SicLang: un altro progetto ne fa altre.

```bash
sic.py ir examples/shopping-list
cd examples/shopping-list && npm ci --prefix native/typescript && PORT=8091 node native/typescript/main.ts
cd examples/shopping-list/ui && npm install && npx vite --port 5174
```

Il server dell'esempio vuole un login vero (`AUTH_JWKS_URL`): per guardare le schermate
senza, `sic canvas` le fotografa attraverso il gate.

## Limiti

- Il gate non raggiunge una pagina dopo la prima, né un esempio di una query con input
  che la schermata non riceve come parametri (una ricerca): quegli esempi restano non
  raggiungibili.
- Il gate controlla le query che rispondono con dei record, non quelle che rispondono
  con un numero o un sì/no.
- Un bottone `data-sic-opens` dentro la voce di una lista apre solo il form di quella voce.
- Vite e Next.js non avviano due server di sviluppo nella stessa cartella: il gate non
  parte se un `vite` o un `next dev` è già aperto sull'interfaccia.
