# Local directory boundary: filter and recall evidence

- **Date:** 2026-12-20
- **Milestone / tracker IDs:** folder remediation; no tracker ID
- **Status:** partial; documentation investigation
- **Commits:** PR #347: `docs(storage): record directory filter assumptions`; `docs(storage): clarify directory filter evidence`

## What changed and why

Recorded the limits of the documented Windows primitives used by the experimental local-handle reader and a focused validation proposal. The [remediation plan](../plans/FOLDER_BACKFILL_REMEDIATION.md) requires an explicit filesystem and filter model before a directory boundary is accepted. No code, guard, policy or specification changed.

## Evidence and limits

- [`NtCreateFile`](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/ntifs/nf-ntifs-ntcreatefile) describes `FILE_OPEN_NO_RECALL` as an instruction to offline-storage and virtualization filters concerning recall as a result of that open. Its description does not establish no network contact, or a no-recall guarantee for later enumeration or reads. `FILE_OPEN_REPARSE_POINT` addresses normal reparse processing; neither flag establishes the behavior of every filter.
- [Microsoft's filter overview](https://learn.microsoft.com/en-us/windows-hardware/drivers/ifs/about-file-system-filter-drivers) says filters can observe, modify or prevent file I/O, including opens, enumeration and reads. Microsoft's [SimRep sample](https://learn.microsoft.com/en-us/samples/microsoft/windows-driver-samples/simrep-file-system-minifilter-driver/) illustrates a filter redirecting an open before it reaches the filesystem. This example does not establish how that sample behaves with this application's exact flags.
- [`GetFileType`](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-getfiletype) describes `FILE_TYPE_DISK` as a disk file, marks `FILE_TYPE_REMOTE` unused and lists SMB support. The disk result alone is not an attestation that an operation stays local. Likewise, a direct volume mapping and the absence of reported unsafe attributes are useful checks, not proof of arbitrary filter behavior.
- [`FilterVolumeInstanceFindFirst`](https://learn.microsoft.com/en-us/windows/win32/api/fltuser/nf-fltuser-filtervolumeinstancefindfirst) can enumerate attached filters; the information class matters for legacy filters. [Minifilters can load and unload at runtime](https://learn.microsoft.com/en-us/windows-hardware/drivers/ifs/advantages-of-the-filter-manager-model), so a one-time inventory is not a stable safety proof or an assessment of a driver's behavior. Inventory, permissions and failure behavior were not tested here.
- The [CreateFile sharing documentation](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew) says sharing options do not affect access to attributes or extended attributes. Refusing a rename therefore does not by itself prove attributes remain unchanged while a handle is held. Whether any particular attribute or reparse mutation succeeds in the intended environment is untested.

## Candidate verification work

1. Characterize, with temporary local fixtures, a leaf substituted with a reparse point immediately before open and stream consumption through a retained file handle across ordinary rename and write attempts. Record the filesystem and any unavailable fixture capability. These tests cannot prove behavior for arbitrary filters, mapped writers or every race.
2. Attempt an attribute or reparse-point change on a retained empty temporary directory, recording the actual mutation result and the behavior of later relative opens. A failed mutation on one filesystem does not establish a universal guarantee; a successful mutation does not by itself prove an existing handle was redirected.
3. Separately test a plain-file substitution between listing and open. A safe child open alone does not establish that the file opened is the object previously listed; decide the necessary identity and retry semantics before using listing results as authority. This is a contract question, not a newly chosen folder behavior.
4. Specify a support model for the complete acquisition, enumeration and read sequence: what filesystem and filter behavior is trusted, which properties are observable before an operation, how changes during the operation are handled, and how unknown or unsupported environments fail closed. A filter inventory or a synthetic test run alone is not that model. Review provider documentation or obtain a supported platform contract where necessary.

These are proposals, not a production implementation or a claim that Windows can enforce a particular filter policy. The existing folder/import/export and backfill guards remain in place.

## Verification and open decisions

Read the linked Microsoft documentation and the existing local-handle implementation, tests and folder plan. No driver was installed, no local filter inventory or filesystem experiment was run, and no user data was accessed. The supported environment, filter trust assumptions and folder mutation/identity semantics remain unresolved; owner decisions and any necessary spec approval precede enabling the workflows.

On 2026-12-21, review feedback was addressed by generalizing the rename example and clarifying the proposed stream-consumption fixture. No additional filesystem experiment was run for this record.
