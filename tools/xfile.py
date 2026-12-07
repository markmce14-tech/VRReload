import re, numpy as np
def read_x_vertices(path):
    s=open(path,errors='replace').read()
    m=re.search(r'\n\s*Mesh(?:\s+[\w\-]+)?\s*\{\s*(\d+);',s)   # names may have '-' (JS-3T_Tactical_Shotgun)
    n=int(m.group(1)); body=s[m.end():]
    nums=re.findall(r'-?\d+\.\d+(?:e-?\d+)?',body[:n*80])
    v=np.array(nums[:n*3],float).reshape(n,3)
    # faces
    rest=body[body.index(';;')+2:]
    fm=re.match(r'\s*(\d+);',rest); nf=int(fm.group(1))
    faces=re.findall(r'(\d+);(\d+),(\d+),(\d+)(?:,(\d+))?;',rest[fm.end():])[:nf]
    F=[]
    for f in faces:
        k=int(f[0]); idx=[int(x) for x in f[1:1+k]]
        F.append(idx[:3]);
        if k==4: F.append([idx[0],idx[2],idx[3]])
    nm=re.search(r'MeshNormals\s*\{\s*(\d+);',s)
    nn=int(nm.group(1)); nums=re.findall(r'-?\d+\.\d+(?:e-?\d+)?',s[nm.end():nm.end()+nn*80])
    N=np.array(nums[:nn*3],float).reshape(nn,3)
    return v,np.array(F),N

HEADER=None
def write_x(path,template_path,frame,pos,nrm,uv,tris,texname):
    global HEADER
    t=open(template_path,errors='replace').read()
    head=t[:t.index('\nMaterial ')]
    L=[head.rstrip('\n'),'','Material Material__0 {',' 1.000000;1.000000;1.000000;1.000000;;',' 9.999999;',' 0.000000;0.000000;0.000000;;',' 0.000000;0.000000;0.000000;;','',' TextureFilename {','  "%s";'%texname,' }','}','',
       'Frame %s {'%frame,' ',' FrameTransformMatrix {','  1.000000,0.000000,0.000000,0.000000,0.000000,1.000000,0.000000,0.000000,0.000000,0.000000,1.000000,0.000000,0.000000,0.000000,0.000000,1.000000;;',' }','',' Mesh %s {'%frame]
    n=len(pos)
    L.append('  %d;'%n)
    L+=['  %.6f;%.6f;%.6f;%s'%(p[0],p[1],p[2],',' if i<n-1 else ';') for i,p in enumerate(pos)]
    L.append('  %d;'%len(tris))
    L+=['  3;%d,%d,%d;%s'%(a,b,c,',' if i<len(tris)-1 else ';') for i,(a,b,c) in enumerate(tris)]
    L+=['',"  MeshNormals {",'   %d;'%n]
    L+=['   %.6f;%.6f;%.6f;%s'%(p[0],p[1],p[2],',' if i<n-1 else ';') for i,p in enumerate(nrm)]
    L.append('   %d;'%len(tris))
    L+=['   3;%d,%d,%d;%s'%(a,b,c,',' if i<len(tris)-1 else ';') for i,(a,b,c) in enumerate(tris)]
    L+=['  }','','  MeshMaterialList {','   1;','   %d;'%len(tris)]
    L+=['   0%s'%(',' if i<len(tris)-1 else ';') for i in range(len(tris))]
    L+=['   {Material__0}','  }','','  MeshTextureCoords c1 {','   %d;'%n]
    L+=['   %.6f;%.6f;%s'%(p[0],p[1],',' if i<n-1 else ';') for i,p in enumerate(uv)]
    L+=['  }',' }','}','']
    open(path,'w',newline='\n').write('\n'.join(L))
