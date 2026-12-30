# Lessons for Dataset/Corpus Auditing (20-28)

## Index

- 20-23: vocabulary matching, content-based validation, substrings, JSON output
- 24-28: completeness, successive layers, broad rules, positive controls, windows

## 20. The verification tool must understand the user's vocabulary

Your corpus uses shorthand identifiers (`USR`, `AUTH`, `CFG`). The verifier
didn't know 58 of those 69 abbreviations -- and it didn't fail: **it resolved
to something else**. Asking for `USR` returned an unrelated match from the
database that happened to share the identifier.

The data was correct on both sides and they didn't touch. Before trusting a
verification chain, check that **the asker's vocabulary reaches the responder**;
it's the point nobody checks because both ends are individually correct.

## 21. Validate a mapping by its content, never by its name

When mapping abbreviations to sources, fuzzy resolution got the topic right and
the scope wrong: `RCFG` (**Config Registry**) resolved to the **Config Schema**
instead, and `SVC` (Service Layer) to its test suite. The names look similar;
the content doesn't.

The check that discriminates: fetch five items from the source and measure them
against the local ones with the same identifier. A crossed mapping gives overlap
0.01; a correct one, more than 0.55.

## 22. Substring matching crosses short identifiers with any word

Three identifiers pointed to unrelated sources:

```
API  -> "c(api)tal"         API Gateway     -> Capital Management module
SVC  -> "ser(svc)io"        Service Layer   -> Server Configuration
LOG  -> "cata(log)ue"       Logging         -> Product Catalogue
```

Verifying against the wrong source **doesn't fail: it confirms**. This is the
worst possible failure of a verification tool.

The fix is word-boundary matching:

```python
boundary = rf"(?<![a-z0-9]){re.escape(n)}(?![a-z0-9])"
```

## 23. The warning suppressed in `--json` mode is the one you need

The tool warned "could not resolve source" on screen, but the warning was
inside an `if not args.json` -- meaning it went silent precisely when the
programmatic caller asked, which is the only one that can't read the screen.

A machine mode needs the signal **in the data**, not in the console:

```json
{"source_resolved": false, "warning": "items are NOT filtered by source"}
```

Without that field, the auditor read an empty output as "all correct" and
declared all 69 sources complete.

## 24. Absence of an expected word does not measure completeness

Looking for how a module handles caching, the core module had no mention of
"cache" and I assumed it was truncated. It wasn't: that functionality lives in
a separate module. The core has 112 functions and the corpus had all of them.

A missing word measures **the expectations of the questioner**, not the state
of the data. What DOES measure it: checking continuity of identifiers against
the source -- if the source has item N and the local file doesn't, that's
verifiable.

## 25. Fixing one layer reveals the next

The most disorienting effect of a thorough cleanup, and it's worth expecting
rather than interpreting it as no progress.

When extracting the dataset, 312 deprecated items lost their "DEPRECATED" tag:
it stayed in the header and the body started with an orphan note. Since tools
read the body, none recognized them as deprecated.

After restoring that tag, **17 cross-references** appeared that had been there
all along: documents referencing items by identifier that pointed to deprecated
entries. A wrong mapping, invisible to all prior audits because the item existed
and the identifier was correct.

The chain ends; it's not a bottomless pit. The signal it's converging is not
that things stop appearing, but that **the next batch comes back as false
positives**.

## 26. A broad rule breaks more than it fixes

To fix the misattributed references, the temptation was a global find-replace.
Listing the affected identifiers revealed that most references with the
original prefix were **legitimate**. A broad rule would have broken dozens of
correct references to fix eleven.

The rule that works is double and checkable -- **deprecated in source A and
active in source B** -- with a second phase that only acts **within lists
already proven** by the first.

## 27. A new auditor returning zero must prove it can detect

The auditor for deprecated references returned 0 on its first pass. Could mean
two opposite things: the dataset is clean, or the detector doesn't detect. They
are distinguished by planting the known case:

```bash
printf 'Reference: module.deprecated_func() and core.old_method() handle this.\n' > _test/p.md
python3 tools/audit_deprecated.py     # Does it find them?
```

It found one of two. The one it missed was due to the orphan body issue --
and that led to lesson 25. **A zero without that test is not a result, it's an
assumption.**

## 28. Single-line window turns a warning into a false finding

The auditor flagged four references to deprecated items. All four were correct:
the corpus said on the **next line** "**deprecated** by v2.0 migration
(verified)... **Do not use**".

The filter looked only at the reference line. The context almost never fits
there -- the reference takes the whole line -- and lives in surrounding lines.
With +/-3 lines the four disappeared.
