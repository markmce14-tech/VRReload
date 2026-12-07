import numpy as np
def weld_components(pos,idx):
    key=np.round(pos/1e-4).astype(np.int64)
    _,inv=np.unique(key,axis=0,return_inverse=True); inv=inv.ravel()
    parent=list(range(inv.max()+1))
    def find(a):
        while parent[a]!=a:
            parent[a]=parent[parent[a]]; a=parent[a]
        return a
    for a,b,c in inv[idx]:
        ra=find(a); parent[find(b)]=ra; parent[find(c)]=ra
    return np.array([find(x) for x in inv[idx[:,0]]])

