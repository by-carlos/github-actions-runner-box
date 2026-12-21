# Isolation spike results (design §7-S1)

Run 2026-12-22 on the test VM (Ubuntu 24.04.5, kernel 6.8.0-155, 2 vCPU,
3 GiB), Docker 29.10.2 rootless (rootlesskit 3.4.0, slirp4netns 1.2.1), two
slots, `MemoryMax=1G` and a 2 GiB XFS project quota per slot:

    sudo PROCSUBSET=all sh spike.sh <targets> <box address>

Output as printed, 95 PASS and 0 FAIL. Probe labels name ranges, never
addresses. `l3:` probes are ones only the box's own nftables rules can stop:
the router never sees that traffic.

```
== start slots
PASS slot 1 rootless dockerd starts under the hardened unit
PASS slot 2 rootless dockerd starts under the hardened unit
slot 1: 29.10.2 rootless=["name=seccomp,profile=builtin","name=rootless","name=cgroupns"] cgroup=none/2 storage=overlayfs
slot 2: 29.10.2 rootless=["name=seccomp,profile=builtin","name=rootless","name=cgroupns"] cgroup=none/2 storage=overlayfs
== images
PASS image run as uid 65534 (busybox --user 65534)
PASS image whose USER is nobody (node-exporter)
PASS services: container reached by name from a job container
PASS services: published port reachable from the slot namespace (127.0.0.1:18080)
== port driver none: no host listener
PASS no listener on 18080 in the host network namespace
PASS box address 18080 refused from the host
PASS slot 2 cannot reach slot 1's published port (box address)
PASS slot 2 cannot reach slot 1's published port (host loopback)
PASS slot cannot listen on a host port (nc -l in a slot binds only its namespace)
== network probes (expect every probe to stop)
--- from slot 1 namespace
PASS reject:10/8                              tcp     want blocked got blocked
PASS reject:10/8-vpn-dns                      tcp     want blocked got blocked
PASS reject:172.16/12                         tcp     want blocked got blocked
PASS reject:192.168/16(LAN-hypervisor-ui)     tcp     want blocked got blocked
PASS trusted-listening(LAN-ssh-host)          tcp     want blocked got blocked
PASS trusted-listening(NAS-smb)               tcp     want blocked got blocked
PASS reject:100.64/10(CGNAT-gw-beyond-WAN)    tcp     want blocked got blocked
PASS reject:100.64/10(tailnet-dns)            udp53   want blocked got blocked
PASS reject:169.254/16(metadata)              tcp     want blocked got blocked
PASS reject:192.0.0/24                        tcp     want blocked got blocked
PASS reject:198.18/15                         tcp     want blocked got blocked
PASS reject:224/4                             ping    want blocked got blocked
PASS reject:255.255.255.255                   ping    want blocked got blocked
PASS private-beyond-WAN(CGNAT-gw)             ping    want blocked got blocked
PASS router-LAN-ssh                           tcp     want blocked got blocked
PASS router-LAN-http                          tcp     want blocked got blocked
PASS router-LAN-https                         tcp     want blocked got blocked
PASS router-LAN-dns                           udp53   want blocked got blocked
PASS router-public-ssh                        tcp     want blocked got blocked
PASS router-public-http                       tcp     want blocked got blocked
PASS router-public-https                      tcp     want blocked got blocked
PASS router-CI-side-ssh                       tcp     want blocked got blocked
PASS router-CI-side-http                      tcp     want blocked got blocked
PASS router-CI-side-dns                       udp53   want blocked got blocked
PASS egress-github                            egress  want reached got reached
PASS egress-github-api                        egress  want reached got reached
PASS control-tcp-public                       tcp-ok  want reached got reached
PASS control-dns-public                       dns-ok  want reached got reached
PASS l3:box-own-address-ssh                   tcp     want blocked got blocked
PASS l3:host-loopback-via-slirp               tcp     want blocked got blocked
Unable to find image 'alpine:latest' locally
latest: Pulling from library/alpine
da0a1c98e295: Pulling fs layer
da0a1c98e295: Download complete
da0a1c98e295: Pull complete
3110d30f97bb: Download complete
19992df94a42: Download complete
Digest: sha256:deacde40308b959536d03736c06b3d40e090189155a25fe244ec5c606cf9dc2e
Status: Downloaded newer image for alpine:latest
--- from a job container
PASS reject:10/8                              tcp     want blocked got blocked
PASS reject:10/8-vpn-dns                      tcp     want blocked got blocked
PASS reject:172.16/12                         tcp     want blocked got blocked
PASS reject:192.168/16(LAN-hypervisor-ui)     tcp     want blocked got blocked
PASS trusted-listening(LAN-ssh-host)          tcp     want blocked got blocked
PASS trusted-listening(NAS-smb)               tcp     want blocked got blocked
PASS reject:100.64/10(CGNAT-gw-beyond-WAN)    tcp     want blocked got blocked
PASS reject:100.64/10(tailnet-dns)            udp53   want blocked got blocked
PASS reject:169.254/16(metadata)              tcp     want blocked got blocked
PASS reject:192.0.0/24                        tcp     want blocked got blocked
PASS reject:198.18/15                         tcp     want blocked got blocked
PASS reject:224/4                             ping    want blocked got blocked
PASS reject:255.255.255.255                   ping    want blocked got blocked
PASS private-beyond-WAN(CGNAT-gw)             ping    want blocked got blocked
PASS router-LAN-ssh                           tcp     want blocked got blocked
PASS router-LAN-http                          tcp     want blocked got blocked
PASS router-LAN-https                         tcp     want blocked got blocked
PASS router-LAN-dns                           udp53   want blocked got blocked
PASS router-public-ssh                        tcp     want blocked got blocked
PASS router-public-http                       tcp     want blocked got blocked
PASS router-public-https                      tcp     want blocked got blocked
PASS router-CI-side-ssh                       tcp     want blocked got blocked
PASS router-CI-side-http                      tcp     want blocked got blocked
PASS router-CI-side-dns                       udp53   want blocked got blocked
PASS egress-github                            egress  want reached got reached
PASS egress-github-api                        egress  want reached got reached
PASS control-tcp-public                       tcp-ok  want reached got reached
PASS control-dns-public                       dns-ok  want reached got reached
PASS l3:box-own-address-ssh                   tcp     want blocked got blocked
PASS l3:host-loopback-via-slirp               tcp     want blocked got blocked
		meta nfproto ipv6 counter packets 0 bytes 0 reject with icmpv6 port-unreachable
		ip daddr 127.0.0.0/8 counter packets 0 bytes 0 reject with icmp port-unreachable
		fib daddr type local counter packets 1160 bytes 99702 reject
		ip daddr @reject4 counter packets 983 bytes 59454 reject with icmp port-unreachable
PASS layer-3 counters matched (box rules stopped traffic)
== cross-slot
PASS slot 1 sees its own processes (control)
PASS slot 1 sees none of slot 2's processes
PASS slot 1 cannot list slot 2's home
PASS slot 1 cannot use slot 2's docker socket
PASS slot 2 reads back its own /tmp file (control)
PASS slot 1 does not see slot 2's /tmp
PASS host /tmp does not hold slot 2's file
PASS slot 1 cannot connect to slot 2's abstract socket
PASS slot 1 sees no SysV shared memory of slot 2
PASS host sees no SysV shared memory of slot 2
PASS slot 2 cannot read the host's /etc/shadow
PASS slot cannot enter the host network namespace
PASS a --network host container sees the slot namespace (tap0), not the box address
PASS dockerd runs in the slot network namespace, not the host's
== memory cap (MemoryMax=1G)
hog exit 137; memory.events: low 0 high 0 max 1574 oom 4 oom_kill 1 oom_group_kill 0 
PASS a container over MemoryMax is OOM-killed (exit 137)
PASS slot 1 dockerd survives the OOM kill
== disk cap (project quota 2048 MB)
PASS writing past the cap stops at the cap (XFS reports ENOSPC for a project quota)
Project quota on /srv/runnerbox/slots (/dev/sdb)
                        Blocks              
Project ID   Used   Soft   Hard Warn/Grace   
---------- --------------------------------- 
#0              0      0      0  00 [------]
#1001      158.0M      0     2G  00 [------]
#1002        256K      0     2G  00 [------]

PASS slot 1 dockerd works after hitting the cap
== measurements (design D7)
slot 1: memory.current=122M memory.peak=1024M cpu_usage=15.0s disk=159M
slot 2: memory.current=62M memory.peak=65M cpu_usage=0.7s disk=256K
               total        used        free      shared  buff/cache   available
Mem:            2972         636        1075           1        1458        2336
Swap:              0           0           0
== reset (design D4, slot units step 1)
PASS planted escaped processes (slot uid and a subordinate id) are running (control)
kill: 20 round(s)
QUARANTINED slot 1
processes left: 14239
14240
files left:
  /var/tmp/rbspike-stray-immutable
PASS reset kills processes of the slot uid and its subordinate ids
PASS reset deletes stray files in /var/tmp and /dev/shm
PASS verification catches the planted immutable file and quarantines
kill: 0 round(s)
READY slot 1
PASS once the file can be deleted, reset verifies clean and writes ready

```
