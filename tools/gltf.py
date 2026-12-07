import json, struct, numpy as np, os
CT={5120:np.int8,5121:np.uint8,5122:np.int16,5123:np.uint16,5125:np.uint32,5126:np.float32}
NC={'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4,'MAT4':16}
class G:
    def __init__(s,path):
        s.dir=os.path.dirname(path); s.d=json.load(open(path,encoding='utf-8'))
        s.bufs=[open(os.path.join(s.dir,b['uri']),'rb').read() for b in s.d['buffers']]
        s.world={}; 
        roots=s.d['scenes'][s.d.get('scene',0)]['nodes']
        for r in roots: s._walk(r,np.eye(4))
    def acc(s,i):
        a=s.d['accessors'][i]; bv=s.d['bufferViews'][a['bufferView']]
        dt=CT[a['componentType']]; n=NC[a['type']]
        off=bv.get('byteOffset',0)+a.get('byteOffset',0)
        stride=bv.get('byteStride',0); isz=np.dtype(dt).itemsize*n
        buf=s.bufs[bv['buffer']]
        if stride and stride!=isz:
            out=np.array([np.frombuffer(buf,dt,n,off+k*stride) for k in range(a['count'])])
        else:
            out=np.frombuffer(buf,dt,a['count']*n,off).reshape(a['count'],n)
        if a.get('normalized') and dt!=np.float32:
            out=out.astype(np.float32)/np.iinfo(dt).max
        return out
    def local(s,n):
        if 'matrix' in n: return np.array(n['matrix'],dtype=float).reshape(4,4).T
        T=np.eye(4);R=np.eye(4);S=np.eye(4)
        if 'translation' in n: T[:3,3]=n['translation']
        if 'rotation' in n:
            x,y,z,w=n['rotation']
            R[:3,:3]=[[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],[2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],[2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]]
        if 'scale' in n: S[0,0],S[1,1],S[2,2]=n['scale']
        return T@R@S
    def _walk(s,i,parent):
        n=s.d['nodes'][i]; w=parent@s.local(n); s.world[i]=w
        for c in n.get('children',[]): s._walk(c,w)
    def mesh_nodes(s):
        return [(i,n) for i,n in enumerate(s.d['nodes']) if 'mesh' in n and i in s.world]
    def prims(s,ni):
        """yield dicts with baked pos, nrm, uv, idx, material, joints(dominant joint node index)"""
        n=s.d['nodes'][ni]; m=s.d['meshes'][n['mesh']]
        for p in m['primitives']:
            at=p['attributes']
            pos=s.acc(at['POSITION']).astype(float)
            nrm=s.acc(at['NORMAL']).astype(float) if 'NORMAL' in at else np.zeros_like(pos)
            uv=s.acc(at['TEXCOORD_0']).astype(float) if 'TEXCOORD_0' in at else np.zeros((len(pos),2))
            idx=s.acc(p['indices']).reshape(-1,3).astype(np.int64) if 'indices' in p else np.arange(len(pos)).reshape(-1,3)
            dom=None
            if 'skin' in n and 'JOINTS_0' in at:
                sk=s.d['skins'][n['skin']]; J=s.acc(at['JOINTS_0']).astype(int); W=s.acc(at['WEIGHTS_0']).astype(float)
                ibm=s.acc(sk['inverseBindMatrices']).reshape(-1,4,4).transpose(0,2,1)
                mats=np.array([s.world[j]@ibm[k] for k,j in enumerate(sk['joints'])])
                P=np.c_[pos,np.ones(len(pos))]; outp=np.zeros((len(pos),3)); outn=np.zeros((len(pos),3))
                for c in range(4):
                    M=mats[J[:,c]]; w=W[:,c:c+1]
                    outp+=w*np.einsum('nij,nj->ni',M,P)[:,:3]
                    outn+=w*np.einsum('nij,nj->ni',M[:,:3,:3],nrm)
                pos=outp; nrm=outn
                dom=np.array(sk['joints'])[J[np.arange(len(J)),W.argmax(1)]]
            else:
                M=s.world[ni]; pos=(np.c_[pos,np.ones(len(pos))]@M.T)[:,:3]
                nrm=nrm@np.linalg.inv(M[:3,:3])
            ln=np.linalg.norm(nrm,axis=1,keepdims=True); ln[ln==0]=1; nrm=nrm/ln
            yield dict(pos=pos,nrm=nrm,uv=uv,idx=idx,mat=p.get('material'),dom=dom)
