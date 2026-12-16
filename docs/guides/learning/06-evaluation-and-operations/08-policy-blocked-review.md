# Why a review can be blocked by policy

This lesson explains a real development-workflow problem recorded on 2026-12-13 and subsequent
decisions through 2026-12-16. It does not
claim the problem is fixed. You need no programming experience to read it. Its examples use invented
changes and names; they do not require photographs, models, a real library, or running a command.

**The short answer:** an independent reviewer could not inspect a proposed FaceIdentify change because
its commands were rejected. Passing automated checks does not replace that review. The rejection
message did not identify the rule or establish its cause. Keep the affected pull request in draft
until the required review and checks are actually satisfied.

> **Decision 2026-12-16:** The owner may satisfy the project review gate by personally reviewing
> the PR under the current branch rules; this does not change the result of the failed attempt.

## 1. What FaceIdentify is

FaceIdentify is a Windows application for finding and remembering visual identities locally. Think
of it as several cooperating programs:

1. A **Tauri desktop shell** opens the window. The **React interface** displays screens and sends
   requests.
2. A Python **FastAPI backend** handles those requests and the application's rules.
3. One persistent **machine-learning worker** performs model computations using ONNX Runtime. A
   model is a trained mathematical program; its output is evidence, not a final human identity.
4. **SQLite**, a database stored in a file, holds authoritative application records. Its WAL is a
   mechanism for recording changes. **USearch** is a derived search index that can be rebuilt from
   authoritative data; it is not the source of identity truth.

For the authoritative description, see the [implementation architecture](../../../specs/IMPLEMENTATION_ARCHITECTURE.md)
and [one photograph's journey](../07-walkthrough-and-glossary/01-one-photograph.md). The policy
problem in this lesson concerns tools used to *develop and review* the application; it is not a
finding that the application's face-recognition policy rejected a person.

## 2. How a proposed change reaches the application

An **AI coding agent** is a program that can interpret a task, inspect files and propose or make
changes using tools, subject to its permissions. It can make mistakes. It is separate from
FaceIdentify's own face models.

A **repository** is the project and its recorded history. A **branch** is a separate line of work;
`main` is the shared baseline. A **commit** records a particular snapshot. A **pull request** (PR)
asks for a branch's changes to be reviewed and eventually incorporated into the baseline. A
**draft** PR signals that it is not ready to merge. The **diff** shows what changed; the **head** is
the latest commit on the proposed branch, identified by a commit ID.

The normal sequence is:

```text
task -> branch and commits -> draft PR -> independent review + automated checks
     -> address findings -> verify current results -> ready/merge when permitted
```

> **Decision 2026-12-16:** The owner may instead personally review an agent-authored PR under the
> [branch and review rules](../../../../.agents/rules/branches.md). This is owner review, not
> independent review; automated checks and a verdict tied to the reviewed head remain required.

**Continuous integration (CI)** runs automated checks, such as tests and code checks, against a
particular revision. A green check means that check passed for the revision it tested; it does not
prove the whole product is correct. If a new commit changes the head, an earlier green result does
not automatically certify the new one. Confirm the current head and the required check results, and
also heed GitHub's merge box: depending on configuration, required checks may be associated with a
test merge commit. See [GitHub's explanation of required checks](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks).

**Independent review** means a reviewer who did not author the change examines its diff and context
for defects, missing cases and rule or specification conflicts. FaceIdentify's rules require an
approved read-only reviewer in a separate disposable **worktree** (another checkout of the same
repository), findings addressed, and the review recorded. An approved CLI's read-only sandbox
enforces a boundary; the rules describe a separate subagent route whose unchanged worktree is
checked rather than sandbox-enforced. Independence also requires a fresh context. A worktree alone
does not prove either. See the current [branch and review rules](../../../../.agents/rules/branches.md) and
[agent handoff](../../AGENT_HANDOFF.md). A reviewer that could not inspect the change did not
complete a review, even if it produced an error message or an advisory opinion.

> **Decision 2026-12-16:** The owner's own review is an alternative to the formerly mandatory
> independent review. The owner inspects the actual changes and checks and records a verdict and
> head; an agent may explain but cannot claim an agent verdict is the owner's. Independent
> read-only review remains an option. The project rule does not override platform policy.

## 3. Permission, sandbox and policy

Imagine a visitor with a key to a reading room. The owner may invite the visitor, but the building's
access control can still prevent a particular door from opening. Similarly, **user permission** is
the user's instruction to do a task; it is not necessarily permission from every platform control.
A **policy** is a rule enforced by a platform, administrator or execution environment. A denial
may not say which rule decided it.

A **sandbox** limits what a process and its child processes can access or do. **Read-only** is an
intended access boundary, not a guarantee that the process will launch. The **approval mode**
controls when an agent asks for permission for actions that require it; it is a separate concern
from the sandbox. In the recorded attempts, the setting was `approval_policy=never`: the session
would not request interactive approval. This does **not** mean that all actions were allowed, or
that an automatic approval reviewer ran. See OpenAI's [agent approvals and security](https://learn.chatgpt.com/docs/agent-approvals-security)
and [Windows sandbox documentation](https://learn.chatgpt.com/docs/windows/windows-sandbox).

Some products offer a user-prompt mode or an automatic approval reviewer for eligible requests.
Those are configuration choices subject to the applicable rules and product support, not magic
overrides. Defaults, local configuration and enforced requirements may differ; see [configuration
basics](https://learn.chatgpt.com/docs/config-file/config-basic). A different setting in a future
authorized session is not evidence that a previous denial was wrong or may be bypassed.

On Windows, **package identity** is information Windows may associate with an individual process.
Some process-launch mechanisms need it; a process can lack it. Microsoft documents that
[`GetCurrentPackageFullName`](https://learn.microsoft.com/en-us/windows/win32/api/appmodel/nf-appmodel-getcurrentpackagefullname)
can report no package identity. This concept concerns the execution environment; it does not by
itself identify which FaceIdentify component is faulty or explain a separate policy rejection.

## 4. What the records actually show

The local diagnostic handoff and its underlying logs record three reviewer sessions on 2026-12-13,
each using a read-only sandbox and approval set to `never`. They show two kinds of failure:

| Observation | What it establishes | What it does not establish |
|---|---|---|
| A process launcher reported `registered Core process has no package identity`. | That launch failed. | Why the process lacked identity, or that this caused the later denial. |
| Later read-only PowerShell and CMD requests, including requests to read project instructions and a diff, were rejected as `blocked by policy` before execution. | Those requests were not executed. | Which rule, administrator, component or decision mechanism blocked them; whether automatic review ran. |
| The intended reviewer could not inspect the change. | The required review was not completed by that attempt. | That the change is defective, safe, or approved. |

The error text is evidence of a rejection, not an explanation of its internal cause. The local
records do not establish that an automatic review was initiated. A previous unrelated successful
probe does not show this denial has been lifted. Preserve diagnostic records privately and share
only a carefully redacted summary through an authorized support channel.

On 2026-12-16 OpenAI Support closed the case without establishing the rule or layer that rejected
the commands, the failed reviewer's Windows sandbox implementation, or whether an automatic
approval review ran. Support said the earlier package-identity failure and later policy denial
were not shown to have the same cause, and did not confirm a connection to an upstream issue or
a fix. The owner had no authorized teammate available and chose the owner-review alternative;
that decision does not fix the Codex failure or authorize a denied read by another route.

For orientation, [PR #322](https://github.com/SodiqAbdulwaris/FaceIdentify/pull/322) concerned
reporting the runtime device and fallback. On 2026-12-14 it was still a draft; the displayed checks
were green, while the blocked attempt had not provided the required independent review. PRs, heads,
checks and reviews can change, so inspect their current state before acting. The diagnostic record
is local and is not reproduced here because raw logs can contain private information.

## 5. Similar reports are clues, not a diagnosis

[Codex issue #60633](https://github.com/openai/codex/issues/60633) reports a separate Windows
restricted-worker launch failure with a similar package-identity message. The resemblance is a lead
for a maintainer, not proof that the local launch failure has the same cause or a known fix.

[Codex issue #54476](https://github.com/openai/codex/issues/54476) describes separate policy
rejections. An OpenAI contributor explained that the first specific rejection they inspected had
user approval selected with approval set to `never`, so automatic review did not run for that
request. They suggested future-session permission settings in that separate case. This does not
establish the settings, cause or solution for FaceIdentify's rejection, and it does not authorize
trying to get around a denial. A setting described in an issue may also change with product versions.

## 6. What to do next

1. **Stop at the denial.** Keep the affected PR draft; do not treat failed, empty or advisory
   output as the independent review. Do not repeatedly alter commands, execution routes or
   permissions to evade a restriction, or weaken project protections.
2. **Preserve a minimal private record.** Note the date, tool and version if known, intended
   read-only operation, sandbox and approval settings, outcome, and whether a review actually
   inspected the change. Exclude credentials, personal files, photos, biometric data, databases,
   model files, private paths and raw logs from a shareable report.
3. **Ask the platform or policy administrator through an authorized channel** to identify the
   controlling rule and a supported route. Include the two failures as separate observations and
   mention the upstream reports only as similar reports. Do not send a report without authorization.
4. **Use a permitted independent review route** only when it is authorized and meets the current
   repository rules, including isolation and the required record of the review. If none is available,
   keep the gate blocked. Address findings and re-review substantial changes as required.
5. **Recheck the current PR head, base, required checks and merge requirements.** A new commit,
   changed base, new review finding or changed server rule can change what remains to be done.
   Merge only with the required authorization and gates satisfied.

> **Decision 2026-12-16:** Step 4's independent-only gate is superseded by the owner's review
> alternative under the current [rules](../../../../.agents/rules/branches.md). The owner must
> inspect the changes and checks and give an explicit verdict on the reviewed head. Neither an
> agent's advisory report nor an empty or failed review is an owner verdict.

Possible outcomes: an administrator may identify a configuration problem and provide an approved
correction; identify an intended restriction and offer an approved reviewer; request a redacted
reproduction; or be unable to establish a cause. None of these is a verified fix for the recorded
case. The safe response to the last outcome is to leave the review gate open, not to guess.

## 7. Practice with invented examples

**Example A — green checks, missing review.** A draft PR changes an imaginary button label. All
checks for commit `abc123` pass. The reviewer is denied access to the diff. Is it ready? **No.**
The checks passed, but the independent review did not happen.

> **Decision 2026-12-16:** The example is not ready without a qualifying review, but a genuine
> owner review of that head may now satisfy the project's review gate even if independent review
> did not happen. It does not authorize repeating the denied read by another route.

**Example B — new head.** An independent reviewer reads `abc123` and asks for a correction. The
author creates `def456`. Is the old green CI result sufficient for `def456`? **No.** Check the
current required results and follow the re-review rules; GitHub may also require checks on a test
merge commit.

**Example C — error with an unknown cause.** A fictional tool says “blocked by policy” while
reading a harmless note. Does that show that an AI judged the note unsafe? **No.** The message does
not identify the decision mechanism. Record the evidence and seek an authorized explanation.

## 8. Glossary and further reading

| Term | Plain meaning |
|---|---|
| Agent | Software that carries out a task using available tools. |
| Approval | Permission for an operation; the applicable authority and mechanism matter. |
| Base / head | The target branch a PR is compared with / the latest proposed commit. |
| CI / check | Automated validation / one reported validation result for a revision. |
| Commit / diff | A recorded snapshot / the differences between versions. |
| Draft PR | A proposed change marked not ready for merge. |
| Independent review | Examination by someone or something separate from the author, under the project's rules. |
| Package identity | Windows metadata associated with a process in certain deployment contexts. |
| Policy / sandbox | Enforced rules / an execution boundary that limits access. |
| Repository / branch / worktree | Project history / a line of work / a checkout associated with a repository. |

Continue with [Git and pull requests](../01-basics/tools/05-git-and-pull-requests.md),
[CI](../01-basics/tools/06-ci.md), and [project rules and reviews](06-rules-branches-reviews.md).
The repository rules and authoritative specs take precedence over this explanatory lesson.
