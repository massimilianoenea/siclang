# Benchmark: an agent with SicLang and without

Does SicLang make an agent spend more or fewer tokens, and work faster or slower, than
writing the code directly? This page answers with measured numbers, including where SicLang
costs more. The benchmark is a tool of this repository (`tools/bench/`), not of `sic`: `sic`
never calls a model.

## In short

The latest measures, Claude Sonnet, three runs per arm; the median, and the range in
brackets. Cost is a percentage of what writing the code directly costs for the same work
with the same model (100%).

| | Writing the code directly | With SicLang |
| --- | --- | --- |
| Lending library, six steps: cost per run | 100% (98–104%) | 231% (215–233%) |
| Lending library: first build | 100% | 362% |
| Lending library: each later change | 100% | 200% |
| Lending library: hidden tests at the end | 64/64 in every run | 64/64, 62/64, 64/64 |
| Workshop, with Haiku: cost per run | 100% (91–136%) | 877% (345–1045%) |
| Workshop: defects left | 0 in every run | 0 in every run |
| What the agent leaves besides the code | nothing: no test, no statement of the rules | a specification of 13,300–14,800 characters with 27 examples, which `sic verify` runs on every change |
| Share of wrong rules (mutants) the checks catch | no check is left to run | 100% |

- **SicLang costs about 2.3 times as much**, down from 2.7 at the first measure. The first
  build explains about a third of the gap; each change then costs about twice as much,
  because the agent changes two things (the specification and the code) and runs the gate.
- **The hidden tests do not tell the two arms apart.** With rules told precisely, today's
  models write them right without a specification, also when the rules touch each other.
- **What the price buys is what the code alone does not leave behind**: the rules written
  once, apart from the code, and a check that proves the code still follows them. Writing
  the code directly leaves 11,000–12,000 characters of code and no test; the next change,
  or the next agent, has only the code to know what the application must do.

## What SicLang gives for its price

Each point is measured on this repository; the last column says where.

| What | How much | Where it is measured |
| --- | --- | --- |
| The rules are checked, not only written | the gate catches every mutant of the specifications the agent wrote (100%); its random sessions alone catch 92–98%, the examples alone about 80% | `sic verify --mutants` on the runs above |
| Every change is checked against all the rules so far | the 27 examples and the random sessions run again at every step, with no test to write or keep | the six steps of the lending library |
| The backend can be replaced | the same specification passes `sic verify` with a backend in TypeScript and one in Python | `examples/shopping-list`, `examples/meeting-rooms` |
| A defect leads to its rule | every runtime error names the line of the specification, and `sic fix` takes an incident to a reproduction | [Auto-fix](autofix.md) |
| The application is told in one place | the specification is about as long as the code written directly (13,300–14,800 characters against 10,700–12,200), but it holds only rules and examples, and stays the same whatever language the code is in | the runs above |

What is not measured yet, and could make the price pay back:

- **long projects**, where code written directly grows and each change risks breaking an
  older rule: six steps are too few to see it;
- **rules told imprecisely or changed often**, where a specification makes the agent ask
  and the examples fix the answer;
- **rewriting or porting the backend**, where the specification and the gate are kept and
  only the code is written again.

## How it is measured

The same small application (a lending library for an office: users, items, loans) is built
and then changed in five requests written in a person's words: due dates and overdue loans,
what librarians may see and do, a limit that changes, reservations with a 48-hour window, and
a bug report. Each step is one headless Claude Code session (`claude -p`), new for each step.

- **Two arms, the rest equal**: same model, harness, language (Python, standard library
  only) and requests. The *siclang* arm builds it with SicLang and its skill; the *plain* arm
  writes the code directly.
- **Hidden acceptance tests**, the same for both and never shown to the agent: 64 black-box
  checks through the HTTP API the requests fix (`tools/bench/projects/library/accept.py`). After each step,
  the tests of every step so far run against the application.
- **Measures** come from the harness's own report: cost, input tokens (with the cache),
  output tokens, turns; and wall time. Cost is given as a percentage of the median cost of
writing the code directly, for the same steps and the same model (100%).

```bash
python3 tools/bench/run.py --arm siclang --run 1 --out ../siclang-bench
python3 tools/bench/run.py --arm plain --run 1 --out ../siclang-bench
python3 tools/bench/report.py ../siclang-bench
python3 tools/bench/run.py --project workshop --arm plain --run 1 --model haiku --out ../siclang-bench
python3 tools/bench/report.py ../siclang-bench --project workshop
```

Each project is a folder of `tools/bench/projects/`: its brief, its steps, its hidden tests
and a reference implementation that passes them (`tests/check_bench.py` checks it).

## Results

December 7, 2026, Claude Sonnet, 3 runs per arm. The median, and the range across runs in
brackets. Raw data: `tools/bench/results/2026-12-07-sonnet.json`.

| Step | Arm | Runs | Cost (directly = 100%) | Output tokens | Input tokens (k) | Time (s) | Turns | Tests passed |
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

In total, over the six steps:

| Arm | Runs | Cost (directly = 100%) | Output tokens | Input tokens (k) | Time (min) | Turns | Tests at the end |
| --- | --- | --- | --- | --- | --- | --- | --- |
| siclang | 3 | 271% (254–273%) | 63,356 (57,797–63,530) | 5,976 (5,755–6,452) | 9.1 (8.7–9.1) | 107 (107–113) | 64/64, 64/64, 64/64 |
| plain | 3 | 100% (98–104%) | 23,855 (22,351–24,260) | 1,510 (1,430–1,616) | 3.1 (3.0–3.2) | 38 (38–40) | 64/64, 64/64, 64/64 |

## What it says

- **On this application SicLang costs more**: at this first measure about 2.7 times the cost and tokens and 3 times
  the time, on every step and in every run. The first build costs the most (5 times): the
  agent writes the specification and its examples, then the backend, then runs `sic test` and
  `sic verify` until they pass. Each change then costs about twice as much.
- **It gave nothing back that the tests could see**: both arms passed every hidden test after
  every step, in every run. The application is small, its rules are told precisely, and
  Sonnet writes them right first time without help.
- So this measures the price of SicLang, not its benefit: an application where writing it
  directly leaves defects is needed to see whether the specification and the gate pay that
  price back. The next measure is the third project, larger and with rules less obvious.

## Trying to make it cheaper

A trace of a whole first build showed where the cost comes from: each turn sends the whole
conversation again, about 38k tokens before the agent reads anything, and the first build
takes about 30 turns. `sic`'s own output is small (about 3k characters for `sic check`,
`sic test` and `sic verify` on meeting-rooms). Two rounds of three runs tried to lower it
through the skill and the language:

| Round | What the skill said | Cost per run (directly = 100%) | Turns per run | Tests at the end |
| --- | --- | --- | --- | --- |
| before | the first skill | 271% (254–273%) | 107 (107–113) | 64/64, 64/64, 64/64 |
| 1 | read little and `grep`; copy the runtime; `like:` | 291% (286–326%) | 119 (115–135) | 64/64, 64/64, 64/64 |
| 2 | few turns: read at the start in one command | 287% (one whole run) | 111 (one whole run) | 64/64, 55/64, 64/64 |

- Round 1 cost more: reading little, one `grep` at a time, spread the same reading over
  more turns, and each turn costs the whole conversation again.
- Round 2 brought the turns back to where they were, not below. Two of its sessions (step 5
  of runs 2 and 3) were stopped from outside while the three runs went in parallel, most
  likely by another run's agent stopping servers: they report no cost, and run 2 ends at
  55/64. Without step 5 the runs cost 3% less, 9% more and 20% more than before.
- So neither round lowered the cost beyond the spread between runs. The price is in the
  work itself: learning the language, writing the specification with its examples, then
  the backend, then running the checks until they pass. The skill went back to what it
  said before the rounds, since its advice saved nothing and was more text to read; the
  language keeps `like:` (D56), which shortens what a person reviews even where it saves
  no tokens.

Raw data: `tools/bench/results/2026-12-07-sonnet-cheaper.json`.

### A self-contained skill

A trace of the first build showed that a third of its cost was reading: the skill sent the
agent to the documentation and to the example projects, and it read them whole, the
examples' backend included, in a language the project may not use. The skill now holds
everything the agent needs, in two compact references (the syntax and the backend's
contract, with no example code), and tells it to read nothing else. The first build only,
Sonnet, three runs per round:

| Round | What the skill said | Cost per run (directly = 100%) | Turns per run | Tests at the end |
| --- | --- | --- | --- | --- |
| before | the first skill | 493% (440–613%) | 29 (26–40) | 30/30, 30/30, 30/30 |
| 1 | the two references; the backend written by a subagent | 487% (453–500%) | not comparable | 30/30, 30/30, 30/30 |
| 2 | the two references, one agent, the rules round 1 found by trial | 460% (420–473%) | 21 (20–21) | 30/30, 30/30, 30/30 |

- Reading fell from about a third of the cost to under a tenth. Writing grew: without an
  example to copy, the agent writes the runtime itself, which a project in a language with
  no example would have done anyway.
- In round 1 the subagent's own start (the harness's instructions again) cost about 15%
  and cancelled the saving. Round 2 drops it, and adds to the references the rules round 1
  had found by failing checks (records have no `id`, `given` only creates, patterns use
  ASCII digits and match the whole text, `NaN` is not JSON).
- Round 2 costs a little less with fewer turns, within the spread of the runs before.

Then the whole application, the six steps, with round 2's skill, `sic`'s shorter output
(#76) and the gate's own requests compared only for failing (D58), three runs:

| Round | Cost per run (directly = 100%) | Turns per run | Time per run (min) | Tests at the end |
| --- | --- | --- | --- | --- |
| before | 271% (254–273%) | 107 (107–113) | not measured | 64/64, 64/64, 64/64 |
| after | 247% (245–289%) | 95 (91–107) | 9.7 (7.8–10.2) | 64/64, 64/64, 64/64 |

- Every hidden test passed at every step of every run: without example projects to read,
  the agent changes an existing application as well as before.
- The whole application costs about 9% less and takes about 11% fewer turns: less than the
  spread between runs, so a direction, not a proof.

Then D59: the skill writes for an agent (no prose or examples kept only for people, the
examples the gate needs checked with `sic verify --mutants`, references read only when
needed). Three runs of the six steps:

| Round | Cost per run (directly = 100%) | Turns per run | Specification (characters) | Tests at the end |
| --- | --- | --- | --- | --- |
| before D59 | 247% (245–289%) | 95 (91–107) | about 23,000 | 64/64, 64/64, 64/64 |
| D59 | 231% (215–233%) | 95 (89–98) | 13,300–14,800 | 64/64, 62/64, 64/64 |

- The specifications are about 40% shorter (27 examples instead of 39), and the gate
  catches all of their mutants (100%, against 99% before).
- One run left two hidden tests failing from step 2 on: the HTTP server answered 500
  instead of 409 for the new error `has_overdue`, missing from a table of statuses kept by
  hand. `sic verify` does not see the transport; the skill now asks to take the errors from
  the IR.
- SicLang now costs about 2.3 times writing the code directly, against 2.7 at the first
  measure.

A last round tried two more changes to the skill together: the gates and the tries of the
transport in one command each, and a backend written as an evaluator of the IR, so that
changes to the specification would need no change to it. Three runs: 260% (225–284%)
and 103 turns (96–130) per run, 64/64 in every run. Dearer than D59: the evaluator is
larger (29,000–33,000 characters) and costs more to write and to fix than the changes it
saves within six steps. The skill did not take these changes.

Raw data: `tools/bench/results/2026-12-08-lean-skill.json`.

## The second project: where writing it directly should leave defects

The lending library measured SicLang's price, not its benefit: both arms passed every test.
The second project, `workshop`, is made to find out whether SicLang avoids defects where the
code written directly leaves them
([#71](https://github.com/massimilianoenea/siclang/issues/71)). It is a shared workshop where
members book machines by the quarter hour and pay with credits, with many rules that touch
each other: slots on the quarter hour, overlaps of machines and of people, a cost rounded up
once with evening quarters at double rate, refunds by notice, staff cancellations,
maintenance that cancels bookings, training that must still be valid when a booking ends, a
weekly cap counted by the week a booking starts in. Six steps change them, the last one
people's bug reports. Its 105 hidden tests catch each of 19 defects typical of these rules,
put one at a time into the reference implementation. It runs with Sonnet and with Haiku,
three runs per arm.

The rule for reading the result was fixed before the runs (D57). Defects left are the hidden
tests failing at the end of each step, summed over the six steps; per arm and model, the
median of the three runs.

| Result | When |
| --- | --- |
| SicLang pays back | for at least one model, the siclang arm's worst run leaves fewer defects than the plain arm's median run |
| Stop and rethink the project | for both models, the plain arm's median leaves no more defects than the siclang arm's |
| Inconclusive | anything else: three more runs per arm on the model where it is close, then the same rule |

### What it measured

December 7, 2026, three runs per arm; the median, and the range across runs in brackets. Raw
data: `tools/bench/results/2026-12-07-workshop.json`.

| Model | Arm | Runs | Cost (directly = 100%) | Time (min) | Turns | Tests at the end | Defects left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku | siclang | 3 | 877% (345–1045%) | 31.6 (15.9–37.7) | 231 (139–265) | 105/105 in every run | 0, 0, 0 |
| Haiku | plain | 3 | 100% (91–136%) | 11.4 (10.2–12.0) | 101 (99–124) | 105/105 in every run | 0, 0, 0 |
| Sonnet | plain | 3 | 100% (94–102%) | 3.9 (3.6–15.2) | 33 (26–38) | 105/105 in every run | 0, 0, 0 |

- **Both arms left no defect, with both models**: every hidden test passed at the end of
  every step, in every run, also with Haiku writing the code directly.
- The siclang arm did not run with Sonnet: once the plain arm leaves no defect, the siclang
  arm cannot leave fewer, and the rule's answer for that model is already given.
- With Haiku SicLang cost about 9 times as much and took about 3 times as long.
- **By the rule fixed before the runs, the result is: stop and rethink the project** (D57).
  On rules told precisely, however many and however much they touch each other, today's
  models write them right without a specification, and the hidden tests cannot tell the
  two arms apart.

## Limits

- One application, one model (Sonnet), three runs per arm: the numbers hold for this case.
- The sessions run with the machine's own Claude Code; skills installed for the user are
  visible to both arms alike.
- Cost is what the harness reports for the tokens used, whatever the plan pays.
- Run the runs one after another: the agents start and stop servers, and in parallel one can
  stop another's session.
