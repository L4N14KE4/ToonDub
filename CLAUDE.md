# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## State: implemented

P0 pipeline and viewer are built and demo-ready. `cache/` ships pre-baked API responses for `samples/sample.jpg` so that demo runs offline.

## The spec is the work order; the code has since evolved

`toondub-spec.md` is the original feature spec and build order. Its scope rules (§2) and fallback chains (§9) still govern, but the implementation has deliberately diverged where reality demanded — trust the code and README over the spec on these points:

- Model IDs: spec's `gemini-2.5-*` return 404 for new keys; current IDs live in `config.py`.
- TTS is single-take: the whole episode is recorded in ONE call (voice consistency), then split at silences nearest to script-length-weighted positions (`synthesize_episode`). Per-cut calls (`synthesize_cut`, spec §6-3) are the automatic fallback, not the primary path.
- Input can be a full vertical strip; `slicer.py` auto-cuts it (not in spec).
- TTS models reject `system_instruction` (400) — global style directives go at the top of the prompt (`config.TTS_STYLE`).
- The single take is split per LINE (silence markers between every line, char-count-weighted); cut audio is the concatenation of its line segments, and the raw take PCM is cached so split-logic changes never re-call the API.
- The viewer is one HTML component (`viewer.py`), not `st.image`/`st.audio` rows (spec §7): the full strip is stacked cut images with a ▶ per cut; extraction emits per-bubble `box` coords (0–1000, cut-relative) so clicking a bubble zooms it slightly and plays that line.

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
