import numpy as np, itertools
def rotations():
    out=[]
    for perm in itertools.permutations(range(3)):
        for signs in itertools.product([1,-1],repeat=3):
            R=np.zeros((3,3))
            for i,(p,s) in enumerate(zip(perm,signs)): R[i,p]=s
            if np.linalg.det(R)>0: out.append(R)
    return out
def samples(v,F,n=20000):
    a,b,c=v[F[:,0]],v[F[:,1]],v[F[:,2]]
    area=np.linalg.norm(np.cross(b-a,c-a),axis=1); p=area/area.sum()
    rng=np.random.default_rng(0); k=rng.choice(len(F),n,p=p)
    r1=np.sqrt(rng.random(n))[:,None]; r2=rng.random(n)[:,None]
    return (1-r1)*a[k]+r1*(1-r2)*b[k]+r1*r2*c[k]
def vox(pts,lo,hi,res=40):
    g=np.zeros((res,)*3,bool)
    ij=((pts-lo)/(hi-lo)*(res-1)).round().astype(int).clip(0,res-1)
    g[ij[:,0],ij[:,1],ij[:,2]]=True
    return g
def fit(src_pts,dst_pts,length_axis=1):
    dlo,dhi=dst_pts.min(0),dst_pts.max(0); dlen=dhi[length_axis]-dlo[length_axis]
    best=[]
    for R in rotations():
        p=src_pts@R.T; lo,hi=p.min(0),p.max(0)
        s=dlen/(hi[length_axis]-lo[length_axis])
        p=p*s; c=(p.min(0)+p.max(0))/2; d=(dlo+dhi)/2
        p=p-c+d
        lo2=np.minimum(p.min(0),dlo); hi2=np.maximum(p.max(0),dhi)
        A=vox(p,lo2,hi2); B=vox(dst_pts,lo2,hi2)
        # dilate a bit for tolerance
        from numpy import logical_or as o
        def dil(g):
            h=g.copy()
            for ax in range(3):
                h=o(h,np.roll(g,1,ax)); h=o(h,np.roll(g,-1,ax))
            return h
        iou=(dil(A)&dil(B)).sum()/(dil(A)|dil(B)).sum()
        best.append((iou,R,s,d-c))
    best.sort(key=lambda t:-t[0])
    return best
