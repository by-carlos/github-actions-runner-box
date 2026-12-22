Generated from PLAN.md @ 9e4476937e98 — do not edit
# Runner box — plan brief

> One page to check this plan against what you expect. Feedback goes in chat
> (or as comments on the artifact): it is applied to `PLAN.md`, and this brief
> is regenerated from it.

## Outcome

*From `PLAN.md` › Requirements › Outcome.*

Release v0.1.0 of the runner box, verified on a test VM. A provisioner installs it on a fresh Proxmox VM, `doctor` passes including every negative probe, and a real job from a private test repo runs on it.

## Day to day

*From `PLAN.md` › Requirements › Day to day.*

```mermaid
flowchart LR
  A[Operator drives the work from the desktop app] --> B[Spikes 7-S2 and 7-S4 run with no VM]
  A --> C[Spikes 7-S1, 7-S3 and 7-S5 run on a test VM behind the CI segment on the router]
  A --> D[Code-only stages run unattended]
  C --> E[Operator says yes to each Proxmox root step, the GitHub App browser step and any router change]
```

## Constraints and out of scope

*From `PLAN.md` › Requirements › Constraints and Out of scope.*

**Constraints, ranked:**

1. The threat model: a job reaches nothing else.
2. No estate details in tracked files.
3. The operator's hard rules (Proxmox root, remotes, commits to `main`).
4. Settled choices: Ubuntu 24.04, a Python controller inside the box, pull-only metrics.
5. `docs/design.md` wins over the local-only handoff file, but a failed spike reopens the decision it tests.

**Out of scope:** estate deployment (tracked in the operator's private infrastructure tracker), except the CI segment on the operator's router, which S2 sets up for the test VM and which stays as the estate's segment (D-27); Debian 13, IPv6 and the registry mirror; LXC, Hyper-V and cloud-init provisioners; public repos and organisation scale; making the repository public and the LICENSE file, which follow after the operator's licence decision.

## Decisions

*From `PLAN.md` › Frozen decisions and Plan review.*

| ID | Decision | Group | Status |
|---|---|---|---|
| D-1 | `docs/design.md` is the decisions document during the plan; the plan points at it, never copies it | Decided | one place cannot diverge; a failed spike reopens its decision |
| D-2 | Design spikes are written §7-S1 to §7-S5, never a bare S1 | Decided | avoids clashing with stage IDs |
| D-3 | Spike scripts live in `spikes/<name>/`, removed by the README stage | Decided | throwaway code |
| D-4 | The GitHub spike stops at JIT registration; job pickup is proven in the runner spike | Decided | no job may run before an outside network layer (the CI segment) exists |
| D-5 | The App made in the GitHub spike is the test App; its key lives outside the repository | Decided | keeps the key out of tracked files |
| D-6 | Shell is tested through pytest with subprocess, not bats | Decided | bats is missing; the run allow list permits `python3 *` not `bash` |
| D-7 | One check entry point, `tools/check.py`, used by stages and CI; estate patterns read from a local-only file | Decided | one definition of green |
| D-8 | S0 stubs every installer step and CLI subcommand module to one step contract: a fixed function name, a dry-run flag, return codes 0 ok, 10 changed, 20 skipped; upgrade hooks are part of it | Decided | later stages never share a file, and the installer entry point is held to the contract |
| D-9 | `install/runner.pin` is the release pin, shipped in the tarball; the box keeps its own copy, which the installer never downgrades; `runner-upgrade` writes the box copy only | Decided | an installer re-run never undoes an emergency upgrade |
| D-10 | Ten fixed `operations.md` anchor slugs, plus one table mapping each heartbeat, `doctor` and `status` reason to its anchor | Decided | one list of names and one mapping, so no stage picks its own |
| D-11 | Tarball build is deterministic; v0.1.0 is tagged on the commit whose tarball passed live verification | Decided | release equals what was verified; confirmed by the operator 2026-12-20 |
| D-12 | The decision-carry stage writes `DECISIONS.md` from these decisions and the current design entries | Decided | fulfils the 19 Dec answer; the final review catches later amendments |
| D-13 | All four review lenses: Simplicity, Architect, Security, Operator | Decided | each has a trigger in this plan |
| D-14 | One plan, no starting-state record | Decided | no existing code to compare |
| D-15 | Runbooks say "the test hypervisor" and "the test VM"; specifics stay in the local-only handoff file | Decided | no estate details in tracked files |
| D-16 | Plan folder deleted at closeout; final plan-to-`main` PR is a normal merge | Decided | repository allows merge commits and has no rule on `main` |
| D-17 | Operator creates one private and one public test repo, deleted after verification, names kept out of tracked files; the private one is created in the GitHub spike stage and reused by the runner spike and live verification, which creates only the public one | Decided | live tests need real repos; one private repo serves all three stages |
| D-18 | Publishing and the LICENSE file are out of this plan | Needs you | answered 19 Dec: licence is the operator's separate call |
| D-19 | Run mode is `to-end` with auto merge; human and live stages are set aside and run attended | Needs you | answered 2026-12-20; supersedes the earlier manual-merge answer |
| D-20 | Slot sizing uses placeholders until the runner spike measures it with sample jobs in the private test repo, not real consumer jobs; no registry mirror unless the runner spike counts Docker Hub pulls above the design threshold | Default for now | revisit in the later estate deployment plan, with real jobs |
| D-21 | One list of box paths: config dir, box config, App key, box runner pin, controller package and command, slot scripts, runner trees, ledger, runtime state, slot homes, the outside-layer flag, and the firewall table and its boot unit | Decided | every stage takes paths from it; values the design does not fix are defaults that the installer framework stage may revise |
| D-22 | Extra config keys the design does not list: queue alert minutes (15), slot disk free percent (10), slot inode free percent (10), drain wait minutes (30), quarantine alert minutes (60) | Default for now | values revisable once the spikes have measured |
| D-23 | The release tarball is `runnerbox-<version>.tar.gz` and unpacks to one top directory, with the installer inside it | Decided | the provisioner, the release build and live verification all use one layout |
| D-24 | The estate-pattern scan also runs before a push through a tracked pre-push hook that contributors opt into with one config line, and the release stage scans the full git history | Needs you | answered 2026-12-20; pushed history cannot be rewritten; amended 2026-12-23: the owner's account name is an accepted exception |
| D-25 | Live verification runs three failure drills on the test VM: kill -9 of a job's runner, a forced slot quarantine and heartbeat silence, each checked against its operations anchor | Needs you | answered 2026-12-20; the runbook is checked against what the box does |
| D-26 | A slot quarantined longer than a configured time sends a fail ping linked to the slot-quarantined anchor; this amends design D15's alert policy | Needs you | answered 2026-12-20; one lost slot no longer goes unnoticed until all are unusable |
| D-27 | The minimum network isolation is the box's own rules plus one outside layer (a CI segment on the router, or on a flat LAN the operator's own firewall, documented but not built), proven by root probes; the test VM sits on a CI VLAN tagged only on the hypervisor's router port, with strict reverse-path filtering on the hypervisor; this amends design D8 | Needs you | answered 2026-12-21; no datacenter firewall or bridge change, and a router reset is caught by scheduled probes |
| D-28 | `IDLE_TIMEOUT` takes whole seconds or a number with an `s`, `min` or `h` style suffix, `POLL_INTERVAL` whole seconds; the box part of runner names is the host name's first label, cleaned | Decided | set by the controller daemon stage; the slot units, `doctor` and `status` read them the same way |
| D-29 | Slot N's subordinate ids start at 1,000,000 + (N − 1) × 65,536; runtime directories are made at boot with fixed modes; the installer sets each slot's disk cap, takes the App key from its final path or a tmpfs copy, and treats a box with the controller unit as an upgrade | Decided | set by the installer framework stage; the hardening, slot unit, provisioner and upgrade stages build on it |
| D-30 | The rendered firewall table is `/etc/runnerbox/runnerbox.nft` and covers every slot user's ids; the trusted range is required; metrics ports are the `METRICS_LISTEN` port and 9100 for node_exporter; the journal is capped at 1 GB; after the hardening step only the admin user can open an SSH session | Decided | set by the box hardening stage; the metrics, provisioner, slot unit and upgrade stages build on it |
| D-31 | The installer passes each slot its memory cap and timeouts in a drop-in for the slot unit; a slot does not start without the firewall table; a quarantine stays until root clears it; job-written log lines in the journal carry a fixed untrusted mark | Decided | set by the slot units stage; `doctor`, the upgrade path and the operations guide build on it |
| D-32 | An upgrade never cuts a job off: when the drain wait runs out it fails with nothing replaced; slots restart one by one, and slots above `SLOTS` are removed last; `runner-upgrade` starts a throwaway copy of the new runner once before pinning it, and is also the way back to an older runner | Decided | set by the upgrade stage; the operations guide and live verification build on it |
| D-33 | `doctor` probes one trusted `<IPv4>:<port>` through the router and on-link, so on a VM it should be a port of the hypervisor; a timer repeats the root probes every six hours and owns the outside-layer flag; a borrowed slot is reset before it is given back; the controller runs in the admin group so the admin user can read the status file | Decided | set by the `doctor` and `status` stage; the operations guide and live verification build on it |
| D-34 | On a VM the Proxmox provisioner built, the serial console is already logged in as root, without a password; so the right to open that console in Proxmox is root on the box | Needs you | answered 2026-12-23; set by live verification; the guides and the release build on it |

**Plan review lenses:** Simplicity — always on; Architect — installer, controller, provisioner and router script, and their interfaces (config file, CLI, state.json, status.json); Security — the GitHub App key, job network isolation, firewall rules; Operator — the controller, slot reset and heartbeat run unattended. Reviewed 2026-12-20: 30 findings changed the plan (28 directly, 3 after the operator's answers, one finding split in two), 4 accepted with a reason.

## Done when

*From `PLAN.md` › Requirements › Done.*

- [ ] The v0.1.0 release exists.
- [ ] The Proxmox provisioner builds a fresh VM and installs the box on it.
- [ ] `doctor` exits 0 with every negative probe listed and passing.
- [ ] A private test-repo job succeeds.
- [ ] A public-repo job is refused live, and fork refusal is proven by the controller unit test.
- [ ] CI is green.
- [ ] The estate-pattern search finds nothing, in the tracked files and in the full git history (the owner's account name excepted, D-24).

## Stage map

*From `PLAN.md` › Stage index & dependencies.*

```mermaid
flowchart LR
  S0[S0 Repo skeleton, config parser, check entry point]; S1[S1 GitHub spikes 7-S2 and 7-S4 · human]
  S2[S2 Test hypervisor and test VM · live]; S3[S3 Isolation spike 7-S1 · human]
  S4[S4 OpenWrt spike 7-S5 · live]; S5[S5 CI workflow and required-check ruleset · human]
  S6[S6 Controller GitHub client]; S7[S7 Failover command]
  S8[S8 Native runner spike 7-S3 · human]; S9[S9 Demand logic and ledger]
  S10[S10 OpenWrt CI-segment script]; S11[S11 Installer framework]
  S12[S12 Controller daemon]; S13[S13 Box hardening step]
  S14[S14 Slot units: reset, run, systemd hardening]; S15[S15 Heartbeat, health, status file]
  S16[S16 Proxmox VM provisioner]; S17[S17 Metrics page and node_exporter option]
  S18[S18 doctor and status]; S19[S19 Upgrade, rollback, drain, runner-upgrade]
  S20[S20 README, threat model, CONTRIBUTING, SECURITY]; S21[S21 Operations guide, install guide, agent runbook]
  S22[S22 Release automation · human]; S23[S23 Live verification on a fresh test VM · live]
  S24[S24 Release v0.1.0 and teardown · human]; S25[S25 Carry decisions out of the plan folder]
  SF[SF Plan review]
  S2 --> S3 & S4
  S0 --> S5 & S6 & S7
  S1 --> S6
  S1 & S3 --> S8
  S6 --> S9
  S4 --> S10
  S0 & S3 & S8 --> S11
  S9 --> S12
  S3 & S11 --> S13
  S3 & S8 & S11 --> S14
  S1 & S12 --> S15
  S2 & S11 --> S16
  S15 --> S17
  S13 & S14 & S15 --> S18
  S12 & S14 --> S19
  S10 & S13 & S14 & S16 & S17 & S18 & S19 --> S20
  S7 & S10 & S16 & S17 & S18 & S19 --> S21
  S5 & S11 --> S22
  S16 & S17 & S18 & S19 & S20 & S21 & S22 --> S23
  S20 & S21 & S23 --> S24
  S0 & S1 & S2 & S3 & S4 & S5 & S6 & S7 & S8 & S9 & S10 & S11 & S12 --> S25
  S13 & S14 & S15 & S16 & S17 & S18 & S19 & S20 & S21 & S22 & S23 & S24 --> S25
  S25 --> SF
```
