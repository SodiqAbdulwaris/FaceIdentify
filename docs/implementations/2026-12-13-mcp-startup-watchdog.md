# Sandbox MCP startup watchdog

- **Date:** 2026-12-13
- **Milestone / tracker IDs:** local testing support
- **Status:** partial; watched startup is covered, earlier interpreter startup is not

## What changed and why

The boxed relay opens a handle to its host, checks the process creation time against the launch
configuration, and watches that handle until the server input lifeline starts. Host exit or a wait
error exits the boxed relay; an already created child receives a closed input pipe. A timeout or failed
authentication stops the watcher and closes the handle. The host passes no secret in these identity
fields. Failure to open or verify the host fails closed. This addresses a known gap in launcher
timeout cleanup without selecting or terminating processes by name.

## Decisions

The watchdog runs until the connection input thread starts; afterward existing connection and child
lifelines govern cleanup. A PID alone is not accepted because it can be reused. The scratch setup and the
historical closed transport's unknown cause are unchanged.

## Verification

The focused MCP synthetic suite covers identity mismatch, wait failures, connection timeout and
handle cleanup, plus Windows parent-exit subprocess cases stalled before connecting and during
server creation. In `FaceIdentifyTest`, a dedicated
boxed probe using the production watchdog verified its own host's exit through a process handle.
An instrumented copy of the relay used shortened timeouts and stalled after the watchdog started
but before connecting; its host timed out and exited, and the separately verified boxed relay exited.
A normal standalone client made three readiness calls through the updated relay and a fresh scratch
backend. No existing app process was stopped. These checks do not establish the original transport
failure's cause or validate the desktop UI.

## Open issues / follow-ups

The watchdog cannot run if the interpreter or relay stalls before watchdog initialization. An
already created child that itself hangs before reading its closed input pipe may also outlive the
relay; process creation is not an atomic cleanup boundary. Opening
the host handle depends on the sandbox policy and fails closed if denied. No broad sandbox isolation
is claimed. Previous scratch sessions are retained and in-flight operations are not replayed.
