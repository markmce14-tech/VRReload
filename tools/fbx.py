"""Minimal binary FBX reader: enough to pull mesh geometry (positions, polygon indices, UVs, normals)
out of the vanilla WorldItems FBX files.
  geoms = read_fbx_meshes(path)  -> list of dict(pos (n,3), idx (m,3) triangles, uv (m,3,2) or None, nrm (m,3,3) or None)
UVs / normals are returned per triangle corner (FBX stores them ByPolygonVertex)."""
import struct, zlib, numpy as np

def _parse(path):
    b = open(path, 'rb').read()
    assert b[:20] == b'Kaydara FBX Binary  ', 'not a binary FBX'
    ver = struct.unpack_from('<I', b, 23)[0]
    wide = ver >= 7500
    hdr = struct.Struct('<QQQ' if wide else '<III')

    def prop(o):
        t = chr(b[o]); o += 1
        if t in 'YCIFDL':
            fmt = {'Y': '<h', 'C': '<?', 'I': '<i', 'F': '<f', 'D': '<d', 'L': '<q'}[t]
            return struct.unpack_from(fmt, b, o)[0], o + struct.calcsize(fmt)
        if t in 'fdlib':
            n, enc, clen = struct.unpack_from('<III', b, o); o += 12
            raw = b[o:o + clen]; o += clen
            if enc: raw = zlib.decompress(raw)
            dt = {'f': '<f4', 'd': '<f8', 'l': '<i8', 'i': '<i4', 'b': '<u1'}[t]
            return np.frombuffer(raw, dt, n), o
        if t in 'SR':
            n = struct.unpack_from('<I', b, o)[0]; o += 4
            return b[o:o + n], o + n
        raise ValueError('bad property type %r at %d' % (t, o - 1))

    def node(o):
        end, nprops, plen = hdr.unpack_from(b, o); o += hdr.size
        if end == 0: return None, o
        nl = b[o]; o += 1; name = b[o:o + nl].decode('ascii', 'replace'); o += nl
        props = []
        for _ in range(nprops):
            v, o = prop(o); props.append(v)
        kids = []
        while o < end:
            k, o = node(o)
            if k is None: break
            kids.append(k)
        return (name, props, kids), end

    o = 27; top = []
    while o < len(b) - hdr.size:
        n, o2 = node(o)
        if n is None: break
        top.append(n); o = o2
    return top

def _find(nodes, name):
    return [n for n in nodes if n[0] == name]

def _child(n, name):
    k = _find(n[2], name)
    return k[0] if k else None

def _layer(geo, lname, dname, iname):
    L = _child(geo, lname)
    if L is None: return None
    data = np.asarray(_child(L, dname)[1][0], float)
    mapping = _child(L, 'MappingInformationType')[1][0].decode()
    ref = _child(L, 'ReferenceInformationType')[1][0].decode()
    ix = _child(L, iname)
    return data, mapping, ref, (np.asarray(ix[1][0]) if ix is not None else None)

def read_fbx_meshes(path):
    top = _parse(path)
    objs = _find(top, 'Objects')[0]
    out = []
    for geo in _find(objs[2], 'Geometry'):
        if _child(geo, 'Vertices') is None: continue
        pos = np.asarray(_child(geo, 'Vertices')[1][0], float).reshape(-1, 3)
        pvi = np.asarray(_child(geo, 'PolygonVertexIndex')[1][0], np.int64)
        # polygons -> triangle fans, remembering polygon-vertex (corner) ids
        tris = []; corners = []; start = 0
        for k, v in enumerate(pvi):
            if v < 0:
                poly = list(range(start, k + 1)); start = k + 1
                for j in range(1, len(poly) - 1):
                    corners.append((poly[0], poly[j], poly[j + 1]))
        corners = np.array(corners, np.int64)
        vid = np.where(pvi < 0, ~pvi, pvi)
        idx = vid[corners]
        def per_corner(layer, dim):
            if layer is None: return None
            data, mapping, ref, ix = layer
            data = data.reshape(-1, dim)
            if mapping == 'ByPolygonVertex':
                sel = ix[corners] if ref == 'IndexToDirect' else corners
            elif mapping in ('ByVertice', 'ByVertex'):
                sel = ix[idx] if ref == 'IndexToDirect' else idx
            else:
                return None
            return data[sel]
        uv = per_corner(_layer(geo, 'LayerElementUV', 'UV', 'UVIndex'), 2)
        nrm = per_corner(_layer(geo, 'LayerElementNormal', 'Normals', 'NormalsIndex'), 3)
        out.append(dict(pos=pos, idx=idx, uv=uv, nrm=nrm))
    return out
