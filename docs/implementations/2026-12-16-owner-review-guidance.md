# Owner review guidance

On 2026-12-16 the owner requested a project-rule alternative allowing their own review of
agent-authored pull requests. This change documents the alternative without changing the Codex
security policy, GitHub rules, CI requirements, or the independent-review option. An agent can
assist but cannot claim the owner reviewed something the owner did not inspect.

OpenAI Support advised against retrying the denied reads. The available logs do not identify the
denying rule, sandbox implementation or a connection between the package-identity failure and
the later policy blocks. Support closed its case without confirming a fix.

Verification: documentation consistency and whitespace checks are required for this change.
The rule change is proposed until reviewed, its checks pass and it is merged. The separate
owner's review of each pull request and installed-app checks remain outstanding.
