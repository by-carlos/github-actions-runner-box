# Runner spike (design §7-S3)

Throwaway scripts that run the official runner natively in a slot on the test
VM. Design D5, D6 and D7 hold what it settled; the slot units stage (S14)
builds the real `run-slot`. The README and threat-model stage removes
`spikes/` (plan D-3). Needs the isolation spike's `setup.sh` on the VM.

| File | Runs on, as | Does |
|---|---|---|
| `fetch-runner.sh <runner.pin>` | test VM, root, once | downloads the pinned runner, checks its SHA-256, unpacks it root-owned under `/opt/runnerbox/runner/<version>` |
| `mint.py` | workstation | dispatches one job, mints one JIT configuration, sends only that over SSH stdin to `run-job.sh`, then deletes the registration. The App key never leaves the workstation |
| `run-job.sh <N> <mode>` | test VM, root | resets slot N, drops the configuration, starts `run-slot.sh` in the hardened unit, measures |
| `run-slot.sh <N> <mode>` | test VM, slot user | prototype of `run-slot`: rootless dockerd, the runner's directory, the runner |
| `scan.py` | test VM, root | looks for the configuration on every process's command line |
| `test.yml` | private test repository | the five sample jobs, one per dispatch |

Modes: `ro` (straight from the read-only tree, fails), `overlay` (chosen),
`copy` (works, fallback). Results: [`RESULTS.md`](RESULTS.md).

## Not tested here

`sudo` inside a job (expected not to work: the slot user is not root on the
box); the idle timeout and the job cap; restart pacing; `docker://` actions;
real consumer jobs.
