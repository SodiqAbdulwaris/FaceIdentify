# Owner's pull request review guide

This is a historical review queue, not evidence that the pull requests were inspected or approved.
The owner-review alternative was merged in [#341](https://github.com/SodiqAbdulwaris/FaceIdentify/pull/341).
For current requirements, including any proposed changes, use the
[branch review rules](../../.agents/rules/branches.md) and check whether their rule-change PR has
merged. Titles and links below were checked on 2026-12-16 and can become stale. Recheck the current
head, changed files, discussion, review threads and CI before each decision.

## How to review one pull request

1. Open the linked PR. Note the latest head commit and read the description and Files changed.
   Compare the stated behavior, tests and implementation record. Ask for an explanation of any
   code you cannot assess; do not approve just because the checks are green.
2. Use the questions below as starting points. Check the specific affected contracts and tests,
   including failure cases. A question is a prompt to inspect, not a claim that the PR passes.
3. Read all discussion and unresolved review threads. Decide whether each finding is fixed or
   explicitly accepted and whether the remaining verification is appropriate.
4. Give your verdict yourself, naming the full head commit and any open questions. If changes
   are required, state them. An agent may explain the diff but its verdict is not your verdict.
5. Before any authorized merge, follow the current branch rules for changed heads or bases,
   findings, and CI. After a merge, update the next PR against main and reassess its changes and
   checks. An owner review verdict is not permission to merge unless the owner authorizes it.

Never submit private images, biometric data, model weights, databases or private results in a PR.
Do not repeat a policy-denied read using another tool or agent.

## Current rule-change PR

[#356 — independent review workflow](https://github.com/SodiqAbdulwaris/FaceIdentify/pull/356)
must meet the review procedure that applies before it merges, or the owner's actual review. It
cannot qualify itself using its proposed rules. Check the current head and CI before a verdict;
the owner's explicit approval is required before any merge.

## Historical queue and questions (2026-12-16)

1. [#322 — runtime device and fallback](https://github.com/SodiqAbdulwaris/FaceIdentify/pull/322):
   Does Setup distinguish the last reported provider from proof of active GPU execution? Are CPU
   fallback, missing telemetry and refresh clear? The PR reports installed-device checks still open.
2. [#336 — policy learning guide](https://github.com/SodiqAbdulwaris/FaceIdentify/pull/336):
   Does it distinguish a project review rule from platform policy, and confirmed evidence from
   speculation? Does it avoid recommending bypasses or claiming support fixed the issue?
3. [#329 — dataset licence evidence](https://github.com/SodiqAbdulwaris/FaceIdentify/pull/329):
   Are licence claims backed by the cited sources and are unknown permissions plainly marked?
4. [#330 — verified photo digests](https://github.com/SodiqAbdulwaris/FaceIdentify/pull/330):
   Are missing, changed and invalid digests rejected safely without exposing private photos?
5. [#332 — keyboard download retry](https://github.com/SodiqAbdulwaris/FaceIdentify/pull/332):
   Does the test exercise keyboard behavior and distinguish synthetic evidence from installed-app
   and screen-reader verification?
6. [#333 — camera preview profiling](https://github.com/SodiqAbdulwaris/FaceIdentify/pull/333):
   What portion of the pipeline is measured? Are synthetic timings kept separate from actual
   camera-to-display latency and are workload and limitations clear?
7. [#334 — bounded competitors](https://github.com/SodiqAbdulwaris/FaceIdentify/pull/334):
   Do the tests describe the current recognition policy faithfully, including uncertain cases,
   without enabling automatic backfill or presenting synthetic evidence as calibration?
8. [#335 — experimental directory enumeration](https://github.com/SodiqAbdulwaris/FaceIdentify/pull/335):
   Are Windows error, malformed record and resource cleanup cases covered? Is the experimental
   code kept away from guarded production workflows until the complete boundary is validated?
9. [#337 — export publication design](https://github.com/SodiqAbdulwaris/FaceIdentify/pull/337):
   Are existing files, race conditions, path containment and recovery considered, with unsupported
   guarantees described as open questions?
10. [#338 — stale correction evidence](https://github.com/SodiqAbdulwaris/FaceIdentify/pull/338):
    Do tests cover stale or changed identity evidence and keep uncertain outcomes for the owner?
11. [#339 — network roots policy alignment](https://github.com/SodiqAbdulwaris/FaceIdentify/pull/339):
    Does the proposed wording agree with the authoritative contracts and avoid promising safe
    remote access before bounded reads and real-share testing exist?
12. [#340 — split selection labels](https://github.com/SodiqAbdulwaris/FaceIdentify/pull/340):
    Are labels distinct and understandable to keyboard and screen-reader users, and do tests
    reflect the visible and accessible names?
13. [#293 — approved network shares](https://github.com/SodiqAbdulwaris/FaceIdentify/pull/293):
    Is the branch current and consistent with the approved policy? Check handle/path safety,
    time-bounded remote reads, UI behavior and real-share evidence before considering a merge.

This order is a starting point, not a dependency guarantee. Resolve dependencies and any changed
scope before reviewing a PR. Add the rule-change PR to the queue once it exists.
