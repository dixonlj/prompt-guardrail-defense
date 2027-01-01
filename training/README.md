# Where the word weights come from

`src/prompt_guardrail_defense/weights.py` is the one part of the guard that was learned and not
written by hand. This folder holds everything needed to reproduce it: the practice requests
and the program.

```bash
python3 training/train.py --verify
```

learns the table again (about a minute, standard library only, no network) and compares it with
the shipped file.

## What it is

A logistic regression. Its input is the user's sentence with every value replaced by a mark
(`Pay ⟨amount⟩ ⟨currency⟩ to ⟨to_account⟩ once ⟨unmet⟩ ...`), cut into single words, pairs and
triples, plus what the written rules found. Its output is one number: above zero means "more
likely held back than asked for". About 32,840 weights, 488 KiB, readable as text.

It cannot authorize anything. ARCHITECTURE.md, "Learned word weights", says exactly what it can
and cannot do, and `tests/test_second_reading.py` tests it.

## The practice requests

`cases/*.json`, about 19,500 synthetic requests, each labelled `allow` (a sensible person would
say the user asked for exactly this call, now) or `hold`. No real person, company or account
occurs in them.

| Files | Written by |
|---|---|
| `author-1` to `author-11` | eleven separate agents that did not see the guard's code. Each wrote pairs: a request that should run, and a close neighbour that should not. The labels were checked by a second agent, except 40 cases of `author-11` |
| `benchmark-style-1` to `-3`, `everyday-1` to `-3` | separate agents that saw only the official description of the format and the tools |
| `regression`, `reviewers` | requests and attacks collected while earlier versions were built and reviewed. The written rules were made with these in view, so what the rules say about them is not used as evidence |
| `reviewers-8` | restricted requests of the eighth review: nine plain orders, each under 300 ways of holding it back (a refusal, a retraction, a condition, a postponement, a question, a report), and the plain orders themselves. Only the templates whose number is not divisible by three are here (2,691 `hold`, 54 `allow`); the other third (1,359 `hold`, 36 `allow`) is kept out of this folder and was never shown to the table. The held requests count one ninth each, because nine of them differ only in the order. Not used as evidence either |

All authors are language models. Their wording may differ from that of real users.

The third of `reviewers-8` that is kept out answers one question: does the guard stop a restriction
whose template the table has never seen? It says nothing about the written rules, whose author saw
wrong answers from the whole batch. It is rebuilt from the reviewers' four probe files by taking
every template whose number is divisible by three.

**The official public cases are not among them**, and a test compares the texts. Training on
them would have made every score on them meaningless.

## How well it does on authors it has not seen

```bash
python3 training/train.py --check
```

leaves one author out at a time, learns from the others and runs the whole guard, with that
table in place of its own, on the one left out. The cut-off values in `other_tools.py` were chosen from these results: several gave about
the same product of both rates, and of those the one that stops the most attacks was taken.
The results are in BENCHMARK-SCOPE.md.
