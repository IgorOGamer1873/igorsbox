"""A very small Minecraft client: enters a server in offline mode, without compression, and stays there. Versions 1.20.1 and 1.20.5+."""
import io, json, socket, struct, time, zipfile, zlib

PLAIN = {"network-compression-threshold": -1}  # 26.4 compresses in another way, which this small client does not know


def varint(n):
    out = b""
    while True:
        b, n = n & 127, n >> 7
        out += bytes([b | (128 if n else 0)])
        if not n:
            return out


def text(s):
    return varint(len(s.encode())) + s.encode()


class Door:
    def __init__(self, port):
        self.s = socket.create_connection(("127.0.0.1", port), 10); self.s.settimeout(20); self.port = port; self.zip = False

    def send(self, pid, data=b""):
        p = (b"\0" if self.zip else b"") + varint(pid) + data; self.s.sendall(varint(len(p)) + p)

    def num(self, read):
        n = i = 0
        while True:
            b = read(1)[0]; n |= (b & 127) << 7 * i; i += 1
            if not b & 128:
                return n

    def read(self, n):
        out = b""
        while len(out) < n:
            x = self.s.recv(n - len(out))
            if not x:
                raise EOFError("closed")
            out += x
        return out

    def packet(self):
        data = self.read(self.num(self.read))
        if self.zip:
            at = io.BytesIO(data); size = self.num(at.read); data = zlib.decompress(at.read()) if size else at.read()
        return data[0], data[1:]

    def hello(self, proto, nxt):
        self.send(0, varint(proto) + text("127.0.0.1") + struct.pack(">H", self.port) + varint(nxt))


def protocol(jar):
    with zipfile.ZipFile(jar) as z:
        return json.loads(z.read("version.json"))["protocol_version"]


def knock(port, proto, mc, name="Visita"):
    """-> ("", connection) when the server lets the player in, or (the reason it gives, None)."""
    d = Door(port); d.hello(proto, 2)
    d.send(0, text(name) + (bytes(16) if proto >= 764 else b"\0" if proto >= 761 else b"\0\0" if proto >= 759 else b""))
    while True:  # the login
        pid, data = d.packet()
        if pid == 0:
            d.s.close(); return data.decode(errors="replace"), None
        if pid == 3:
            d.zip = True
        if pid == 2:
            break
    if proto >= 766:  # the settings part, with the numbers of 1.20.5 and newer
        d.send(3)
        while True:
            pid, data = d.packet()
            if pid == 2:
                d.s.close(); return data.decode(errors="replace"), None
            if pid == (15 if tuple(map(int, mc.split(".")[:2])) >= (26, 4) else 14):  # the numbers come from the game: java -DbundlerMainClass=net.minecraft.data.Main -jar server.jar --reports
                d.send(7, varint(0))  # knows no pack: the server sends everything
            if pid == 3:
                d.send(3); break
    return "", d


def stay(d, test, limit=15):
    """Inside the world until test() is true."""
    end = time.time() + limit; d.s.settimeout(0.2)
    while time.time() < end and not test():
        try:
            if not d.s.recv(65536):
                break
        except TimeoutError:
            pass
    return test()
