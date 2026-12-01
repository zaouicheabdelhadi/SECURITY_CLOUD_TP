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

Fixed: the script now sends every SYN from a different forged source
address in `10.1.26.100-250` - unused by any machine in this sandbox, so
the SYN-ACK replies go nowhere and no RST ever comes back. This is
pre-filled in the skeleton (not one of the two `@@@@` blanks), since the
level text only ever asked students to fill in `DST_IP`/`DST_PORT`; the
level's hint and the script's own comments now explain why the spoofing
is there, so a student reading the file understands the mechanism instead
of finding an unexplained line.

The two other skeleton scripts (`rst_attack_skeleton.py`,
`hijack_skeleton.py`) were already spoofing correctly - they set the
forged packet's source to the real address of the *other* party (server or
client), never the attacker's own address, so they do not have this
problem.

## Still worth testing before assigning

As the README already said: this has not been run against a live
CyberRangeCZ sandbox. Dry-run the Ansible, then walk every level yourself,
paying particular attention to:
* Whether `COUNT = 2000` spoofed SYNs in `synflood_skeleton.py` is enough
  to fill the (now randomized, 5-14) backlog with your `seed` image's
  actual Scapy throughput.
* Whether xinetd/in.telnetd on your `seed` image binds the configured
  `telnet_port` correctly.
