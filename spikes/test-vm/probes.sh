#!/bin/sh
# Root probes from the test VM (design D8). Run as root on the test VM:
#   sudo sh probes.sh <file of "label kind target [port]" lines>
# kind: tcp (connect must fail), ping (must fail), udp53 (DNS query must
# fail), onlink (TCP to target forced on-link through the VM's interface,
# must fail), egress (HTTPS must succeed); tcp-ok and dns-ok are positive
# controls that must succeed, so a missing tool cannot fake a block. Prints one PASS/FAIL line each.
# Targets live only in the input file, which is never committed.
[ "$(id -u)" = 0 ] || { echo "run as root"; exit 2; }
for t in nc dig curl ip; do command -v $t >/dev/null || { echo "missing $t"; exit 2; }; done
IF=$(ip -4 route show default | awk '{print $5; exit}')
fail=0
while read -r label kind target port; do
  case "$label" in ''|\#*) continue ;; esac
  case "$kind" in
    tcp)    if timeout 4 nc -z -w3 "$target" "$port" 2>/dev/null; then r=reached; else r=blocked; fi; want=blocked ;;
    ping)   if ping -c1 -W2 "$target" >/dev/null 2>&1; then r=reached; else r=blocked; fi; want=blocked ;;
    udp53)  if timeout 4 dig +time=2 +tries=1 @"$target" github.com >/dev/null 2>&1; then r=reached; else r=blocked; fi; want=blocked ;;
    onlink) ip route replace "$target/32" dev "$IF"
            if timeout 4 nc -z -w3 "$target" "$port" 2>/dev/null; then r=reached; else r=blocked; fi
            ip route del "$target/32" dev "$IF"; want=blocked ;;
    tcp-ok) if timeout 4 nc -z -w3 "$target" "$port" 2>/dev/null; then r=reached; else r=blocked; fi; want=reached ;;
    dns-ok) if timeout 4 dig +time=2 +tries=1 @"$target" github.com >/dev/null 2>&1; then r=reached; else r=blocked; fi; want=reached ;;
    egress) if curl -sS -m8 -o /dev/null "https://$target/"; then r=reached; else r=blocked; fi; want=reached ;;
    *) echo "unknown kind $kind"; exit 2 ;;
  esac
  if [ "$r" = "$want" ]; then v=PASS; else v=FAIL; fail=1; fi
  printf '%-4s %-40s %-7s want %-7s got %s\n' "$v" "$label" "$kind" "$want" "$r"
done < "${1:-/dev/stdin}"
exit $fail
