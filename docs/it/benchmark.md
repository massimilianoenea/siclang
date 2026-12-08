# Benchmark: un agente con SicLang e senza

SicLang fa spendere a un agente più o meno token, e lo fa lavorare più veloce o più lento,
rispetto a scrivere il codice direttamente? Questa pagina risponde con numeri misurati, anche
dove SicLang costa di più. Il benchmark è uno strumento di questo repository
(`tools/bench/`), non di `sic`: `sic` non chiama mai un modello.

## In breve

Le misure più recenti, Claude Sonnet, tre esecuzioni per modo; la mediana, e l'intervallo
tra parentesi. Il costo è una percentuale di quanto costa scrivere il codice direttamente
per lo stesso lavoro con lo stesso modello (100%).

| | Scrivere il codice direttamente | Con SicLang |
| --- | --- | --- |
| Prestito di oggetti, sei passi: costo per esecuzione | 100% (98–104%) | 231% (215–233%) |
| Prestito di oggetti: prima costruzione | 100% | 362% |
| Prestito di oggetti: ogni modifica successiva | 100% | 200% |
| Prestito di oggetti: test nascosti alla fine | 64/64 in ogni esecuzione | 64/64, 62/64, 64/64 |
| Officina, con Haiku: costo per esecuzione | 100% (91–136%) | 877% (345–1045%) |
| Officina: difetti lasciati | 0 in ogni esecuzione | 0 in ogni esecuzione |
| Cosa lascia l'agente oltre al codice | niente: nessun test, nessuna descrizione delle regole | una specifica di 13.300–14.800 caratteri con 27 esempi, che `sic verify` esegue a ogni modifica |
| Quota di regole sbagliate (mutanti) che i controlli catturano | non resta nessun controllo da eseguire | 100% |

- **SicLang costa circa 2,3 volte tanto**, sceso da 2,7 alla prima misura. La prima
  costruzione spiega circa un terzo del divario; ogni modifica poi costa circa il doppio,
  perché l'agente cambia due cose (la specifica e il codice) ed esegue il gate.
- **I test nascosti non distinguono i due modi.** Con regole dette con precisione, i modelli
  di oggi le scrivono giuste senza una specifica, anche quando le regole si toccano.
- **Quello che il prezzo compra è ciò che il codice da solo non lascia**: le regole scritte
  una volta, separate dal codice, e un controllo che prova che il codice le segue ancora.
  Scrivere il codice direttamente lascia 11.000–12.000 caratteri di codice e nessun test;
  la modifica successiva, o l'agente successivo, ha solo il codice per sapere cosa deve fare
  l'applicazione.

## Cosa dà SicLang per il suo prezzo

Ogni punto è misurato in questo repository; l'ultima colonna dice dove.

| Cosa | Quanto | Dove si misura |
| --- | --- | --- |
| Le regole sono controllate, non solo scritte | il gate cattura ogni mutante delle specifiche scritte dall'agente (100%); le sue sessioni casuali da sole ne catturano il 92–98%, gli esempi da soli circa l'80% | `sic verify --mutants` sulle esecuzioni qui sopra |
| Ogni modifica è controllata su tutte le regole fin lì | i 27 esempi e le sessioni casuali girano di nuovo a ogni passo, senza test da scrivere o mantenere | i sei passi del prestito di oggetti |
| Il backend si può sostituire | la stessa specifica passa `sic verify` con un backend in TypeScript e uno in Python | `examples/shopping-list`, `examples/meeting-rooms` |
| Un difetto porta alla sua regola | ogni errore a runtime indica la riga della specifica, e `sic fix` porta un incidente a una riproduzione | [Auto-fix](autofix.md) |
| L'applicazione è descritta in un posto solo | la specifica è lunga più o meno quanto il codice scritto direttamente (13.300–14.800 caratteri contro 10.700–12.200), ma contiene solo regole ed esempi, e resta la stessa in qualunque linguaggio sia il codice | le esecuzioni qui sopra |

Cosa non è ancora misurato, e potrebbe ripagare il prezzo:

- **progetti lunghi**, dove il codice scritto direttamente cresce e ogni modifica rischia di
  rompere una regola più vecchia: sei passi sono troppo pochi per vederlo;
- **regole dette in modo impreciso o cambiate spesso**, dove una specifica fa chiedere
  all'agente e gli esempi fissano la risposta;
- **riscrivere o portare il backend**, dove la specifica e il gate restano e si riscrive
  solo il codice.

## Come si misura

La stessa piccola applicazione (un prestito di oggetti in un ufficio: utenti, oggetti,
prestiti) viene costruita e poi cambiata con cinque richieste scritte con le parole di una
persona: scadenze e prestiti scaduti, cosa vedono e fanno i bibliotecari, un limite che
cambia, prenotazioni con una finestra di 48 ore, e una segnalazione di bug. Ogni passo è una
sessione di Claude Code senza interfaccia (`claude -p`), nuova a ogni passo.

- **Due modi, il resto uguale**: stesso modello, harness, linguaggio (Python, solo libreria
  standard) e richieste. Il modo *siclang* la costruisce con SicLang e la sua skill; il modo
  *plain* scrive il codice direttamente.
- **Test di accettazione nascosti**, gli stessi per entrambi e mai mostrati all'agente: 64
  controlli a scatola chiusa attraverso l'API HTTP che le richieste fissano
  (`tools/bench/projects/library/accept.py`). Dopo ogni passo girano sull'applicazione i test di tutti i passi
  fatti fin lì.
- **Le misure** vengono dal resoconto dell'harness: costo, token in ingresso (con la cache),
  token in uscita, turni; e il tempo reale. Il costo è dato come percentuale del costo mediano
di scrivere il codice direttamente, per gli stessi passi e lo stesso modello (100%).

```bash
python3 tools/bench/run.py --arm siclang --run 1 --out ../siclang-bench
python3 tools/bench/run.py --arm plain --run 1 --out ../siclang-bench
python3 tools/bench/report.py ../siclang-bench
python3 tools/bench/run.py --project workshop --arm plain --run 1 --model haiku --out ../siclang-bench
python3 tools/bench/report.py ../siclang-bench --project workshop
```

Ogni progetto è una cartella di `tools/bench/projects/`: il suo brief, i suoi passi, i suoi
test nascosti e un'implementazione di riferimento che li passa (`tests/check_bench.py` lo
controlla).

## Risultati

7 dicembre 2026, Claude Sonnet, 3 esecuzioni per modo. La mediana, e tra parentesi
l'intervallo tra le esecuzioni. Dati grezzi: `tools/bench/results/2026-12-07-sonnet.json`.

| Passo | Modo | Esecuzioni | Costo (direttamente = 100%) | Token in uscita | Token in ingresso (k) | Tempo (s) | Turni | Test passati |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | siclang | 3 | 493% (440–613%) | 23,778 (21,568–28,794) | 1,974 (1,718–3,013) | 181 (166–240) | 29 (26–40) | 30/30, 30/30, 30/30 |
| 1 | plain | 3 | 100% (100–113%) | 6,142 (5,948–7,096) | 128 (83–130) | 39 (39–44) | 5 (3–6) | 30/30, 30/30, 30/30 |
| 2 | siclang | 3 | 188% (175–225%) | 8,225 (7,452–9,424) | 819 (789–1,134) | 77 (70–80) | 17 (17–22) | 37/37, 37/37, 37/37 |
| 2 | plain | 3 | 100% (94–112%) | 4,025 (3,630–4,926) | 391 (342–439) | 40 (29–43) | 9 (9–10) | 37/37, 37/37, 37/37 |
| 3 | siclang | 3 | 218% (218–218%) | 5,881 (5,631–5,926) | 579 (541–619) | 51 (50–55) | 13 (13–14) | 42/42, 42/42, 42/42 |
| 3 | plain | 3 | 100% (91–100%) | 1,818 (1,527–1,853) | 207 (163–207) | 16 (14–17) | 5 (4–5) | 42/42, 42/42, 42/42 |
| 4 | siclang | 3 | 212% (200–250%) | 3,600 (3,184–4,025) | 364 (346–576) | 45 (30–52) | 10 (9–14) | 46/46, 46/46, 46/46 |
| 4 | plain | 3 | 100% (88–100%) | 846 (658–907) | 196 (157–198) | 9 (9–9) | 6 (4–6) | 46/46, 46/46, 46/46 |
| 5 | siclang | 3 | 247% (211–268%) | 13,150 (11,563–14,727) | 1,238 (906–1,579) | 107 (90–131) | 20 (17–26) | 58/58, 58/58, 58/58 |
| 5 | plain | 3 | 100% (89–100%) | 6,129 (5,274–7,210) | 267 (258–323) | 45 (40–47) | 6 (6–7) | 58/58, 58/58, 58/58 |
| 6 | siclang | 3 | 130% (115–190%) | 4,760 (4,144–8,851) | 513 (512–962) | 56 (45–88) | 12 (11–17) | 64/64, 64/64, 64/64 |
| 6 | plain | 3 | 100% (65–100%) | 4,413 (2,944–5,120) | 426 (213–427) | 40 (28–49) | 9 (6–10) | 64/64, 64/64, 64/64 |

In totale, sui sei passi:

| Modo | Esecuzioni | Costo (direttamente = 100%) | Token in uscita | Token in ingresso (k) | Tempo (min) | Turni | Test alla fine |
| --- | --- | --- | --- | --- | --- | --- | --- |
| siclang | 3 | 271% (254–273%) | 63,356 (57,797–63,530) | 5,976 (5,755–6,452) | 9.1 (8.7–9.1) | 107 (107–113) | 64/64, 64/64, 64/64 |
| plain | 3 | 100% (98–104%) | 23,855 (22,351–24,260) | 1,510 (1,430–1,616) | 3.1 (3.0–3.2) | 38 (38–40) | 64/64, 64/64, 64/64 |

## Cosa dice

- **Su questa applicazione SicLang costa di più**: a questa prima misura circa 2,7 volte il costo e i token e 3
  volte il tempo, a ogni passo e in ogni esecuzione. La prima costruzione costa più di tutto
  (5 volte): l'agente scrive la specifica e i suoi esempi, poi il backend, poi esegue
  `sic test` e `sic verify` finché passano. Ogni cambiamento poi costa circa il doppio.
- **Non ha restituito niente che i test potessero vedere**: entrambi i modi hanno passato
  tutti i test nascosti dopo ogni passo, in ogni esecuzione. L'applicazione è piccola, le sue
  regole sono dette con precisione, e Sonnet le scrive giuste al primo colpo senza aiuto.
- Quindi questo misura il prezzo di SicLang, non il suo beneficio: serve un'applicazione dove
  scriverla direttamente lascia difetti, per vedere se la specifica e il gate ripagano quel
  prezzo. La prossima misura è il terzo progetto, più grande e con regole meno ovvie.

## Provare a renderlo meno costoso

La traccia di un'intera prima costruzione ha mostrato da dove viene il costo: ogni turno
rimanda l'intera conversazione, circa 38k token prima che l'agente legga qualcosa, e la
prima costruzione richiede circa 30 turni. L'output di `sic` è piccolo (circa 3k caratteri
per `sic check`, `sic test` e `sic verify` su meeting-rooms). Due giri di tre esecuzioni
hanno provato ad abbassarlo con la skill e il linguaggio:

| Giro | Cosa diceva la skill | Costo per esecuzione (direttamente = 100%) | Turni per esecuzione | Test alla fine |
| --- | --- | --- | --- | --- |
| prima | la prima skill | 271% (254–273%) | 107 (107–113) | 64/64, 64/64, 64/64 |
| 1 | leggi poco e usa `grep`; copia il runtime; `like:` | 291% (286–326%) | 119 (115–135) | 64/64, 64/64, 64/64 |
| 2 | pochi turni: leggi all'inizio in un comando | 287% (un'esecuzione intera) | 111 (un'esecuzione intera) | 64/64, 55/64, 64/64 |

- Il giro 1 è costato di più: leggere poco, un `grep` alla volta, ha distribuito le stesse
  letture su più turni, e ogni turno costa di nuovo l'intera conversazione.
- Il giro 2 ha riportato i turni dov'erano, non sotto. Due delle sue sessioni (il passo 5
  delle esecuzioni 2 e 3) sono state fermate dall'esterno mentre le tre esecuzioni
  giravano in parallelo, molto probabilmente dall'agente di un'altra esecuzione che fermava
  dei server: non riportano un costo, e l'esecuzione 2 finisce a 55/64. Senza il passo 5 le
  esecuzioni costano il 3% in meno, il 9% in più e il 20% in più di prima.
- Quindi nessuno dei due giri ha abbassato il costo oltre la variazione tra esecuzioni. Il
  prezzo sta nel lavoro stesso: imparare il linguaggio, scrivere la specifica con i suoi
  esempi, poi il backend, poi eseguire i controlli finché passano. La skill è tornata a
  ciò che diceva prima dei giri, perché i suoi consigli non risparmiavano nulla ed erano
  altro testo da leggere; il linguaggio tiene `like:` (D56), che accorcia ciò che una
  persona rivede anche dove non risparmia token.

Dati grezzi: `tools/bench/results/2026-12-07-sonnet-cheaper.json`.

### Una skill autosufficiente

La traccia della prima costruzione ha mostrato che un terzo del costo era lettura: la skill
mandava l'agente alla documentazione e ai progetti di esempio, e lui li leggeva interi,
compreso il backend degli esempi, in un linguaggio che il progetto può non usare. Ora la
skill contiene tutto ciò che serve all'agente, in due riferimenti compatti (la sintassi e
il contratto del backend, senza codice di esempio), e gli dice di non leggere altro. Solo
la prima costruzione, Sonnet, tre esecuzioni per giro:

| Giro | Cosa diceva la skill | Costo per esecuzione (direttamente = 100%) | Turni per esecuzione | Test alla fine |
| --- | --- | --- | --- | --- |
| prima | la prima skill | 493% (440–613%) | 29 (26–40) | 30/30, 30/30, 30/30 |
| 1 | i due riferimenti; il backend scritto da un sottoagente | 487% (453–500%) | non confrontabili | 30/30, 30/30, 30/30 |
| 2 | i due riferimenti, un solo agente, le regole che il giro 1 ha trovato per tentativi | 460% (420–473%) | 21 (20–21) | 30/30, 30/30, 30/30 |

- La lettura è scesa da circa un terzo del costo a meno di un decimo. La scrittura è
  cresciuta: senza un esempio da copiare l'agente scrive da sé il runtime, cosa che un
  progetto in un linguaggio senza esempio avrebbe fatto comunque.
- Nel giro 1 l'avvio del sottoagente (di nuovo le istruzioni dell'harness) costava circa
  il 15% e annullava il risparmio. Il giro 2 lo toglie, e aggiunge ai riferimenti le
  regole che il giro 1 aveva trovato facendo fallire i controlli (i record non hanno `id`,
  `given` crea soltanto, i pattern usano cifre ASCII e coprono tutto il testo, `NaN` non è
  JSON).
- Il giro 2 costa un po' meno con meno turni, dentro la variazione delle esecuzioni di
  prima.

Poi l'applicazione intera, i sei passi, con la skill del giro 2, l'output più corto di
`sic` (#76) e le richieste proprie del gate confrontate solo sul fallire (D58), tre
esecuzioni:

| Giro | Costo per esecuzione (direttamente = 100%) | Turni per esecuzione | Tempo per esecuzione (min) | Test alla fine |
| --- | --- | --- | --- | --- |
| prima | 271% (254–273%) | 107 (107–113) | non misurato | 64/64, 64/64, 64/64 |
| dopo | 247% (245–289%) | 95 (91–107) | 9,7 (7,8–10,2) | 64/64, 64/64, 64/64 |

- Ogni test nascosto è passato a ogni passo di ogni esecuzione: senza progetti di esempio
  da leggere, l'agente modifica un'applicazione esistente bene come prima.
- L'applicazione intera costa circa il 9% in meno e richiede circa l'11% di turni in meno:
  meno della variazione tra esecuzioni, quindi una direzione, non una prova.

Poi D59: la skill scrive per un agente (niente prosa né esempi tenuti solo per le persone,
gli esempi che servono al gate controllati con `sic verify --mutants`, riferimenti letti
solo quando servono). Tre esecuzioni dei sei passi:

| Giro | Costo per esecuzione (direttamente = 100%) | Turni per esecuzione | Specifica (caratteri) | Test alla fine |
| --- | --- | --- | --- | --- |
| prima di D59 | 247% (245–289%) | 95 (91–107) | circa 23.000 | 64/64, 64/64, 64/64 |
| D59 | 231% (215–233%) | 95 (89–98) | 13.300–14.800 | 64/64, 62/64, 64/64 |

- Le specifiche sono più corte di circa il 40% (27 esempi invece di 39), e il gate scopre
  tutti i loro mutanti (100%, contro il 99% di prima).
- Un'esecuzione ha lasciato due test nascosti falliti dal passo 2 in poi: il server HTTP
  rispondeva 500 invece di 409 per il nuovo errore `has_overdue`, assente da una tabella
  degli stati tenuta a mano. `sic verify` non vede il trasporto; la skill ora chiede di
  prendere gli errori dall'IR.
- SicLang ora costa circa 2,3 volte scrivere il codice direttamente, contro 2,7 alla prima
  misura.

Un ultimo giro ha provato insieme altre due modifiche alla skill: il gate e le prove del
trasporto in un solo comando ciascuno, e un backend scritto come interprete dell'IR, perché
le modifiche alla specifica non richiedessero modifiche al backend. Tre esecuzioni: 260%
(225–284%) e 103 turni (96–130) per esecuzione, 64/64 in tutte. Più caro di D59:
l'interprete è più grande (29.000–33.000 caratteri) e costa più scriverlo e correggerlo di
quanto faccia risparmiare in sei passi. La skill non ha preso queste modifiche.

Dati grezzi: `tools/bench/results/2026-12-08-lean-skill.json`.

## Il secondo progetto: dove scrivere il codice direttamente dovrebbe lasciare difetti

Il prestito di oggetti ha misurato il prezzo di SicLang, non il suo beneficio: entrambi i
modi hanno passato tutti i test. Il secondo progetto, `workshop`, serve a capire se SicLang
evita difetti dove il codice scritto direttamente li lascia
([#71](https://github.com/massimilianoenea/siclang/issues/71)). È un laboratorio condiviso
dove i soci prenotano le macchine al quarto d'ora e pagano con crediti, con molte regole che
si toccano: fasce al quarto d'ora, sovrapposizioni di macchine e di persone, un costo
arrotondato per eccesso una volta sola con i quarti serali a tariffa doppia, rimborsi secondo
il preavviso, cancellazioni dello staff, manutenzioni che cancellano prenotazioni, una
formazione che deve essere ancora valida quando una prenotazione finisce, un tetto
settimanale contato sulla settimana in cui una prenotazione comincia. Sei passi le cambiano,
l'ultimo con le segnalazioni di bug delle persone. I suoi 105 test nascosti colgono ciascuno
dei 19 difetti tipici di queste regole, inseriti uno alla volta nell'implementazione di
riferimento. Gira con Sonnet e con Haiku, tre esecuzioni per modo.

La regola per leggere il risultato è stata fissata prima delle esecuzioni (D57). I difetti
lasciati sono i test nascosti che falliscono alla fine di ogni passo, sommati sui sei passi;
per modo e modello, la mediana delle tre esecuzioni.

| Risultato | Quando |
| --- | --- |
| SicLang ripaga | per almeno un modello, l'esecuzione peggiore del modo siclang lascia meno difetti dell'esecuzione mediana del modo plain |
| Fermarsi e ripensare il progetto | per entrambi i modelli, la mediana del modo plain non lascia più difetti di quella del modo siclang |
| Non conclusivo | ogni altro caso: altre tre esecuzioni per modo sul modello dove è vicino, poi la stessa regola |

### Cosa ha misurato

7 dicembre 2026, tre esecuzioni per modo; la mediana, e l'intervallo tra le esecuzioni tra
parentesi. Dati grezzi: `tools/bench/results/2026-12-07-workshop.json`.

| Modello | Modo | Esecuzioni | Costo (direttamente = 100%) | Tempo (min) | Turni | Test alla fine | Difetti lasciati |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku | siclang | 3 | 877% (345–1045%) | 31,6 (15,9–37,7) | 231 (139–265) | 105/105 in ogni esecuzione | 0, 0, 0 |
| Haiku | plain | 3 | 100% (91–136%) | 11,4 (10,2–12,0) | 101 (99–124) | 105/105 in ogni esecuzione | 0, 0, 0 |
| Sonnet | plain | 3 | 100% (94–102%) | 3,9 (3,6–15,2) | 33 (26–38) | 105/105 in ogni esecuzione | 0, 0, 0 |

- **Nessuno dei due modi ha lasciato difetti, con entrambi i modelli**: ogni test nascosto
  è passato alla fine di ogni passo, in ogni esecuzione, anche con Haiku che scrive il
  codice direttamente.
- Il modo siclang non ha girato con Sonnet: se il modo plain non lascia difetti, il modo
  siclang non può lasciarne meno, e la risposta della regola per quel modello è già data.
- Con Haiku SicLang è costato circa 9 volte tanto e ha richiesto circa 3 volte il tempo.
- **Secondo la regola fissata prima delle esecuzioni, il risultato è: fermarsi e ripensare
  il progetto** (D57). Su regole dette con precisione, per quante siano e per quanto si
  tocchino, i modelli di oggi le scrivono giuste senza una specifica, e i test nascosti non
  distinguono i due modi.

## Limiti

- Un'applicazione, un modello (Sonnet), tre esecuzioni per modo: i numeri valgono per questo
  caso.
- Le sessioni girano con il Claude Code della macchina; le skill installate per l'utente sono
  visibili a entrambi i modi allo stesso modo.
- Il costo è quello che l'harness riporta per i token usati, qualunque cosa paghi il piano.
- Le esecuzioni vanno fatte una dopo l'altra: gli agenti avviano e fermano server, e in
  parallelo uno può fermare la sessione di un altro.
