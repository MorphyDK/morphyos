"""Starts MorphyOS for the tests. The only difference: it waits seconds instead of minutes."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import server  # noqa: E402

server.my_names = lambda: (["10.9.9.9"], ["morphyos"])
server.SURE, server.SETTLE, server.phone.WAIT = 3, 5, 6
server.do_latest = lambda _cfg, now=False: None         # the tests must not depend on the internet
server.do_logos = lambda _cfg: None
real = server.answers
server.answers = lambda url: real(url.replace("10.9.9.101:32400", f"127.0.0.1:{os.environ.get('PLEX', '1')}"))      # a pretend Plex
every = server.every
server.every = lambda sec, fn, first=0: every(2 if fn is server.do_doors else sec, fn, first)
server.main()
