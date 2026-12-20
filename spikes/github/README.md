# GitHub-side spike (design §7-S2 and §7-S4)

Throwaway. It answers the GitHub-side questions of the design before the
controller is written, and is removed with the rest of `spikes/`.

It never prints the App key, an installation token or an encoded JIT
configuration: secrets are shown as a length and a short hash, ids and
repository names as a short hash, so the output can be pasted into the
ledger. Everything it stores goes in a state directory **outside the
repository** (`--state-dir`, or `RUNNERBOX_SPIKE_DIR`), mode 0700, files 0600.

Standard library only; signing uses `openssl`.

## Steps

1. Write the manifest-flow page from the shipped manifest
   (`docs/guide/app-manifest.json`):

   ```
   python3 spikes/github/spike.py form --name <unique app name> --redirect-url <a page you can see>
   ```

   Open `create-app.html` from the state directory in a browser signed in to
   the account, press the button, then **Create GitHub App** on GitHub.
   GitHub redirects with `?code=...`; the code is single-use and valid for
   an hour.

2. Exchange the code for the App key, typed at a hidden prompt:

   ```
   python3 spikes/github/spike.py convert
   ```

   Then install the App on the private test repository only, with the link
   it prints.

3. Run the checks (installation, polling calls, JIT registration, labels,
   runner group, deprecation endpoint). `--keep` keeps one registration for
   the expiry check; every other one it mints is deleted.

   ```
   python3 spikes/github/spike.py check --repo <owner>/<test repo> --keep
   ```

4. Later, see whether the kept registration expired on its own, and delete it:

   ```
   python3 spikes/github/spike.py runner
   python3 spikes/github/spike.py runner --delete
   ```

No job is run here: job pickup is proven in the runner spike on the test VM.
