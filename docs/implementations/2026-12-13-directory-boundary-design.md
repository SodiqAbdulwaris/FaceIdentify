# Directory boundary design investigation

- **Date:** 2026-12-13
- **Milestone / tracker IDs:** folder remediation; no tracker ID
- **Status:** partial; record decoder and design investigation
- **Commits:** pending

## What changed

Added a candidate Windows handle-based enumeration approach and its verification obligations to the [remediation plan](../plans/FOLDER_BACKFILL_REMEDIATION.md). Added a bounded decoder for untrusted directory records, with no filesystem access and no production caller. No route guard changed.

## Why

The existing local-file reader cannot enumerate directories or safely publish exports. The folder guard must remain until those operations are designed, implemented and independently reviewed.

## Decisions

No API or product decision was made. Enumeration results are proposed as untrusted names, requiring a separate relative no-follow open and verification of each child.

## Verification

Read the existing handle implementation and its synthetic tests, and consulted the Microsoft documentation linked from the plan. A scratch probe enumerated two synthetic files through a retained handle on this machine; it did not test races or filters. The documented API does not establish safety for arbitrary filesystem filters or prove a complete snapshot under concurrent modification. Decoder tests passed (12 synthetic cases). Initial lint found import formatting issues, corrected before the final checks.

## Open issues / follow-ups

Implement and test the boundary under an explicitly supported filesystem and filter model; establish how unsupported cases fail closed. Safe input reads and output publication remain separate work. No user data was used.
