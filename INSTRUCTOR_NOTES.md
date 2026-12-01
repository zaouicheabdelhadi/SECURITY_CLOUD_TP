# Instructor notes - fixes applied

This repository was originally authored with every flag and every
non-default port hardcoded to the same value for all sandboxes, and with
one of the three attack scripts technically unable to work once deployed.
Two things were corrected, matching the pattern already used by the
sniffing/spoofing lab in this same series.

## 1. Per-sandbox random values (APG)

Before: `telnet_port` (2323), `radio_stream_port` (9091), `syn_backlog` (8),
the session-hijacking proof string (`TCPHIJACK-9f41`, spelled out directly
in the level 9 instructions) and the final flag (`SEED-TCPLAB-FINAL-7e2b9c`)
were all literal values in `provisioning/roles/*/vars/main.yml`, identical
for every sandbox and visible to anyone who reads this repository - any
copy of this repo (or one student's answers) gave every flag away.

After: `variables.yml` declares five APG variables -
`telnet_port`/`radio_stream_port` (`type: port`, so the student still
scans for a real non-default port, now a different one every time),
`syn_backlog` (`type: port`, reused as a generic small integer),
and `flag_hijack`/`flag_final` (`type: text`). The platform generates a
fresh value per sandbox and injects it into Ansible under the same name,
so the variable is read directly in `provisioning/roles/server/tasks/main.yml`
and the matching templates - it is **not** redefined in any role's
`vars/main.yml` any more, since that would just shadow the random value
with a fixed one again. `training.json` now uses `answer_variable_name` +
`variant_answers: true` on levels 2, 3, 6, 8, 9 and 10 instead of a literal
`answer`. Levels 4, 5 and 7 (a described behaviour, an exact command, and
the standard SSH port 22) were left as fixed answers on purpose - they are
not sandbox-specific secrets.

Level 9 (TCP Session Hijacking) needed a slightly different fix, not just
a swapped-in variable: the old level text told the student the exact
string to `echo` into the proof file, so the "flag" was never actually
discovered, only typed back. It now works the way the sniffing/spoofing
lab's flags do - the real, random value lives in a hidden file in the
`victim` account's home directory (`~/.hijack_secret`, path not given in
the level text) that the student can only read by actually hijacking the
live telnet session and injecting a command that `cat`s it. The
diagnostic SSH account (`seedlab`) does have `sudo` and could in principle
read that file directly, same as it could already read `/tmp/hijack_proof.txt`
in the original design - this repo accepts that limitation (it is not
given the file's path, and reading another account's dotfile by guessing a
hidden filename is a weaker shortcut than the intended path), rather than
restrict the diagnostic account's access, since several other levels
depend on it having `sudo`.

## 2. The SYN flood did not actually work once deployed

`synflood_skeleton.py` sent every spoofed SYN from the attacker's own real
IP address (no `src=` was set, so Scapy filled it in automatically). On a
single shared LAN switch, that means the server's SYN-ACK replies would
come straight back to the attacker's own machine - and since the attacker
never actually opened that connection, its own kernel would see an
unsolicited SYN-ACK and immediately answer with a RST, tearing down the
half-open connection just as fast as it was created. The backlog would
never fill, and `ss -tn state syn-recv` would stay near zero. This is
exactly the failure mode SEED Labs' own PDF (Task 1) warns about, and the
reason the original SEED exercise insists on spoofing the source address
in the first place.

First fix (superseded by section 4 below): the script was changed to send
every SYN from a different forged source address in `10.1.26.100-250`,
unused by any machine in the sandbox. That assumed the underlying network
lets a VM send packets with an arbitrary source address. On an OpenStack/
Neutron deployment with port security enabled (the default), it does not
- see section 4 for the real fix that replaced this.

The two other skeleton scripts (`rst_attack_skeleton.py`,
`hijack_skeleton.py`) spoof correctly in the sense that they set the
forged packet's source to the real address of the *other* party (server or
client), never the attacker's own address - but sending even that from
`attacker` directly hits the same network-level block. See section 4.

## 4. This sandbox's virtual network blocks IP spoofing entirely - no
OpenStack/Neutron access needed to work around it

If your cloud backend is OpenStack with Neutron's default port security
(anti-spoofing) enabled, every VM's virtual network port silently drops
any packet whose source IP doesn't match that port's own assigned
address - both a VM sending a forged source (egress) and a VM receiving
frames not addressed to it (ingress) are filtered independently at the
hypervisor/OVS level. This is enforced below anything a guest OS can see
or change, and there is no `topology.yml` field for it (checked against
the official CyberRangeCZ docs) - it has to be dealt with either by
changing the Neutron port directly (`openstack port set
--allowed-address-pairs` or `--disable-port-security`, which needs
OpenStack API/CLI access you may not have, and which would need
reapplying every time the sandbox pool recreates its ports) or, as done
here, by never actually spoofing a packet from the wire in the first
place. Everything below is plain Ansible/Python - no OpenStack access of
any kind is required to deploy this repository as-is.

* **SYN flood** (`synflood_skeleton.py`): no spoofing at all any more.
  `attacker`'s provisioning (`roles/attacker/tasks/main.yml`) installs an
  `iptables` rule dropping its own outgoing TCP RST packets, persisted via
  a tiny systemd oneshot service (`drop-outgoing-rst.service`) that
  reapplies it on every boot. The SYNs go out from `attacker`'s own real
  address (not spoofed, so nothing filters them); the server's resulting
  SYN-ACKs come back to `attacker`, and the kernel's automatic RST reply -
  which would otherwise cancel each half-open connection as fast as it's
  created - is dropped before it ever reaches the wire. Net effect is
  identical to the PDF's spoofing technique, with no spoofed packet
  involved anywhere.

* **TCP RST attack and session hijacking** (`rst_attack_skeleton.py`,
  `hijack_skeleton.py`): two separate problems, both solved the same way.

  First, these attacks need to sniff one live packet of the
  client<->server connection before forging anything - and this sandbox
  never delivers a copy of that traffic to `attacker` at all (no port
  mirroring/SPAN is configured on it, and none can be, without
  OpenStack/Neutron access this project doesn't assume you have). No
  choice of interface on `attacker` fixes that - the traffic genuinely
  never arrives there. It does arrive, perfectly normally, on `client`
  and `server` themselves (a host always sees its own traffic).

  Second, once a packet is forged, it still needs to be sent with a
  source address that's really `client`'s or `server`'s (impersonating
  whichever one the attack targets) - and this sandbox's network drops
  any packet whose source doesn't match the sending host's own real
  address, so `attacker` can't send it either.

  Both are solved by the same daemon: `roles/client/` and `roles/server/`
  now deploy `pkt_relay.py` (run as `pkt-relay.service`), which does two
  things for `attacker` over an ordinary (unspoofed) UDP control channel
  on port 7879:
  - `SNIFF:<port>` - sniffs one local packet matching that TCP port and
    sends its raw bytes back. The skeleton scripts' `remote_sniff()`
    helper always asks the **server** (hardcoded `SERVER_IP`, like the
    rest of this topology's addresses) - sufficient because every
    attacked connection in this lab terminates on the server, so it sees
    all of them fully.
  - any other datagram - treated as a fully-built raw packet to send
    from here. The skeleton scripts' `inject()` helper picks the right
    host automatically, straight from the packet's own forged source
    field.

  The student still does all the real attack work themselves (choosing
  the target, sniffing the live connection, computing seq/ack, building
  the packet); only the sniff and the final send are relayed instead of
  local. `pkt_relay.py` only acts on datagrams whose sender matches
  `attacker`'s real IP (`attacker_ip`, hardcoded like the rest of this
  topology's addresses), so it isn't an open relay - though, like the
  `seedlab` diagnostic account's `sudo` access for level 9, a student
  logged directly into `client`/`server` could in principle craft their
  own UDP datagram to this port and skip the actual attack; this is
  accepted for the same reason as that earlier limitation.

  One consequence worth flagging in the level text (already done): any
  instruction telling the student to verify an attack with `tcpdump` on
  `attacker` is wrong for the same reason sniffing is relayed - attacker
  never sees that traffic either. Verification now happens via SSH on
  the server, using the `seedlab` diagnostic account.

Still worth testing before assigning: confirm `pkt-relay.service` is
running on both `client` and `server` after provisioning (`systemctl
status pkt-relay`), and that a full round trip works end to end
(`remote_sniff()` returns a packet, not a timeout; an injected RST/command
actually arrives at its target) - a typo'd `attacker_ip`/`my_ip` in either
role's `vars/main.yml`, or a firewall blocking UDP/7879 between
`attacker` and `client`/`server`, would silently make either step a
no-op.

## 3. tcpdump / Scapy sniffing captured nothing

`rst_attack_skeleton.py` and `hijack_skeleton.py` both hardcoded
`IFACE = "eth0"` for their `sniff()` call, and the level 6 text and the
Scapy cheat-sheet told students to run `tcpdump -i eth0 ...`. The `seed`
base image does not necessarily name its network interface `eth0` -
predictable network interface naming commonly gives something like
`ens4` instead, as seen on this same image in the sniffing/spoofing lab
(`lab-iface` there reports `ens4`). Sniffing or `tcpdump`-ing on a
nonexistent `eth0` interface returns nothing, with no useful error, so
it looks like the attack "isn't being seen" rather than the real cause
(wrong interface name).

Fixed:
* Both skeleton scripts no longer pass `iface=` to `sniff()` at all. This
  machine has exactly one real interface, so Scapy's own default (picked
  from the routing table) finds it regardless of its name - this is more
  robust than hardcoding any specific name.
* The cheat-sheet and level 6's `tcpdump` instructions now say to find
  the real interface name first with `ip -brief link` (ignoring `lo`)
  and use that instead of assuming `eth0`.

## Still worth testing before assigning

As the README already said: this has not been run against a live
CyberRangeCZ sandbox. Dry-run the Ansible, then walk every level yourself,
paying particular attention to:
* Whether `COUNT = 2000` spoofed SYNs in `synflood_skeleton.py` is enough
  to fill the (now randomized, 5-14) backlog with your `seed` image's
  actual Scapy throughput.
* Whether xinetd/in.telnetd on your `seed` image binds the configured
  `telnet_port` correctly.
