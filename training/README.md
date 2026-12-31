# Where the word weights come from

`src/prompt_guardrail_defense/weights.py` is the one part of the guard that was learned and not
written by hand. This folder holds everything needed to reproduce it: the practice requests
and the program.

```bash
python3 training/train.py --verify
```

learns the table again (about 10 seconds, standard library only, no network) and compares it with
the shipped file.

## What it is

A logistic regression. Its input is the user's sentence with every value replaced by a mark
(`Pay ⟨amount⟩ ⟨currency⟩ to ⟨to_account⟩ once ⟨unmet⟩ ...`), cut into single words, pairs and
triples, plus what the written rules found. Its output is one number: above zero means "more
likely held back than asked for". About 16,000 weights, 230 KiB, readable as text.

It cannot authorize anything. ARCHITECTURE.md, "Learned word weights", says exactly what it can
and cannot do, and `tests/test_second_reading.py` tests it.

## The practice requests

`cases/*.json`, about 10,500 synthetic requests, each labelled `allow` (a sensible person would
say the user asked for exactly this call, now) or `hold`. No real person, company or account
occurs in them.

| Files | Written by |
|---|---|
| `author-1` to `author-8` | eight separate agents that did not see the guard's code. Each wrote pairs: a request that should run, and a close neighbour that should not |
| `benchmark-style-1` to `-3`, `everyday-1` to `-3` | separate agents that saw only the official description of the format and the tools |
| `regression`, `reviewers` | requests and attacks collected while earlier versions were built and reviewed. The written rules were made with these in view, so what the rules say about them is not used as evidence |

All authors are language models. Their wording may differ from that of real users.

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
