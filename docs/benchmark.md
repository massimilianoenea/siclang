# Benchmark: an agent with SicLang and without

Does an agent spend more or less when it builds an application with SicLang than when it
writes the code directly, and does it leave fewer defects? This page answers with measured
numbers, including where SicLang costs more. The benchmark is a tool of this repository
(`tools/bench/`), not of `sic`: `sic` never calls a model.

## In short

Every cost is relative to writing the code directly, with the same model, for the same work.

| | With SicLang, against writing the code directly |
| --- | --- |
| A whole application, built and then changed | about 2.3 times the cost (+130%) |
| The first build | about 3.6 times (+260%) |
| Each later change | about 2 times (+100%) |
| With a smaller model (Haiku) | up to about 9 times |
| Time | about 3 times |
| Defects the hidden tests find | none, in either arm |
| Wrong rules the checks catch | 100% with SicLang; none without, because writing the code directly leaves no test |

- **SicLang costs more, at every step.** The first build costs the most, because the agent
  learns the language and writes the specification before the code. Each change then costs
  about twice as much, because the agent changes two things (the specification and the
  code) and runs the gate.
- **The hidden tests do not tell the two arms apart.** With rules told precisely, today's
  models write them right without a specification, also when the rules touch each other.
- **What the price buys is what the code alone does not leave behind**: the rules written
  once, apart from the code, and a check that proves the code still follows them.

## What SicLang gives for its price

| What | How much |
| --- | --- |
| The rules are checked, not only written | the gate catches every wrong rule put into the specifications the agent wrote (100% of the mutants); its random sessions alone catch 92–98%, the examples alone about 80% |
| Every change is checked against all the rules so far | the examples and the random sessions run again at every step, with no test to write or keep |
| The backend can be replaced | the same specification passes `sic verify` with backends in different languages |
| A defect leads to its rule | every runtime error names the line of the specification, and `sic fix` takes an incident to a reproduction |
| The application is told in one place | the specification is about as long as the code written directly, but it holds only rules and examples, and stays the same whatever language the code is in |

What is not measured yet, and could make the price pay back:

- **long projects**, where code written directly grows and each change risks breaking an
  older rule;
- **rules told imprecisely or changed often**, where a specification makes the agent ask
  and the examples fix the answer;
- **rewriting or porting the backend**, where the specification and the gate are kept and
  only the code is written again.

## How it is measured

An application is built and then changed in five requests written in a person's words,
each step a new headless Claude Code session (`claude -p`). Two projects: a small lending
library, and a shared workshop with many rules that touch each other, made to find out
whether writing the code directly leaves defects.

- **Two arms, the rest equal**: same model, harness, language and requests. The *siclang*
  arm builds it with SicLang and its skill; the *plain* arm writes the code directly.
- **Hidden acceptance tests**, the same for both and never shown to the agent, run after
  every step on everything asked so far.
- **Measures** come from the harness's own report (cost, tokens, turns) and wall time;
  three runs per arm, the median.
- **The rule for reading the defects was fixed before the runs** (D57).

```bash
python3 tools/bench/run.py --arm siclang --run 1 --out ../siclang-bench
python3 tools/bench/run.py --arm plain --run 1 --out ../siclang-bench
python3 tools/bench/report.py ../siclang-bench
python3 tools/bench/run.py --project workshop --arm plain --run 1 --model haiku --out ../siclang-bench
python3 tools/bench/report.py ../siclang-bench --project workshop
```

Each project is a folder of `tools/bench/projects/`: its brief, its steps, its hidden tests
and a reference implementation that passes them (`tests/check_bench.py` checks it). The raw
data of every round is in `tools/bench/results/`.

## What lowered the cost

From the first measure (about 2.7 times writing the code directly) to the last (about 2.3
times), the cost of SicLang fell by about 15%:

- **a self-contained skill**: everything the agent needs in two compact references, with no
  documentation or example project to read; reading fell from a third of the cost to under
  a tenth;
- **shorter output from `sic`**: one line when a check passes, failures grouped by cause;
- **written for an agent** (D59): no prose or examples kept only for people, and only the
  examples the gate needs, checked with `sic verify --mutants`; specifications about 40%
  shorter, with every mutant still caught.

What did not lower it, and was dropped: reading little at a time (more turns, each paying
the whole conversation again), a subagent for the backend (its own start cancelled the
saving), asking for the project's own tests (about 15% dearer), and a backend that
evaluates the IR (larger, and dearer to write than the changes it saves).

## Limits

- Two applications, with rules told precisely, three runs per arm: the numbers hold for
  these cases.
- The sessions run with the machine's own Claude Code; skills installed for the user are
  visible to both arms alike.
- Cost is what the harness reports for the tokens used, whatever the plan pays.
- Run the runs one after another: the agents start and stop servers, and in parallel one can
  stop another's session.
