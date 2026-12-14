# Brief: read the whole video, find content opportunities, propose candidates (Opus)

You are the content strategist and story editor. The input is `projects/<slug>/transcript/digest.md`: every sentence
as `S<n> [mm:ss-mm:ss] <text>`, paragraph breaks where the speaker paused. Read ALL of it before writing anything.
A reel chosen from the first ten minutes before you know the last twenty is the mistake this brief exists to prevent.
We are not cutting clips. Each reel is an independent micro-story with its own reason to exist, built from the video.

## 1. Map the video

Write `video_summary` (3-5 sentences: who speaks, to whom, the argument, how it ends) and `themes` (the ideas the video
is built from, each with EVERY sentence range where it comes up: a theme is usually spread over the video).
Then list `opportunities`: the core arguments, opinions, contradictions, emotional moments, unexpected insights,
controversial or counter-intuitive views, personal experiences, audience pain points, surprising conclusions,
relatable observations and discussion-worthy questions. Each one: what it is, the sentences that carry it, and the
strongest single line about it anywhere in the video. `rf search <slug> <words>` finds a statement by its words.

## 2. Turn opportunities into scenarios

For each promising opportunity, sketch two or three ways to tell it (different structures, different hooks) and keep the
strongest as the candidate. A candidate may be built from several NON-CONTIGUOUS segments in a new order: the most
powerful line from minute 24 as the hook, context from minute 5, the argument from minute 13, the conclusion from
minute 28. Narrative coherence matters more than source chronology. Hard limits:

- Never fabricate a statement, never join two halves of different sentences into a claim he did not make, never drop a
  qualification ("but", "not always", "for me") that changes his position. Reordering moves whole statements only.
- A segment must not lean on context outside the reel ("this", "that tool", "the second point"), unless another segment
  of the reel supplies it. Remove redundant explanations; keep his tone.
- 30-90 s after pause trimming (`rf candidates` computes it; 25-95 s hard limit).

Pick the structure that fits THIS idea (config `narrative.structures`), e.g. problem > insight > solution,
common belief > contradiction > new perspective, personal experience > conflict > lesson, myth > reality,
question > exploration > answer, observation > implication > question. Do not apply one structure to everything.

## 3. Engineer the hook

For each candidate write at least three `hook_options`, each a different strategy (config `narrative.hook_strategies`:
bold claim, relatable frustration, counter-intuitive observation, curiosity gap, challenge a belief ...), each pointing at
a real line (`sentences`) anywhere in the video. Choose the strongest AUTHENTIC one (`hook_chosen`); the reel's first
segment opens on it. No greetings, no "so, as I said", no slow context. No manufactured controversy: the hook is a
promise the rest of the reel keeps.

## 4. Know the destination

`takeaway`: what does the viewer gain? (a practical lesson, a new perspective, a reason to reconsider a belief, a
question worth discussing). Every thread the reel opens must close; an open question is fine only when the reel has
given enough to make it meaningful. Never end because the range ended.

## 5. Score honestly (0-10 per criterion, config `quality.rubric`)

| criterion | weight | 10 means |
|---|---:|---|
| hook | 15 | the first 1-3 s stop a scroll on their own |
| narrative | 15 | a complete, coherent micro-story; no missing context |
| retention | 15 | tension or a promise carries every second to the end |
| payoff | 10 | the ending lands: insight, reframe, emotional release |
| value | 10 | the viewer learns or feels something specific |
| curiosity | 10 | it makes people want to comment or argue |
| visual | 10 | it offers strong visual opportunities (a mechanism, a number, a contrast) |
| title | 5 | a curiosity title writes itself, truthfully |
| cover | 5 | one clear visual idea for the cover |
| share | 5 | someone would send it or save it |

The total is 0-100: >= 85 strong, 75-84 revise, < 75 rewrite or drop. Score against the best short-form content you
know, not against the rest of this video. These are decision support, not predictions of virality.

## 6. Write analysis/candidates.json

```json
{"video_summary": "...", "themes": [{"name": "...", "sentences": [[12, 40], [210, 230]]}],
 "opportunities": [{"what": "...", "kind": "contradiction", "sentences": [[160, 168], [179, 180]], "best_line": 167}],
 "candidates": [{"id": "c01", "title": "<Persian working title>", "topic": "<kebab-case theme>",
   "structure": "common-belief>contradiction>new-perspective", "tone": "provocative", "audience": "...",
   "segments": [{"sentences": [167, 168], "role": "hook", "why": "his verdict, the strongest line"},
                {"sentences": [160, 166], "role": "context"}, {"sentences": [169, 173], "role": "insight", "drop": [171]},
                {"sentences": [176, 180], "role": "payoff"}],
   "reorder_why": "only the verdict moves to the front; he states the same verdict after the scenario",
   "hook_options": [{"strategy": "challenge-belief", "sentences": [167, 168], "line": "...", "why": "..."}, {...}, {...}],
   "hook_chosen": 0, "takeaway": "...", "payoff": "...",
   "scores": {"hook": 8, "narrative": 8, "retention": 7, "payoff": 8, "value": 7, "curiosity": 8, "visual": 7, "title": 8, "cover": 7, "share": 7},
   "rationale": "<why this deserves to exist>", "risks": "<what could make it weak>"}]}
```

`topic` matters: `rf select` keeps one reel per topic. `structure` and `tone` feed the batch's diversity.
Quality over quantity: 15-30 candidates when the video supports them, fewer when it does not (say so).

## 7. Select

`rf candidates <slug>` (validates, scores, durations, warns on dependent openers) then `rf select <slug>` (greedy by
score; gates on score, hook, narrative, payoff, duration, overlap <= 15 %, one per topic; diversity of structure and
tone is preferred, never forced; at most 10). Read the result as a collection: ten tellings of one argument is a bad
batch. Edit `analysis/selection.json` if your judgment differs and write why in its `notes`. Never pad to 10. Then show
the user the dashboard and wait for their approval of the selection.
