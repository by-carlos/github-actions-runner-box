# Security

## Report a problem privately

Use GitHub's private vulnerability reporting: the **Security** tab of this
repository, then **Report a vulnerability**. If the button is not there, open
an issue that only asks for a private way to reach the maintainer, with no
detail about the problem.

Say what a job, or someone on the network, can do that it should not, how to
reproduce it, and which version or commit you used. Leave out your own
hostnames, addresses, keys and tokens.

This is a small project with no promised response time. Please give a fix a
reasonable chance before you publish.

## Supported versions

Only the latest release. A fix goes to the newest code and ships with the next
release. [What has been verified](docs/threat-model.md#what-has-been-verified)
says which parts have run on a real box and which have not.

## In scope

Anything that breaks a control in [the threat model](docs/threat-model.md), for
example:

- a job reading the App key or an installation token;
- a job reaching the LAN, the router, the hypervisor or the box's own services;
- a job affecting another job, or leaving something behind for the next one;
- a runner registered for a public repository, a fork or another account's
  repository;
- a secret printed to a log, the status file or the metrics page;
- the installer, provisioner or router script weakening the machine it runs on.

## Out of scope

- Bugs in the Linux kernel, the hypervisor, Docker or the Actions runner
  themselves. Report those to their projects; tell us if the box should defend
  against one.
- Setups the project does not support: the box in a container, on the same
  network as your LAN with no outside layer, or serving public repositories.
- What the threat model lists as
  [not stopped](docs/threat-model.md#what-the-box-does-not-stop), and the
  residual risks in its tables. Ideas that shrink one are welcome as ordinary
  issues.
