import os, socket
s = socket.socket(socket.AF_UNIX); s.settimeout(2); s.connect(f"/run/user/{os.getuid()}/corridor-canli.sock"); s.sendall(b'{"op":"dur"}\n'); s.recv(200)
