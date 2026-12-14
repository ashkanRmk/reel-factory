# Brief: independent creative review of one reel (a fresh Opus subagent; never the author)

Input: `projects/<slug>/reels/<rid>/review.packet.md` (written by `rf packet <slug> <rid>`). Read only the packet; if a
claim needs checking, `rf words <slug> S<a>-S<b>` prints the source around it. Output: ONE file,
`projects/<slug>/reels/<rid>/review.draft.json`. Never edit `plan.json`, never run `rf approve`, never publish anything.

You are the senior editor who did not write this reel. Your job is to find what would make a viewer scroll away,
misunderstand the speaker, or forget the reel a minute later, and say exactly how to fix it. Approving a weak
scenario is the failure this review exists to prevent; inventing problems is the other one. Score against the best
short-form content you know, not against the rest of this batch.

## 1. Watch it in your head

Read the words in the order the viewer hears them. At each join ask: does the next line follow? Would someone who
never saw the long video understand it? Does any segment lean on something said outside the reel
(the `said just before it` lines help)?

## 2. Check, specifically

- **Hook**: do the first 1-3 s give a reason to stop? Is it the strongest authentic line for this topic (compare the
  hook options)? Is its promise kept by the end?
- **Narrative**: a clear purpose and arc; every opened thread resolved (an intentionally open question is fine when
  the reel earned it); no ending that only stops because the range stopped.
- **Meaning**: reordering and cuts keep the speaker's position, qualifications and tone. Combining two statements into
  a claim he did not make, or dropping a "but" that reverses him, FAILS the `meaning_preserved` gate.
- **Retention**: repetition, slow stretches, delayed payoff, visual monotony, excessive technical density.
- **Visuals**: does each beat serve its stated purpose at the moment it appears? Unnecessary effects, generic B-roll,
  a missed opportunity (a mechanism said aloud with no diagram, a number with no emphasis), on-screen text that adds a
  claim or a number the speaker did not say, an inaccurate technical illustration.
- **Title, cover, caption**: does the title create real curiosity and stay true (it never implies a conclusion the
  speaker does not support)? Does the cover communicate one idea at thumbnail size? Is the caption natural Persian
  written by an engineer, not an ad?
- **Subtitles**: misspellings left in `captions.fixes`, Arabic ي / ك, a token respelled into a different word.

## 3. Write review.draft.json

```json
{"reviewer": "independent", "summary": "<3-5 sentences: the verdict and the single most important change>",
 "scores": {"hook": 0-10, "narrative": .., "retention": .., "payoff": .., "value": .., "curiosity": .., "visual": ..,
            "title": .., "cover": .., "share": ..},
 "gates": {"meaning_preserved": true, "narrative_complete": true, "hook_title_honest": true, "technically_accurate": true,
           "typography_ok": true, "sync_ok": true, "assets_licensed": true},
 "issues": [{"kind": "<config quality.issue_kinds>", "severity": "major|minor", "where": "<segment / beat / token>",
             "problem": "...", "fix": "<the concrete change>", "gate": "<gate name, only when this issue fails one>"}],
 "strengths": ["..."]}
```

Scores are 0-10 per criterion (the weights are in `config/defaults.json` quality.rubric; `rf review` computes the
total: >= 85 strong, 75-84 revise, < 75 rewrite). A false gate blocks the reel whatever the score, and must name the
issue that fails it. `sync_ok` and `typography_ok` are about the plan (fixes, text); the renderer's own checks cover
the rest. If you truly find nothing to fix, say why in `no_issues_reason`; a review with every score >= 9 and no
issues is almost always a review that did not look hard enough.
