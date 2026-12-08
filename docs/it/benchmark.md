# Benchmark: un agente con SicLang e senza

Un agente spende di più o di meno quando costruisce un'applicazione con SicLang rispetto a
quando scrive il codice direttamente, e lascia meno difetti? Questa pagina risponde con
numeri misurati, anche dove SicLang costa di più. Il benchmark è uno strumento di questo
repository (`tools/bench/`), non di `sic`: `sic` non chiama mai un modello.

## In breve

Ogni costo è relativo a scrivere il codice direttamente, con lo stesso modello, per lo
stesso lavoro.

| | Con SicLang, rispetto a scrivere il codice direttamente |
| --- | --- |
| Un'applicazione intera, costruita e poi cambiata | circa 2,3 volte il costo (+130%) |
| La prima costruzione | circa 3,6 volte (+260%) |
| Ogni modifica successiva | circa 2 volte (+100%) |
| Con un modello più piccolo (Haiku) | fino a circa 9 volte |
| Tempo | circa 3 volte |
| Difetti trovati dai test nascosti | nessuno, in nessuno dei due modi |
| Regole sbagliate catturate dai controlli | il 100% con SicLang; nessuna senza, perché scrivere il codice direttamente non lascia test |

- **SicLang costa di più, a ogni passo.** La prima costruzione costa più di tutto, perché
  l'agente impara il linguaggio e scrive la specifica prima del codice. Ogni modifica poi
  costa circa il doppio, perché l'agente cambia due cose (la specifica e il codice) ed
  esegue il gate.
- **I test nascosti non distinguono i due modi.** Con regole dette con precisione, i modelli
  di oggi le scrivono giuste senza una specifica, anche quando le regole si toccano.
- **Quello che il prezzo compra è ciò che il codice da solo non lascia**: le regole scritte
  una volta, separate dal codice, e un controllo che prova che il codice le segue ancora.

## Cosa dà SicLang per il suo prezzo

| Cosa | Quanto |
| --- | --- |
| Le regole sono controllate, non solo scritte | il gate cattura ogni regola sbagliata messa nelle specifiche scritte dall'agente (il 100% dei mutanti); le sue sessioni casuali da sole ne catturano il 92–98%, gli esempi da soli circa l'80% |
| Ogni modifica è controllata su tutte le regole fin lì | gli esempi e le sessioni casuali girano di nuovo a ogni passo, senza test da scrivere o mantenere |
| Il backend si può sostituire | la stessa specifica passa `sic verify` con backend in linguaggi diversi |
| Un difetto porta alla sua regola | ogni errore a runtime indica la riga della specifica, e `sic fix` porta un incidente a una riproduzione |
| L'applicazione è descritta in un posto solo | la specifica è lunga più o meno quanto il codice scritto direttamente, ma contiene solo regole ed esempi, e resta la stessa in qualunque linguaggio sia il codice |

Cosa non è ancora misurato, e potrebbe ripagare il prezzo:

- **progetti lunghi**, dove il codice scritto direttamente cresce e ogni modifica rischia di
  rompere una regola più vecchia;
- **regole dette in modo impreciso o cambiate spesso**, dove una specifica fa chiedere
  all'agente e gli esempi fissano la risposta;
- **riscrivere o portare il backend**, dove la specifica e il gate restano e si riscrive
  solo il codice.

## Come si misura

Un'applicazione viene costruita e poi cambiata con cinque richieste scritte con le parole di
una persona, ogni passo una nuova sessione di Claude Code senza interfaccia (`claude -p`).
Due progetti: un piccolo prestito di oggetti, e un'officina condivisa con molte regole che
si toccano, fatta per scoprire se scrivere il codice direttamente lascia difetti.

- **Due modi, il resto uguale**: stesso modello, harness, linguaggio e richieste. Il modo
  *siclang* la costruisce con SicLang e la sua skill; il modo *plain* scrive il codice
  direttamente.
- **Test di accettazione nascosti**, gli stessi per entrambi e mai mostrati all'agente,
  girano dopo ogni passo su tutto quello chiesto fin lì.
- **Le misure** vengono dal resoconto dell'harness (costo, token, turni) e dal tempo reale;
  tre esecuzioni per modo, la mediana.
- **La regola per leggere i difetti è stata fissata prima delle esecuzioni** (D57).

```bash
python3 tools/bench/run.py --arm siclang --run 1 --out ../siclang-bench
python3 tools/bench/run.py --arm plain --run 1 --out ../siclang-bench
python3 tools/bench/report.py ../siclang-bench
python3 tools/bench/run.py --project workshop --arm plain --run 1 --model haiku --out ../siclang-bench
python3 tools/bench/report.py ../siclang-bench --project workshop
```

Ogni progetto è una cartella di `tools/bench/projects/`: il suo brief, i suoi passi, i suoi
test nascosti e un'implementazione di riferimento che li passa (`tests/check_bench.py` lo
controlla). I dati grezzi di ogni giro sono in `tools/bench/results/`.

## Cosa ha abbassato il costo

Dalla prima misura (circa 2,7 volte scrivere il codice direttamente) all'ultima (circa 2,3
volte), il costo di SicLang è sceso di circa il 15%:

- **una skill autosufficiente**: tutto quello che serve all'agente in due riferimenti
  compatti, senza documentazione o progetti di esempio da leggere; la lettura è scesa da un
  terzo del costo a meno di un decimo;
- **output di `sic` più corto**: una riga quando un controllo passa, i fallimenti
  raggruppati per causa;
- **scritto per un agente** (D59): niente prosa o esempi tenuti solo per le persone, e solo
  gli esempi che servono al gate, controllati con `sic verify --mutants`; specifiche più
  corte di circa il 40%, con ogni mutante ancora catturato.

Cosa non l'ha abbassato, ed è stato tolto: leggere poco alla volta (più turni, ognuno dei
quali paga di nuovo tutta la conversazione), un sottoagente per il backend (il suo avvio
annullava il risparmio), chiedere i test del progetto (circa il 15% più caro) e un backend
che valuta l'IR (più grande, e più caro da scrivere delle modifiche che risparmia).

## Limiti

- Due applicazioni, con regole dette con precisione, tre esecuzioni per modo: i numeri
  valgono per questi casi.
- Le sessioni girano con il Claude Code della macchina; le skill installate per l'utente
  sono visibili a entrambi i modi allo stesso modo.
- Il costo è quello che l'harness riporta per i token usati, qualunque cosa paghi il piano.
- Fai girare le esecuzioni una dopo l'altra: gli agenti avviano e fermano server, e in
  parallelo uno può fermare la sessione di un altro.
