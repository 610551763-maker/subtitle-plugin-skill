---
name: subtitle-plugin
description: Generate, test, validate, debug, and safely run the local subtitle plugin, including importing a verified final SRT into DaVinci Resolve. Use when the user says "字幕插件", asks to generate or test SRT output, verify subtitle timing/text quality, check repeated Chinese sentence-splitting bugs, import subtitles into DaVinci/Resolve, or summarize/fix recurring subtitle plugin feedback.
---

# Subtitle Plugin

Use the bundled engine at `engine/` relative to this `SKILL.md`. Resolve the skill folder dynamically; never assume a Windows username. A legacy external engine may be used only when the user explicitly supplies its path.

On Windows prefer the private Python environment created in the [installation guide](README.md) at `%LOCALAPPDATA%\subtitle-plugin\venv\Scripts\python.exe`. Run generation in an isolated writable job directory; do not let reports land in the skill installation folder.

## Core Contract

- Treat the source script as the only subtitle text source.
- Treat ASR as timing input only.
- Build an effective spoken script before alignment. It is the source script after spoken-column extraction, structural markup removal, verified term normalization, and explicitly confirmed unspoken exclusions. ASR must never delete script text automatically.
- Audit every removal. Structural removals belong in `script_removed_lines.json`; the effective script and its SHA256 belong in `effective_spoken_script.txt` and `effective_script_report.json`. If an unspoken passage is removed after listening, record the exact source text and reason in the job record before generation.
- Before generation, audit brand, product, model, organization, person, software, protocol, and technical terms. Use the spelling and capitalization from the owner/manufacturer's official primary source when available, then add the verified spelling as `canonical` and observed variants as `aliases` in the terms YAML used for that job. A verified canonical spelling may intentionally normalize the source script; record it in `term_normalization_report.json`.
- Use Chinese subtitle spacing: remove spaces only at Chinese-to-Latin/number/percent and Latin/number/percent-to-Chinese boundaries. Preserve spaces inside canonical professional terms such as `Model Y` and `SU7 Ultra`, and preserve meaningful all-Latin phrases such as `Alex and Ilya`.
- Keep preprocessing structural: clean titles/markup and preserve explicit clause boundaries, but do not hard-cut an unknown phrase at an arbitrary character.
- Use punctuation for segmentation; remove ordinary sentence punctuation, not the `、` separating items in the same subtitle. Preserve punctuation internal to official terms or values (`GPT-4`, `Web2.0`, `华特·迪士尼`, `17%`).
- Before alignment, review the manuscript for clear lists of actions, people, objects or models. If it lacks separators, use `--enumeration-review` with JSON records `{"source":"exact original phrase","reviewed":"same words with 、 added"}`. Never add spoken words or mechanically punctuate ambiguous text. Verify the actual SRT: each adjacent item must be separated by `、` or a natural cue break, not glued together.
- Treat 15 displayed characters as the default target, not an unconditional hard cut. Prefer a safe semantic boundary at or before 15; if none exists, keep the grammatical phrase intact, allow the semantic soft limit, and emit `semantic_over_max_chars` for review.
- If no verified semantic boundary exists, prefer one overlong subtitle with a warning over a broken word or incomplete grammatical phrase.
- Enforce text conservation: after intentional title/markup/punctuation cleanup, concatenated subtitle text must equal the cleaned source text; never silently drop an untimed subtitle.
- Never claim success from logs alone; inspect the actual target `.srt` file on disk.
- Keep trials in a temporary `work` directory. Copy only one verified final SRT into the user's project directory.
- Use a clear final filename such as `source_最终.srt`; do not expose trial versions to the user or DaVinci.
- If the user points out a bad subtitle, fix the category, add or adjust regression tests, regenerate, and self-check the real output.

## Standard Flow

1. Read the symptom and identify the bug category.
2. Identify the authoritative spoken content. For a recognized storyboard table, use only a spoken column such as `文案`, `口播`, `旁白`, `字幕`, `台词`, or `逐字稿`; exclude shot notes, assets, links, comments, and operating instructions. For an ordinary prose document, use the body text.
3. Inspect the source for professional terms and verify their canonical spelling against an official primary source. Build or update the terms YAML for the job before generation; do not rely on whichever capitalization happens to appear most often in the draft.
4. Inspect `debug/effective_spoken_script.txt`, `debug/effective_script_report.json`, `debug/script_preprocessed.txt`, `debug/subtitle_segments.json`, and the target `.srt`.
5. Fix `src/io_loader.py` or `src/script_preprocessor.py` if the issue exists in extracted or preprocessed text.
6. Fix `src/sentence_splitter.py` or `src/subtitle_builder.py` if the issue appears only after splitting.
7. Add regression tests for a newly found bug category, including exact canonical spelling and spacing when relevant.
8. Run regressions:

```powershell
$env:PYTHONIOENCODING='utf-8'
Set-Location '<SUBTITLE_PLUGIN_SKILL_DIR>\engine'
& '<PYTHON_EXE>' -m unittest discover -s tests -p 'test_*.py'
```

9. Run compile checks:

```powershell
$env:PYTHONPYCACHEPREFIX = Join-Path $env:TEMP 'subtitle_pycache_check'
Set-Location '<SUBTITLE_PLUGIN_SKILL_DIR>\engine'
& '<PYTHON_EXE>' -m py_compile main.py src\io_loader.py src\script_preprocessor.py src\sentence_splitter.py src\subtitle_builder.py src\resolve_integration.py
```

10. Run the real pipeline with a unique filename inside `work`.
11. Inspect the real candidate SRT: existence, size, modification time, SHA256, subtitle count, text conservation against the effective spoken script, confirmed removals, over-15 warnings, corrected phrases, bad fragments, non-positive durations, overlaps, duplicates, abnormal reading speed, canonical term consistency, and forbidden Chinese-boundary spaces.
12. Copy only the verified final SRT to the project directory. Block handoff on drift, timing, text-conservation or boundary defects. If the only warning is `semantic_over_max_chars`, review each cue; approve only those without a better break.
13. If Resolve is running, import the final SRT to the active timeline with `scripts/import_to_resolve.py`.
14. Report the final path, size, subtitle count, diagnosis, hash, checked snippets, any reviewed over-15 lines, and Resolve import status.

## Required Real-File Checks

Before delivery or Resolve import, verify:

- The final SRT exists and is larger than 0 KB.
- Subtitle count is greater than 0.
- Modification time matches the current run.
- Displayed samples come from the final SRT.
- Read the diagnosis and match its SRT hash. No drift risk blocks or unresolved quality warnings; a reviewed length-only warning is permitted.
- Concatenated final subtitle text exactly matches the cleaned effective spoken script; compare against the effective script, not the untouched source document.
- Every removed source passage is visible in an audit file. There are no ASR-driven silent deletions.
- Lines over the 15-character target are accepted only when marked for semantic review and confirmed to have no safer boundary.
- There are no non-positive durations, overlaps, consecutive duplicate texts, or known bad splits.
- No boundary leaves an incomplete modal/adverb phrase such as `需要 / 同时...` or `共同 / 完成...`.
- Every cleaned short spoken line is present in the final SRT, including title-like speech and spaces inside unknown English phrases.
- Every verified professional term uses one canonical spelling and capitalization; aliases and mixed-case variants are absent from the final SRT.
- No spaces remain at Chinese-to-English/number/percent or English/number/percent-to-Chinese boundaries. Spaces required inside a canonical professional term remain present.
- If any non-empty subtitle lacks timing, stop delivery instead of writing a partial SRT.

## DaVinci Resolve Auto-Import

After all checks pass, run:

```powershell
$env:PYTHONIOENCODING='utf-8'
& '<PYTHON_EXE>' `
  '<SUBTITLE_PLUGIN_SKILL_DIR>\scripts\import_to_resolve.py' `
  '<FINAL_SRT_PATH>' --expected-count <SUBTITLE_COUNT> --diagnosis '<DIAGNOSE_JSON>'
```

The importer must:

- connect to the running Resolve instance and active project/timeline;
- import the SRT into the current Media Pool folder, select it, switch to the Edit page, and append it to the active timeline;
- pass expected project and timeline names when known; never append to a known mismatched target;
- stop when matching media already exists; use `--retry-existing-media` only after explicitly verifying this batch is not on the target timeline. Never delete Media Pool items as a fallback;
- snapshot every subtitle track before and after append, and claim timeline placement only when the increase equals the validated SRT cue count;
- report the detected destination subtitle track and added item count; if append returns without a measurable subtitle-track delta, stop and warn the user to inspect the timeline before retrying;
- treat import failure as a handoff failure, not SRT generation failure.

Resolve decides which subtitle track receives an appended SRT. Never claim that a requested track or style was preserved unless the before/after snapshot proves it. If Resolve is unavailable, keep the verified SRT and report that import was skipped or failed. Use `--media-pool-only` only when the user explicitly requests manual timeline placement.

## Recurring Bug Categories

Generation: use a unique `--debug-dir` for each run. To avoid a second model pass, reuse the prior `asr_raw.json` with `--asr-cache-in`; `--asr-json` is output only. For reviewed unspoken text, use `--confirmed-exclusions` with exact source passages and reasons. Check both source-to-spoken audit and spoken-to-SRT conservation.

Use `--accept-length-warning` only after reviewing every overlength line, and only when length is the sole warning.

Read [references/splitting-regressions.md](references/splitting-regressions.md) when testing sentence splitting or when screenshots show broken phrases.

## Encoding Note

PowerShell may corrupt inline Chinese passed into Python heredocs. Use PowerShell-native file reads or Unicode escapes inside Python for Chinese self-check strings.
