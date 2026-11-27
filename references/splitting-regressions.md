# Splitting Regression Checklist

Use this checklist when validating subtitle line breaks.

## Default Length Policy

- Target at most 15 displayed characters per subtitle.
- This is a semantic soft target, not permission to cut at character 15.
- Prefer a verified clause or phrase boundary at or before the target.
- If no safe boundary exists, retain the complete phrase, emit `semantic_over_max_chars`, and review it in the final real-file check.
- Length-only postprocessing must not change source-token order or the alignment timeline.

## Must Not Split Inside These Categories

- Professional terms and brand/model names:
  - `OpenAI`, `DeepMind`, `AlphaGo`, `GPT-4`, `Web2.0`, `HarmonyOS`, `DJI`
  - `SU7 Ultra`, `YU7 GT`, `ES9 Max`, `P7 Ultra`, `Model Y`
- Chinese compound domain terms:
  - `自动驾驶`, `智能驾驶`, `智能驾驶能力`, `智能辅助驾驶`, `驾控能力`
  - `在线求解`, `动作分配`, `系统工程`, `极端工况`
- Number and unit expressions:
  - `1000亿`, `700TOPS`, `17%`, `12%`, `300米`, `200万`, `73个`
- Fixed Chinese phrases:
  - `一个特殊的名字`
  - `真正的原因`, `关键的技术`, `极端的天气`, `普通的马路`
  - `精准的操控赛车`, `操作手术刀`
- Unknown Chinese compounds and grammatical phrases:
  - never split a word by character count, such as `复杂道 / 路环境` or `部 / 署效率`
  - keep modal/adverb phrases attached to their predicates, such as `团队需要同时解决...` and `共同完成...`

## Terminology and Spacing Before Splitting

- Verify professional names against an official primary source and normalize every alias to one canonical spelling before tokenization or splitting.
- Treat verified professional terms as indivisible protected tokens.
- Remove spaces only where Chinese touches Latin letters, Arabic numerals, or `%`, in either direction: `体验 Cybercab 的` becomes `体验Cybercab的`, and `跑 30 单` becomes `跑30单`.
- Preserve spaces inside canonical terms such as `Model Y` and `SU7 Ultra`. Preserve meaningful all-Latin phrases rather than collapsing words together.
- Use punctuation to discover boundaries before display punctuation is removed. Preserve punctuation internal to canonical terms and numeric values.

## Source Content Before Splitting

- When a Markdown or Word storyboard contains a recognized spoken column (`文案`, `口播`, `旁白`, `字幕`, `台词`, or `逐字稿`), treat that column as authoritative and exclude shot notes, links, images, and instructions.
- Write the extracted result to `effective_spoken_script.txt` and audit structural removals separately.
- Never infer an unspoken deletion from weak ASR matching alone.

## Bad Fragment Patterns

- For a clear enumeration such as `筛完影院场次锁座结账`, review it as `筛完影院场次、锁座、结账`. Keep the separators between items in the same displayed cue; a natural cue break may serve as the separator. Audit punctuation-only corrections without altering any spoken text.

- Check adjacent cues on the **actual SRT**, including manual edits. For `霍姆斯邀请了当时还是副总统的拜登来参观公司`, keep the title and name together: `霍姆斯邀请了 / 当时还是副总统的拜登 / 来参观公司`. A boundary edit must never remove the spoken `的`.
- Keep `车门自动关上的同时 / 车窗会缓缓降下一半` intact at the conjunction; do not put `同时` into the next cue when it belongs to `的同时`.
- If the source marks a question followed by a short independent answer, preserve the turn: `这四个字到底是谁先说出来的 / 红旗`.
- Markdown escapes in numbers must round-trip: `2\.4米`, `2\.0T`, `ADS 5\.0` must not turn into `24米`, `20T`, or `ADS 50`. Apply terminology normalization separately.

Flag and repair these as a category:

- A line starts with `的` and is short, such as `的名字`, `的原因`, `的技术`.
- A line is only an English suffix, such as `Ultra`, `GT`, `Max`, `Pro`.
- A brand/model is split across adjacent lines, such as `DeepM` / `ind` or `SU7` / `Ultra`.
- A domain compound is split across adjacent lines, such as `智` / `能驾驶能力`.
- A number-unit token is split, such as `100` / `0亿`.
- A boundary leaves an incomplete left phrase, such as `团队需要 / 同时解决...` or `共同 / 完成...`.
- A short spoken line is removed as metadata, such as `下一期更精彩`, `标题很重要`, or a single-line `结尾`.
- Spaces disappear inside unknown English phrases, such as `Alex and Ilya` becoming `AlexandIlya`.
- A non-empty untimed subtitle is silently omitted from the final SRT.
- A clause that should be independent is glued into a too-long line:
  - `外号引力坟墓 / 下坡全速冲进洞底`
  - `车极容易甩出去 / 洞尾还接着一个大弯`
  - `避震被狠狠压到触底 / 紧跟着上坡`
  - `刹车系统很容易过热 / 制动力一路跟不上`

## Preferred Semantic Breaks

Prefer breaks before these starts when the line is long enough:

- `验证和打磨`
- `投入超过`
- `讲过`
- `可以说`
- `这一步`
- `如果直接使用`
- `从芯片`, `从算法`, `从模型`
- consequence starts after a causal ending: `制动力`, `抓地力`, `下坡`, `洞尾`, `紧跟着`

Prefer breaks after these contexts:

- location phrases: `赛道`, `纽北的榜单上`, `极端工况里`
- simile setups: `像医生操作手术刀般`
- system/object phrases: `一整套系统工程`, `固定预算`

## Test Requirements

For every newly found bug category:

- Add a direct `sentence_splitter` regression.
- Add a `script_preprocessor` regression if the bug appears in `script_preprocessed.txt`.
- Include a negative assertion for the exact bad fragment.
- Re-run the real pipeline and inspect the target `.srt`.
- Compare the concatenated segment/SRT text with the cleaned source text and require exact character conservation after intentional normalization.
- Assert that every verified term appears only in canonical form and that forbidden Chinese-boundary spaces are absent.

## Final Response Checklist

Always include:

- Output `.srt` path.
- File size.
- Subtitle count.
- Diagnosis status.
- SHA256 hash.
- Corrected snippets copied from the actual target `.srt`.
- Known bad fragments checked as absent.
