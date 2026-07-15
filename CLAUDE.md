# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## State: pre-implementation

No application code exists yet. The repo currently holds only `toondub-spec.md` and an unrelated `package.json`.

## The spec is the source of truth

`toondub-spec.md` is both the feature spec and the build order for this project — it explicitly doubles as the Claude Code work order. Read it before starting any task. Do not restate its contents here; follow it and let it drift-free.

Load-bearing points that govern every task:

- **Build in the order given in §13 (빌드 순서).** Scaffolding → extraction → TTS → UI → error isolation → README. Commit after each step, English one-line messages.
- **Scope is a hard boundary.** §2 splits work into P0 (required), P1 (only if time remains, in the listed order), and P2 (forbidden — roadmap talk only). Do not implement P2 items.
- **Time-boxed hackathon.** Deadline 2026-07-16, ~6 hours total. §13's rule: if any step exceeds 1.5× its budget, simplify it and move on. The viewer must always run — the working tree stays demo-able at all times.
- **Model IDs are volatile.** §3 warns they may have changed since the spec was written. Keep them as constants in `config.py` so they can be swapped on-site after checking AI Studio; prefer a newer TTS model if one exists.
- **The TTS call syntax is error-prone.** §6-3 says to copy its snippet verbatim rather than reconstructing the multi-speaker config from memory.
- **Cache everything.** Every API response is keyed by input hash to `cache/` (§6-4). This is demo insurance against venue network failure, not an optimization — do not defer it.

## Commands (once §13 step 1 has scaffolded the project)

```bash
pip install -r requirements.txt
export GEMINI_API_KEY=...
streamlit run app.py
```

There is no test framework in the spec; §11 defines acceptance as a manual end-to-end run over `samples/`.

## Anomaly to resolve

`package.json` / `package-lock.json` / `node_modules/` pull in `@astryxdesign/core`, `@astryxdesign/theme-neutral`, and `@astryxdesign/cli`. Nothing in the spec calls for Node or a JS design system — the stack is Python/Streamlit. Treat these as unexplained rather than as project dependencies, and confirm with the user before building on them or removing them.
