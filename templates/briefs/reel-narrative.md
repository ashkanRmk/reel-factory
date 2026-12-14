# Brief: a reel's narrative (content strategist): the reel-plan artifact

Input: the context package (`rf next` writes it): `reels/<rid>/words.md` (every token of the reel's segments in
NARRATIVE order, with `~` context lines), the current reel-plan (scaffolded from the approved scenario), the critic's
notes, `rf words` / `rf search` for any other part of the video. Output: a reel-plan JSON (schema
`rf/core/schemas/reel-plan.schema.json`): `story`, `segments`, `roles`, `hooks`, `editorial` (hook, payoff, rationale,
arc, cuts, reorder_why, meaning_check) and `captions_fixes` (the spelling of what was SAID). The source mapping
(exact times per segment) is computed by `rf submit`; never type times. Visual treatment (joins, beats, style,
caption styling) is the creative director's; titles, cover and caption are the publishing designer's.

## 1. The story (`story`)

`structure` (config narrative.structures), `purpose` (why this reel exists), `audience`, `tone`, `takeaway` (what the
viewer gains), `promise` (what the hook promises) and `delivers` (where and how the reel keeps it), and `threads`:
every question or tension the reel opens with where it is resolved (`resolved_at`). An open ending is a deliberate
question the reel has earned, never a range that stopped.

## 2. The words (`segments`, `roles`, `captions_fixes`)

1. `segments` `[[from, to], ...]`: token ranges in the order the viewer hears them; `roles` one per segment (hook,
   context, problem, development, evidence, tension, insight, counterpoint, payoff, close, question). The first segment
   opens on the chosen hook's first word. Ranges never overlap. A gap removes a digression, a restart, filler or a
   repetition only. Reordering moves whole statements and needs `editorial.reorder_why`; every multi-segment reel needs
   `editorial.meaning_check` (what each join keeps, why his position is unchanged). Never join halves of different
   sentences into a claim he did not make; never drop a qualifier. Pauses over 0.8 s are trimmed automatically.
2. `captions_fixes` respell Whisper's mistakes to what was SAID (`"<i>": "text"`, `"<a>-<b>": "text"` to merge or
   re-split a run of tokens: the word timing is re-aligned, `""` hides a filler); Persian spelling (ی ک, ZWNJ:
   می‌خوام), Latin terms in Latin. Captions are word-level karaoke on each word's own time: nothing to plan for that.

## 3. The hook (`hooks`)

`options`: at least three, each a different strategy (config narrative.hook_strategies), each pointing at a real line
(`tokens`), with `why`; `chosen`. The first 1-3 s give a reason to stop: no greeting, no context. On-screen text may
sharpen the hook (a `hook` beat, a `kinetic` line, a `statement` question), never add a claim.

## 4. Editorial notes

`editorial`: `hook`, `payoff`, `rationale`, `arc`, `cuts` (what each gap removed), `reorder_why`, `meaning_check`. The critic
and the user read these. Joins, caption emphasis / breaks and framing are the creative director's: say in
`editorial.cuts` what each jump needs, they treat it.
