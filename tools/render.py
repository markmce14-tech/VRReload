"""Quick orthographic preview of converted meshes (painter's algorithm, flat shaded, texture sampled
at triangle centroids) with the vanilla mesh outline overlaid. Used to eyeball alignment and part splits.
  python render.py out.png model.x [vanilla.x]      (texture looked up next to the mod's textures)
"""
import sys, os, re, numpy as np
from PIL import Image, ImageDraw
from xfile import read_x_vertices

def read_x_full(path):
    s = open(path, errors='replace').read()
    v, F, _ = read_x_vertices(path)
    uv = None
    m = re.search(r'MeshTextureCoords\s*\w*\s*\{\s*(\d+);', s)
    if m:
        n = int(m.group(1))
        nums = re.findall(r'-?\d+\.\d+(?:e-?\d+)?', s[m.end():m.end() + n * 40])
        uv = np.array(nums[:n * 2], float).reshape(n, 2)
    t = re.search(r'TextureFilename\s*\{\s*"([^"]+)"', s)
    return v, F, uv, t.group(1) if t else None

VIEWS = {  # name: (horizontal axis, vertical axis (up on screen), depth axis, sign of horiz, sign of vert)
    'right': (1, 2, 0, 1, -1),
    'left': (1, 2, 0, -1, -1),
    'top': (1, 0, 2, 1, 1),
}

def panel(v, F, uv, tex, view, size, lo, hi, outline=None, flipz=False):
    h, vv, d, sh, sv = VIEWS[view]
    if flipz:
        sv = -sv
    W, H = size
    img = Image.new('RGB', (W, H), (40, 40, 48))
    dr = ImageDraw.Draw(img)
    span = max((hi[h] - lo[h]) / (W - 20), (hi[vv] - lo[vv]) / (H - 20))
    def proj(p):
        x = (p[..., h] - (lo[h] + hi[h]) / 2) * sh / span + W / 2
        y = -(p[..., vv] - (lo[vv] + hi[vv]) / 2) * sv / span + H / 2
        return np.stack([x, y], -1)
    if outline is not None:
        ov, oF = outline
        P = proj(ov[oF])
        for tri in P:
            dr.polygon([tuple(q) for q in tri], fill=(90, 30, 30))
    a, b, c = v[F[:, 0]], v[F[:, 1]], v[F[:, 2]]
    n = np.cross(b - a, c - a)
    nl = np.linalg.norm(n, axis=1, keepdims=True); nl[nl == 0] = 1; n = n / nl
    light = np.zeros(3); light[d] = 1.0 if view != 'left' else -1.0; light[vv] = 0.5 * sv
    light /= np.linalg.norm(light)
    shade = 0.35 + 0.65 * np.abs(n @ light)
    depth = (a[:, d] + b[:, d] + c[:, d]) / 3 * (1 if view == 'left' else -1)
    if view == 'top':
        depth = -depth if not flipz else depth
    order = np.argsort(depth)
    if tex is not None and uv is not None:
        TA = np.asarray(tex.convert('RGB')).astype(float)
        cu = (uv[F[:, 0]] + uv[F[:, 1]] + uv[F[:, 2]]) / 3
        px = (cu[:, 0].clip(0, 0.9999) * TA.shape[1]).astype(int); py = (cu[:, 1].clip(0, 0.9999) * TA.shape[0]).astype(int)
        col = TA[py, px]
    else:
        col = np.full((len(F), 3), 180.0)
    col = (col * shade[:, None]).clip(0, 255).astype(int)
    P = proj(v[F])
    for i in order:
        dr.polygon([tuple(q) for q in P[i]], fill=tuple(col[i]))
    dr.text((5, 5), view, fill=(255, 255, 0))
    return img

def render(out, xpath, vanilla=None, texdir=None, flipz=False, size=(900, 300)):
    v, F, uv, tname = read_x_full(xpath)
    tex = None
    if tname and texdir and os.path.exists(os.path.join(texdir, tname)):
        tex = Image.open(os.path.join(texdir, tname))
    outline = None; lo, hi = v.min(0), v.max(0)
    if vanilla:
        ov, oF, _ = read_x_vertices(vanilla); outline = (ov, oF)
        lo = np.minimum(lo, ov.min(0)); hi = np.maximum(hi, ov.max(0))
    pad = (hi - lo) * 0.03; lo = lo - pad; hi = hi + pad
    imgs = [panel(v, F, uv, tex, vw, size, lo, hi, outline, flipz) for vw in ('right', 'left', 'top')]
    W, H = size
    sheet = Image.new('RGB', (W, H * 3))
    for i, im in enumerate(imgs):
        sheet.paste(im, (0, i * H))
    sheet.save(out)

def render_parts(out, parts, h=0, vv=1, d=2, size=(1000, 360), zoom=None):
    """parts: list of (pos, idx, rgb). Side view (h horizontal, vv up) and top view (h, d).
    zoom: optional (lo, hi) box to frame."""
    allv = np.vstack([p[0][np.unique(p[1])] for p in parts])
    lo, hi = (allv.min(0), allv.max(0)) if zoom is None else (np.array(zoom[0], float), np.array(zoom[1], float))
    W, H = size
    sheet = Image.new('RGB', (W, H * 2), (40, 40, 48))
    for k, (ax_v, ax_d) in enumerate(((vv, d), (d, vv))):
        img = Image.new('RGB', (W, H), (40, 40, 48)); dr = ImageDraw.Draw(img)
        span = max((hi[h] - lo[h]) / (W - 20), (hi[ax_v] - lo[ax_v]) / (H - 20))
        tris = []
        for pos, idx, rgb in parts:
            a, b, c = pos[idx[:, 0]], pos[idx[:, 1]], pos[idx[:, 2]]
            n = np.cross(b - a, c - a); nl = np.linalg.norm(n, axis=1); nl[nl == 0] = 1
            sh = 0.35 + 0.65 * np.abs(n[:, ax_d]) / nl
            dep = (a[:, ax_d] + b[:, ax_d] + c[:, ax_d]) / 3
            for t in range(len(idx)):
                tris.append((dep[t], [a[t], b[t], c[t]], tuple(int(x * sh[t]) for x in rgb)))
        tris.sort(key=lambda t: t[0])
        for _, pts, col in tris:
            dr.polygon([((p[h] - (lo[h] + hi[h]) / 2) / span + W / 2, -(p[ax_v] - (lo[ax_v] + hi[ax_v]) / 2) / span + H / 2) for p in pts], fill=col)
        dr.text((5, 5), 'side' if k == 0 else 'top', fill=(255, 255, 0))
        sheet.paste(img, (0, k * H))
    sheet.save(out)

if __name__ == '__main__':
    td = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '42', 'media', 'textures', 'weapons', 'firearm')
    render(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None, texdir=os.environ.get('VRRELOAD_TEX', td))
