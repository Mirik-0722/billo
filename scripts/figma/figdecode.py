"""Decode a Figma .fig canvas (fig-kiwi) into JSON. Usage: figdecode.py canvas.fig out.json"""
import json
import struct
import subprocess
import sys
import zlib


class Buf:
    def __init__(self, data):
        self.d = data
        self.i = 0

    def byte(self):
        b = self.d[self.i]
        self.i += 1
        return b

    def varuint(self):
        shift = res = 0
        while True:
            b = self.byte()
            res |= (b & 127) << shift
            shift += 7
            if not b & 128 or shift >= 35:
                return res

    def varint(self):
        v = self.varuint()
        return ~(v >> 1) if v & 1 else v >> 1

    def varuint64(self):
        shift = res = 0
        while True:
            b = self.byte()
            if shift == 56:
                return res | (b << 56)
            res |= (b & 127) << shift
            shift += 7
            if not b & 128:
                return res

    def varint64(self):
        v = self.varuint64()
        return ~(v >> 1) if v & 1 else v >> 1

    def float(self):
        first = self.byte()
        if first == 0:
            return 0.0
        b1, b2, b3 = self.d[self.i:self.i + 3]
        self.i += 3
        bits = first | (b1 << 8) | (b2 << 16) | (b3 << 24)
        bits = ((bits << 23) | (bits >> 9)) & 0xFFFFFFFF
        return round(struct.unpack("<f", struct.pack("<I", bits))[0], 4)

    def string(self):
        j = self.d.index(0, self.i)
        s = self.d[self.i:j].decode("utf-8", "replace")
        self.i = j + 1
        return s


BUILTIN = {-1: "bool", -2: "byte", -3: "int", -4: "uint", -5: "float", -6: "string", -7: "int64", -8: "uint64"}


def read_schema(data):
    b = Buf(data)
    defs = []
    for _ in range(b.varuint()):
        name = b.string()
        kind = b.byte()
        fields = []
        for _ in range(b.varuint()):
            fname = b.string()
            ftype = b.varint()
            is_array = b.byte()
            value = b.varuint()
            fields.append((fname, ftype, is_array, value))
        defs.append((name, kind, fields))
    return defs


def decoder(defs):
    by_index = defs

    def read(b, t):
        if t < 0:
            kind = BUILTIN[t]
            if kind == "bool":
                return bool(b.byte())
            if kind == "byte":
                return b.byte()
            if kind == "int":
                return b.varint()
            if kind == "uint":
                return b.varuint()
            if kind == "float":
                return b.float()
            if kind == "string":
                return b.string()
            if kind == "int64":
                return b.varint64()
            return b.varuint64()
        name, kind, fields = by_index[t]
        if kind == 0:  # enum
            v = b.varuint()
            for fname, _, _, value in fields:
                if value == v:
                    return fname
            return v
        if kind == 1:  # struct
            return {f[0]: read_field(b, f) for f in fields}
        out = {}
        lookup = {f[3]: f for f in fields}
        while True:
            fid = b.varuint()
            if fid == 0:
                return out
            f = lookup[fid]
            out[f[0]] = read_field(b, f)

    def read_field(b, f):
        _, ftype, is_array, _ = f
        if is_array:
            n = b.varuint()
            if ftype == -2:  # byte[]: keep as base64
                import base64
                v = base64.b64encode(b.d[b.i:b.i + n]).decode()
                b.i += n
                return v
            return [read(b, ftype) for _ in range(n)]
        return read(b, ftype)

    return read


def main():
    raw = open(sys.argv[1], "rb").read()
    assert raw[:8] == b"fig-kiwi"
    pos = 12
    chunks = []
    while pos < len(raw):
        n = struct.unpack("<I", raw[pos:pos + 4])[0]
        chunks.append(raw[pos + 4:pos + 4 + n])
        pos += 4 + n

    def inflate(c):
        if c[:4] == b"\x28\xb5\x2f\xfd":
            return subprocess.run(["zstd", "-d", "-c"], input=c, capture_output=True, check=True).stdout
        return zlib.decompress(c, -15)

    defs = read_schema(inflate(chunks[0]))
    root = next(i for i, d in enumerate(defs) if d[0] == "Message")
    msg = decoder(defs)(Buf(inflate(chunks[1])), root)
    json.dump(msg, open(sys.argv[2], "w"), ensure_ascii=False)
    print("nodes:", len(msg.get("nodeChanges", [])), "blobs:", len(msg.get("blobs", [])))


main()
