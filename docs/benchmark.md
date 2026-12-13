# Benchmark: an agent with SicLang and without

What does an agent deliver when it builds an application with SicLang, and what does it
cost compared with writing the code directly? This page answers with measured numbers. The
benchmark is a tool of this repository (`tools/bench/`), not of `sic`: `sic` never calls a
model.

## In short

With SicLang an agent delivers the same working application, and with it what code written
directly never leaves behind: the application's rules written once, apart from the code,
and a gate that proves at every change that the code still follows all of them.

| | Writing the code directly | With SicLang |
| --- | --- | --- |
| The application passes every acceptance test | yes | yes |
| The rules are written down, apart from the code | no | yes |
| The documentation is always in step with the code | no: it is a separate text that ages | yes: the specification is the documentation, and the code is proven against it |
| Tests the project keeps | none | the examples of the specification and random sessions against its reference interpreter |
| Wrong rules the checks catch | none: there is nothing left to run | 100% |
| Every change checked against all the rules so far | no | yes, automatically |
| The backend can be rewritten in another language and checked against the same rules | no | yes |
| An error in production leads to its rule | no | yes, to the line of the specification |
| Cost of the agent's work | 100% | about 230% today, and falling |

**The cost, honestly.** Writing the specification and running the gate is work the agent
does on top of the code, so SicLang costs more today: about 2.3 times for a whole
application, about 3.6 times for the first build (the agent learns the language and writes
the specification before the code), about 2 times for each later change. The cost is being
optimized: it has already fallen by about 15% since the first measure, and the work to
lower it further goes on.

## What SicLang gives for its price

| What | How much |
| --- | --- |
| The rules are checked, not only written | the gate catches every wrong rule put into the specifications the agent wrote (100% of the mutants); its random sessions alone catch 92–98%, the examples alone about 80% |
| Every change is checked against all the rules so far | the examples and the random sessions run again at every step, with no test to write or keep |
| The backend can be replaced | the same specification passes `sic verify` with backends in different languages |
| A defect leads to its rule | every runtime error names the line of the specification, and `sic fix` takes an incident to a reproduction |
| One source, three views | the specification is at once the rules, the documentation and the tests; the code is proven against it, so none of them drifts from the others; it stays the same whatever language the code is in |

Where this matters most:

- **long-lived projects**, where code written directly grows and each change risks breaking
  an older rule that nothing checks any more;
- **rules that change often or arrive imprecise**, where a specification makes the agent ask
  and the examples fix the answer;
- **rewriting or porting the backend**, where the specification and the gate are kept and
  only the code is written again;
- **handing the project to another agent or team**, which finds the rules written down and
  a gate that tells it at once if it broke one.

## How it is measured

An application is built and then changed in five requests written in a person's words,
each step a new headless Claude Code session (`claude -p`). Two projects: a small lending
library, and a shared workshop with many rules that touch each other.

- **Two arms, the rest equal**: same model, harness, language and requests. The *siclang*
  arm builds it with SicLang and its skill; the *plain* arm writes the code directly.
- **Hidden acceptance tests**, the same for both and never shown to the agent, run after
  every step on everything asked so far.
- **Measures** come from the harness's own report (cost, tokens, turns) and wall time;
  three runs per arm, the median.
- **A quick measure** tries a change in minutes, before a full round confirms it: it starts
  from a seed (the project as an agent left it after step 4) and runs only step 5, three
  times.

```bash
python3 tools/bench/run.py --arm siclang --run 1 --out ../siclang-bench
python3 tools/bench/run.py --arm plain --run 1 --out ../siclang-bench
python3 tools/bench/report.py ../siclang-bench
python3 tools/bench/run.py --project workshop --arm plain --run 1 --model haiku --out ../siclang-bench
python3 tools/bench/report.py ../siclang-bench --project workshop
python3 tools/bench/run.py --arm siclang --run q1 --seed siclang-4 --out ../siclang-quick
```

Each project is a folder of `tools/bench/projects/`: its brief, its steps, its hidden tests
and a reference implementation that passes them (`tests/check_bench.py` checks it). The raw
data of every round is in `tools/bench/results/`.

## Making it cheaper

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
evaluates the IR (larger, and dearer to write than the changes it saves). Telling the
agent to test by hand only what the driver does not reach, or to start a change with a
single read, changed nothing measurable either: the agent kept its habits.

## Limits

- Two applications, with rules told precisely, three runs per arm: the numbers hold for
  these cases.
- The sessions run with the machine's own Claude Code; skills installed for the user are
  visible to both arms alike.
- Cost is what the harness reports for the tokens used, whatever the plan pays.
- Run the runs one after another: the agents start and stop servers, and in parallel one can
  stop another's session.
