import numpy as np, os, sys
from PIL import Image
from gltf import G
from xfile import read_x_vertices, write_x
from align import fit, samples
U=os.environ.get('VRRELOAD_SOURCES',os.path.expanduser('~/Downloads/').replace(os.sep,'/'))   # sources live in U+'Guns/<name>/scene.gltf'
V='C:/Program Files (x86)/Steam/steamapps/common/ProjectZomboid/media/models_X/weapons/firearm/'
OUT=os.environ.get('VRRELOAD_OUT',os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','42','media')).replace(os.sep,'/')+'/')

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

class Part:
    def __init__(s,pos,nrm,uv,idx,region=(0,0,1,1)):
        s.pos,s.nrm,s.uv,s.idx,s.region=pos,nrm,uv,idx,region
    def sub(s,mask):
        return Part(s.pos,s.nrm,s.uv,s.idx[mask],s.region)

def merge(parts,R,sc,t,offset=None):
    P=[];N=[];UV=[];T=[];off=0
    for prt,shift in parts:
        tri=prt.idx
        # per-triangle UV wrap into [0,1)
        tu=prt.uv[tri]  # (n,3,2)
        sh=np.floor(tu.min(1)+1e-6)  # (n,2)
        # build unique (vertex, shift) ids
        keys=np.c_[tri.reshape(-1),np.repeat(sh,3,axis=0)]
        uk,inv=np.unique(keys,axis=0,return_inverse=True); inv=inv.ravel()
        vid=uk[:,0].astype(int)
        uv=prt.uv[vid]-uk[:,1:3]
        uv=np.clip(uv,0,1)
        x0,y0,w,h=prt.region
        uv=np.c_[x0+uv[:,0]*w,y0+uv[:,1]*h]
        p=(prt.pos[vid]@R.T)*sc+t
        if shift is not None: p=p+shift
        n=prt.nrm[vid]@R.T
        P.append(p);N.append(n);UV.append(uv);T.append(inv.reshape(-1,3)+off);off+=len(vid)
    P=np.vstack(P);N=np.vstack(N);UV=np.vstack(UV);T=np.vstack(T)
    a,b,c=P[T[:,0]],P[T[:,1]],P[T[:,2]]
    agree=((np.cross(b-a,c-a)*(N[T[:,0]]+N[T[:,1]]+N[T[:,2]])).sum(1)>0).mean()
    if agree<0.5: T=T[:,[0,2,1]]
    return P,N,UV,T,agree

def _ray_hits(o,d,a,e1,e2):
    """count hits of rays (o,d: (k,3)) against triangles (a,e1,e2: (m,3)), t>0 (Moller-Trumbore)"""
    p=np.cross(d[:,None,:],e2[None]); det=(e1[None]*p).sum(2)
    ok=np.abs(det)>1e-14; inv=np.where(ok,1/np.where(ok,det,1),0)
    s=o[:,None,:]-a[None]; u=(s*p).sum(2)*inv
    q=np.cross(s,e1[None]); w=(d[:,None,:]*q).sum(2)*inv; tt=(e2[None]*q).sum(2)*inv
    return (ok&(u>=0)&(w>=0)&(u+w<=1)&(tt>1e-7)).sum(1)

def orient_outward(P,N,UV,T,rays=5,seed=0):
    """Some sources wind faces inconsistently (glTF doubleSided hides it; PZ culls back faces, so those
    faces vanish and the gun looks see-through). Per connected part, cast `rays` jittered rays from each
    face along its normal: an odd hit count (majority) means the face points into the part -> flip it,
    with its own copy of the vertices carrying negated normals."""
    rng=np.random.default_rng(seed)
    a,b,c=P[T[:,0]],P[T[:,1]],P[T[:,2]]; n=np.cross(b-a,c-a); ln=np.linalg.norm(n,axis=1)
    good=ln>1e-14; n=n/np.where(good,ln,1)[:,None]; cen=(a+b+c)/3
    lab=weld_components(P,T); flip=np.zeros(len(T),bool)
    eps=1e-5*np.linalg.norm(P.max(0)-P.min(0))
    for L in np.unique(lab):
        f=np.where((lab==L)&good)[0]
        if len(f)<8: continue
        A=a[f]; E1=b[f]-A; E2=c[f]-A; votes=np.zeros(len(f),int)
        for r in range(rays):
            d=n[f]+(0 if r==0 else 0.35)*rng.normal(size=(len(f),3)); d/=np.linalg.norm(d,axis=1)[:,None]
            d=np.where(((d*n[f]).sum(1)>0)[:,None],d,n[f])
            o=cen[f]+eps*n[f]
            for i in range(0,len(f),256):
                votes[i:i+256]+=_ray_hits(o[i:i+256],d[i:i+256],A,E1,E2)%2
        flip[f[votes*2>rays]]=True
    if not flip.any(): return P,N,UV,T,0
    used=np.unique(T[flip]); remap=np.full(len(P),-1); remap[used]=len(P)+np.arange(len(used))
    P=np.vstack([P,P[used]]); N=np.vstack([N,-N[used]]); UV=np.vstack([UV,UV[used]])
    T=T.copy(); T[flip]=remap[T[flip]][:,[0,2,1]]
    return P,N,UV,T,int(flip.sum())

def texture(srcs,out,size):
    """srcs: list of (path, region) into one atlas"""
    W,H=size; atlas=Image.new('RGB',(W,H))
    for path,(x0,y0,w,h) in srcs:
        if isinstance(path,tuple):  # solid colour tile (glTF baseColorFactor, linear -> sRGB)
            c=tuple(int(round(255*min(1,max(0,x))**(1/2.2))) for x in path[:3])
            im=Image.new('RGB',(max(1,int(w*W)),max(1,int(h*H))),c)
        else:
            im=Image.open(path).convert('RGB').resize((int(w*W),int(h*H)),Image.LANCZOS)
        atlas.paste(im,(int(x0*W),int(y0*H)))
    atlas.save(out)

# Desert Eagle source winds many slide/barrel faces inward (its glTF material is doubleSided, so Sketchfab hid it);
# PZ culls back faces -> the gun looked see-through. Flip what ray parity can tell, then also emit the back side
# of every face (open / paper-thin pieces where parity can't decide). Doubles the tri count (DE ~8k -> ~16k).
def orient_visible(P,N,UV,T,views=64,res=512,samples=2000000,seed=0):
    """orient every face toward the outside it is actually seen from. Dense surface samples (>=4 per face) are
    z-buffered per pixel from `views` directions spread over the sphere; the face owning the nearest sample of a
    pixel gets a front or back vote depending on which side the camera is on. Faces seen mostly from behind are
    flipped. Faces never seen keep their current winding. Single-sided result, no duplicate faces."""
    rng=np.random.default_rng(seed)
    a,b,c=P[T[:,0]],P[T[:,1]],P[T[:,2]]; n=np.cross(b-a,c-a); ar=np.linalg.norm(n,axis=1)
    fi=np.r_[np.repeat(np.arange(len(T)),4),rng.choice(len(T),samples,p=ar/ar.sum())]
    r1=np.sqrt(rng.random(len(fi))); r2=rng.random(len(fi))
    q=a[fi]*(1-r1)[:,None]+b[fi]*(r1*(1-r2))[:,None]+c[fi]*(r1*r2)[:,None]
    front=np.zeros(len(T)); back=np.zeros(len(T))
    k=np.arange(views)+0.5; phi=np.arccos(1-2*k/views); th=np.pi*(1+5**0.5)*k
    dirs=np.c_[np.cos(th)*np.sin(phi),np.sin(th)*np.sin(phi),np.cos(phi)]
    mid=(P.min(0)+P.max(0))/2; R0=np.linalg.norm(P.max(0)-P.min(0))/2
    for d in dirs:
        u=np.cross(d,[0.31,0.47,0.83]); u/=np.linalg.norm(u); w=np.cross(d,u)
        ix=np.clip((((q-mid)@u/R0)*0.5+0.5)*(res-1),0,res-1).astype(np.int64)
        iy=np.clip((((q-mid)@w/R0)*0.5+0.5)*(res-1),0,res-1).astype(np.int64)
        key=iy*res+ix; z=(q-mid)@d
        o=np.lexsort((z,key)); last=np.r_[key[o][1:]!=key[o][:-1],True]   # nearest sample of each pixel
        win=fi[o[last]]
        fw=(n[win]@d)>0
        np.add.at(front,win[fw],1); np.add.at(back,win[~fw],1)
    flip=back>front
    if flip.any():
        used=np.unique(T[flip]); remap=np.full(len(P),-1); remap[used]=len(P)+np.arange(len(used))
        P=np.vstack([P,P[used]]); N=np.vstack([N,-N[used]]); UV=np.vstack([UV,UV[used]])
        T=T.copy(); T[flip]=remap[T[flip]][:,[0,2,1]]
    return P,N,UV,T,int(flip.sum()),int(((front+back)==0).sum())

# hand magazines: the first convention (pistol mags with the gun transform, rifle mags turned into it) showed
# upside down in the hand in VR (2026-12-06): every hand mag is turned 180 deg about the front-back (y) axis
# through its own bbox centre, so it stays where it was in the hand, keeps its front forward, top/bottom swapped.
# REVERTED 2026-12-06: the flip changed nothing in VR. PZVR (ItemGrips.handle -> ItemSurface.Tree.handle) re-fits
# a held item to a handle inferred from its GEOMETRY (longest axis, sign picked by which end is wider), so turning
# the mesh just turns the inferred handle with it. The fix is an explicit grip definition per mag
# (42/media/lua/client/VRReload_Grips.lua, VrApi.registerItemGripDefinition). Meshes back to the first convention
# (top of the mag at min z), which the flat-screen Bip01_Prop2 attachments were made for.
HAND_MAGS=set()
FIX_FACES=set()     # model-name prefixes: orient_outward
DOUBLE_SIDED=set()                # model-name prefixes: add reversed copies of every face (DE tried this 2026-12-05: still
                                  # see-through in game, so the DE now uses orient_visible instead: single-sided)
VISIBLE_FIX=set()   # model-name prefixes: orient_visible after orient_outward
def emit(name,template,parts,R,sc,t,tex):
    P,N,UV,T,agree=merge(parts,R,sc,t)
    if any(name.startswith(p) for p in FIX_FACES):
        P,N,UV,T,nf=orient_outward(P,N,UV,T); print('  %s: flipped %d inward faces'%(name,nf))
    if any(name.startswith(p) for p in VISIBLE_FIX):
        P,N,UV,T,nf,hid=orient_visible(P,N,UV,T); print('  %s: visibility flipped %d faces (%d never seen)'%(name,nf,hid))
    if any(name.startswith(p) for p in DOUBLE_SIDED):
        n0=len(P); P=np.vstack([P,P]); N=np.vstack([N,-N]); UV=np.vstack([UV,UV]); T=np.vstack([T,T[:,[0,2,1]]+n0])
    if name in HAND_MAGS:
        c=(P.min(0)+P.max(0))/2; F2=np.array([-1.0,1,-1]); P=c+(P-c)*F2; N=N*F2
    write_x(OUT+'models_X/weapons/firearm/%s.x'%name,V+template,name,P,N,UV,T,tex+'.png')
    print('  %-24s verts=%6d tris=%6d winding=%.2f bbox=%s..%s'%(name,len(P),len(T),agree,np.round(P.min(0),3),np.round(P.max(0),3)))
    return P

BUILDERS={}
def gun(key):
    def reg(f):
        BUILDERS[key]=f; return f
    return reg

# ---------------- M9 ----------------
@gun('m9')
def build_m9():
    print('M9')
    g=G(U+'Guns/beretta_m9/scene.gltf')
    prims={n['name']:next(g.prims(i)) for i,n in g.mesh_nodes()}
    gun=prims['Gun_BerettaM9_0']; magp=prims['Magazine_BerettaM9_0']
    GUN=Part(gun['pos'],gun['nrm'],gun['uv'],gun['idx']); MAG=Part(magp['pos'],magp['nrm'],magp['uv'],magp['idx'])
    comp=weld_components(gun['pos'],gun['idx'])
    slide=np.zeros(len(gun['idx']),bool)
    for c in np.unique(comp):
        m=comp==c; v=gun['pos'][gun['idx'][m].ravel()]
        lo,hi=v.min(0),v.max(0)
        barrel=lo[0]<-1.85; hammer=lo[0]>0.9
        if lo[1]>=1.53 and hi[1]>=1.80 and not barrel and not hammer: slide|=m
    FRAME=GUN.sub(~slide); SLIDE=GUN.sub(slide)
    print('  slide tris',slide.sum(),'frame tris',(~slide).sum())
    allp=np.vstack([gun['pos'],magp['pos']]); allf=np.vstack([gun['idx'],magp['idx']+len(gun['pos'])])
    v,F,_=read_x_vertices(V+'M9_Pistol.x')
    iou,R,sc,t=fit(samples(allp,allf),samples(v,F))[0]
    print('  fit iou %.3f scale %.4f'%(iou,sc))
    back=np.array([0,-0.018,0])
    emit('VRReload_M9','M9_Pistol.x',[(FRAME,None),(SLIDE,None),(MAG,None)],R,sc,t,'VRReload_M9')
    emit('VRReload_M9_NoMag','M9_Pistol.x',[(FRAME,None),(SLIDE,None)],R,sc,t,'VRReload_M9')
    emit('VRReload_M9_Back','M9_Pistol.x',[(FRAME,None),(SLIDE,back),(MAG,None)],R,sc,t,'VRReload_M9')
    emit('VRReload_M9_Back_NoMag','M9_Pistol.x',[(FRAME,None),(SLIDE,back)],R,sc,t,'VRReload_M9')
    emit('VRReload_M9Mag','M9_Pistol.x',[(MAG,None)],R,sc,t,'VRReload_M9')
    texture([(U+'Guns/beretta_m9/textures/BerettaM9_baseColor.jpeg',(0,0,1,1))],OUT+'textures/weapons/firearm/VRReload_M9.png',(1024,1024))


# ---------------- M16 ----------------
@gun('m16')
def build_m16():
    print('M16')
    g=G(U+'Guns/m16_a4/scene.gltf')
    prims={n['name']:next(g.prims(i)) for i,n in g.mesh_nodes()}
    RB=(0,0,1,0.5); RM=(0,0.5,0.5,0.5); RH=(0.5,0.5,0.5,0.5)
    body=prims['Object_34']; handle=prims['Object_17']; magp=prims['M16 A4 Magazine_M16 A4 Magazine And Cartridge_0']
    jn=lambda j:g.d['nodes'][j].get('name','')
    chj=np.array([jn(j).startswith('Charging Handle') for j in body['dom']])
    tri_ch=chj[body['idx']].sum(1)>=2
    BODY=Part(body['pos'],body['nrm'],body['uv'],body['idx'],RB)
    FRAME=BODY.sub(~tri_ch); CH=BODY.sub(tri_ch)
    HANDLE=Part(handle['pos'],handle['nrm'],handle['uv'],handle['idx'],RH)
    MAG=Part(magp['pos'],magp['nrm'],magp['uv'],magp['idx'],RM)
    print('  charging handle tris',tri_ch.sum())
    allp=np.vstack([body['pos'],handle['pos'],magp['pos']])
    allf=np.vstack([body['idx'],handle['idx']+len(body['pos']),magp['idx']+len(body['pos'])+len(handle['pos'])])
    v,F,_=read_x_vertices(V+'M16_Rifle.x')
    iou,R,sc,t=fit(samples(allp,allf),samples(v,F))[0]
    print('  fit iou %.3f scale %.4f'%(iou,sc))
    back=np.array([0,-0.035,0])
    emit('VRReload_M16','M16_Rifle.x',[(FRAME,None),(CH,None),(HANDLE,None),(MAG,None)],R,sc,t,'VRReload_M16')
    emit('VRReload_M16_NoMag','M16_Rifle.x',[(FRAME,None),(CH,None),(HANDLE,None)],R,sc,t,'VRReload_M16')
    emit('VRReload_M16_Back','M16_Rifle.x',[(FRAME,None),(CH,back),(HANDLE,None),(MAG,None)],R,sc,t,'VRReload_M16')
    emit('VRReload_M16_Back_NoMag','M16_Rifle.x',[(FRAME,None),(CH,back),(HANDLE,None)],R,sc,t,'VRReload_M16')
    # hand magazine: convert to pistol convention (rotate 180 about y: x->-x, z->-z) and put its top at the M9 mag top
    Pm=(magp['pos']@R.T)*sc+t
    Ry=np.diag([-1,1,-1.0])
    m9top=np.array([0.0,0.0,0.0])
    emit_tmp=None
    Rh=Ry@R; Pm2=(magp['pos']@Rh.T)*sc
    top=np.array([(Pm2[:,0].min()+Pm2[:,0].max())/2,(Pm2[:,1].min()+Pm2[:,1].max())/2,Pm2[:,2].min()])
    emit('VRReload_M16Mag','M16_Rifle.x',[(MAG,None)],Rh,sc,np.array([0.0,0.021,-0.014])-top,'VRReload_M16')
    texture([(U+'Guns/m16_a4/textures/M16_A4_Main_Body_baseColor.png',RB),(U+'Guns/m16_a4/textures/M16_A4_Magazine_And_Cartridge_baseColor.png',RM),(U+'Guns/m16_a4/textures/M16_A4_Carrying_Handle_baseColor.png',RH)],OUT+'textures/weapons/firearm/VRReload_M16.png',(2048,2048))

    # flat-top variants (no carry handle) for optics
    for v,parts in [('',[(FRAME,None),(CH,None),(MAG,None)]),('_NoMag',[(FRAME,None),(CH,None)]),
                    ('_Back',[(FRAME,None),(CH,back),(MAG,None)]),('_Back_NoMag',[(FRAME,None),(CH,back)])]:
        P=emit('VRReload_M16_Flat'+v,'M16_Rifle.x',parts,R,sc,t,'VRReload_M16')
    Pf=(body['pos'][np.unique(FRAME.idx)]@R.T)*sc+t
    m=(Pf[:,1]>-0.03)&(Pf[:,1]<0.06)&(np.abs(Pf[:,0])<0.008)
    print('RAILTOP %.4f'%Pf[m,2].max())


# ================= shared helpers for the newer guns =================
G_=lambda name: G(U+'Guns/%s/scene.gltf'%name)
TEXDIR=lambda name: U+'Guns/%s/textures/'%name
def prims_by_name(g):
    out={}
    for i,n in g.mesh_nodes():
        for k,pr in enumerate(g.prims(i)):
            out[n.get('name','') if k==0 else '%s#%d'%(n.get('name',''),k)]=pr
    return out
def P_(pr,region=(0,0,1,1),mask=None):
    idx=pr['idx'] if mask is None else pr['idx'][mask]
    return Part(pr['pos'],pr['nrm'],pr['uv'],idx,region)
def solid(pr,region,mask=None):
    """part using one flat colour tile of the atlas (uv pinned to the tile centre)"""
    idx=pr['idx'] if mask is None else pr['idx'][mask]
    return Part(pr['pos'],pr['nrm'],np.full((len(pr['pos']),2),0.5),idx,region)
def mat_color(g,pr):
    return tuple(g.d['materials'][pr['mat']]['pbrMetallicRoughness'].get('baseColorFactor',[0.8,0.8,0.8,1]))
def stack(parts):
    P=[];F=[];off=0
    for p in parts:
        used=np.unique(p.idx); remap=np.full(len(p.pos),-1); remap[used]=np.arange(len(used))
        P.append(p.pos[used]); F.append(remap[p.idx]+off); off+=len(used)
    return np.vstack(P),np.vstack(F)
def fit_to(parts,template,pick=0,length_axis=1):
    p,f=stack(parts)
    v,F,_=read_x_vertices(V+template)
    res=fit(samples(p,f),samples(v,F),length_axis)
    for k,(iou,R,sc,t) in enumerate(res[:3]):
        print('  fit#%d iou %.3f scale %.4f R=%s'%(k,iou,sc,R.astype(int).tolist()))
    iou,R,sc,t=res[pick]
    return R,sc,t
def comps(pr):
    return weld_components(pr['pos'],pr['idx'])
def comp_boxes(pr,comp):
    out={}
    for c in np.unique(comp):
        m=comp==c; v=pr['pos'][pr['idx'][m].ravel()]
        out[c]=(m.sum(),v.min(0),v.max(0))
    return out
def shift_back(R,travel_src,src_axis):
    """gun-frame offset for a part slid backwards by travel_src source units along -src_axis (source barrel dir)"""
    return -(R@np.asarray(src_axis,float))*travel_src
def variants(base,template,fixed,moving,mag,back,R,sc,t,tex,suffix=''):
    """<base>[_Back][_NoMag] set; moving parts get the back offset"""
    for v,b,m in (('',None,True),('_NoMag',None,False),('_Back',back,True),('_Back_NoMag',back,False)):
        parts=[(x,None) for x in fixed]+[(x,b) for x in moving]+([(x,None) for x in mag] if m else [])
        emit(base+suffix+v,template,parts,R,sc,t,tex)
def rifle_hand_mag(name,template,mag,R,sc,tex):
    """rifle magazine as a hand model: rotate into the pistol convention (180 about y), top at the M16 hand mag spot"""
    Ry=np.diag([-1,1,-1.0]); Rh=Ry@R
    p,_=stack(mag); Pm2=(p@Rh.T)*sc
    top=np.array([(Pm2[:,0].min()+Pm2[:,0].max())/2,(Pm2[:,1].min()+Pm2[:,1].max())/2,Pm2[:,2].min()])
    emit(name,template,[(x,None) for x in mag],Rh,sc,np.array([0.0,0.021,-0.014])-top,tex)
def snap_muzzle(parts,R,sc,t,muzzle_z,depth=0.01):
    """shift t along gun z so the bore centre at the muzzle end matches the vanilla muzzle attachment height"""
    p,_=stack(parts); q=p@R.T*sc+t
    end=q[q[:,1]>q[:,1].max()-depth]
    dz=muzzle_z-(end[:,2].min()+end[:,2].max())/2
    dx=-(end[:,0].min()+end[:,0].max())/2
    print('  muzzle snap dx %.4f dz %.4f'%(dx,dz))
    return t+np.array([dx,0,dz])
MIRROR=np.diag([-1.0,1,1])
def mirror(R,t):
    """for left-handed sources: the gun's real right side must end up at -x like the vanilla meshes
    (bolt handles / op rods); merge() re-winds the flipped triangles"""
    return MIRROR@R,MIRROR@t
TEXOUT=lambda tex: OUT+'textures/weapons/firearm/%s.png'%tex

# ---------------- M14 (AssaultRifle2, vanilla M14_Rifle) ----------------
@gun('m14')
def build_m14():
    print('M14')
    name='m14__high_poly__pbr__fbx'; g=G_(name); pr=prims_by_name(g)
    RA=(0,0,1,0.5); R2=(0,0.5,0.5,0.5); RG=(0.5,0.5,0.5,0.5)
    body=pr['SM_M14_M_M14_0']; rounds=pr['SM_M14_M_M14_1_0']; top=pr['SM_M14_M_M14_2_0']
    cb=comp_boxes(body,comps(body)); cc=comps(body)
    mag=np.zeros(len(body['idx']),bool); oprod=np.zeros_like(mag)
    for c,(n,lo,hi) in cb.items():
        if n==568 and lo[1]<-0.1: mag|=cc==c
        if n==476 and lo[2]<-0.04: oprod|=cc==c
    tc=comps(top); tb=comp_boxes(top,tc)
    rail=np.zeros(len(top['idx']),bool)
    for c,(n,lo,hi) in tb.items():
        if lo[0]<0.2 and lo[1]>0.05: rail|=tc==c
    # fit with the original (2026-12-05) split so the closed model stays exactly where it was shipped
    R,sc,t=fit_to([P_(body,RA,~(mag|oprod)),P_(body,RA,mag),P_(body,RA,oprod),P_(top,R2,rail),P_(top,R2,~rail),solid(rounds,RG)],'M14_Rifle.x')
    # node _2's top component is a slotted SCOPE RAIL over the receiver (stays put); the bolt is the 430-tri body
    # component under it and rides back with the op rod
    bolt=np.zeros_like(mag)
    for c,(n,lo,hi) in cb.items():
        if n==430 and lo[1]>0.04: bolt|=cc==c
    print('  mag tris',mag.sum(),'op rod',oprod.sum(),'bolt',bolt.sum(),'rail',rail.sum())
    FRAME=P_(body,RA,~(mag|oprod|bolt)); MAG=P_(body,RA,mag); OPROD=P_(body,RA,oprod)
    BOLT=P_(body,RA,bolt); TOPREST=P_(top,R2); ROUNDS=solid(rounds,RG)
    back=shift_back(R,0.095,(1,0,0))*sc
    tex='VRReload_M14'
    variants('VRReload_M14','M14_Rifle.x',[FRAME,TOPREST],[OPROD,BOLT],[MAG,ROUNDS],back,R,sc,t,tex)
    # partial strokes (_Back1 = 1/3, _Back2 = 2/3 of the op-rod travel) for a smooth charging-handle pull
    for k in (1,2):
        for v,m in (('',True),('_NoMag',False)):
            emit('VRReload_M14_Back%d%s'%(k,v),'M14_Rifle.x',[(FRAME,None),(TOPREST,None),(OPROD,back*k/3),(BOLT,back*k/3)]+([(MAG,None),(ROUNDS,None)] if m else []),R,sc,t,tex)
    rifle_hand_mag('VRReload_M14Mag','M14_Rifle.x',[MAG,ROUNDS],R,sc,tex)
    td=TEXDIR(name)
    texture([(td+'M_M14_baseColor.png',RA),(td+'M_M14_2_baseColor.png',R2),(mat_color(g,rounds),RG)],TEXOUT(tex),(2048,2048))


# ---------------- M1911 (Pistol2, vanilla 1911_Pistol) ----------------
@gun('m1911')
def build_m1911():
    print('M1911')
    name='m1911_pistol'; g=G_(name); pr=prims_by_name(g)
    R1=(0,0,0.5,1); R2=(0.5,0,0.5,1)
    SLIDE_N=('slide','sight_front','sight rear','extractor','firing_pin_stop','pin_firing','bushing_barrel','plunger_recoil_sprin')
    MAG_N=('magazine','follower')
    frame=[];slide=[];mag=[]
    for k,p in pr.items():
        if '.001_' not in k: continue
        base=k.split('_low.001')[0]
        part=P_(p,R1 if k.endswith('_set1_0') else R2)
        (slide if base in SLIDE_N else mag if base in MAG_N else frame).append(part)
    print('  parts frame/slide/mag',len(frame),len(slide),len(mag))
    R,sc,t=fit_to(frame+slide+mag,'1911_Pistol.x')
    back=shift_back(R,0.03,(0,0,-1))*sc
    tex='VRReload_M1911'
    variants('VRReload_M1911','1911_Pistol.x',frame,slide,mag,back,R,sc,t,tex)
    emit('VRReload_M1911Mag','1911_Pistol.x',[(x,None) for x in mag],R,sc,t,tex)
    td=TEXDIR(name)
    texture([(td+'set1_baseColor.png',R1),(td+'set2_baseColor.png',R2)],TEXOUT(tex),(2048,1024))

def _axis2d(pts):
    """principal axis (unit 3-vector, y-up positive) of points in the y/z plane"""
    q=pts[:,1:3]-pts[:,1:3].mean(0)
    w,vec=np.linalg.eigh(q.T@q); a=vec[:,-1]
    if a[0]<0: a=-a
    return np.array([0,a[0],a[1]])

# ---------------- Desert Eagle (Pistol3, vanilla D_E_Pistol) ----------------
@gun('deagle_old')   # superseded 2026-12-06: see-through in game after 3 fixes; kept for reference
def build_deagle_old():
    print('Desert Eagle')
    name='desert_eagle__free_model'; g=G_(name); pr=prims_by_name(g)
    body=pr['Object_2']; cc=comps(body); cb=comp_boxes(body,cc)
    magm=np.zeros(len(body['idx']),bool); slidem=np.zeros_like(magm); drop=np.zeros_like(magm)
    for c,(n,lo,hi) in cb.items():
        if hi[2]<-0.19:
            if hi[1]-lo[1]<0.005: drop|=cc==c       # flat strip under the loose magazine (shadow card)
            else: magm|=cc==c                       # loose magazine lying behind the gun
        elif lo[1]>=0.03: slidem|=cc==c             # slide + barrel (one welded piece) and parts riding on it
    print('  mag tris',magm.sum(),'slide tris',slidem.sum(),'dropped',drop.sum())
    # seat the loose magazine in the grip: long axis along the grip centre line, bottom flush with the frame
    mv=body['pos'][np.unique(body['idx'][magm])]
    fv=body['pos'][np.unique(body['idx'][~(magm|slidem|drop)])]
    ybot=fv[:,1].min()
    ys=np.linspace(ybot+0.004,ybot+0.05,10); zc=[]
    for y in ys:
        sl=fv[np.abs(fv[:,1]-y)<0.003]; zc.append((sl[:,2].min()+sl[:,2].max())/2)
    a,b=np.polyfit(ys,zc,1)
    ag=np.array([0,1,a])/np.hypot(1,a); am=_axis2d(mv)
    ang=np.arctan2(ag[2],ag[1])-np.arctan2(am[2],am[1])
    c_,s_=np.cos(ang),np.sin(ang); Rx=np.array([[1,0,0],[0,c_,-s_],[0,s_,c_]])
    mp=mv@Rx.T
    tgt=np.array([(fv[:,0].min()+fv[:,0].max())/2, ybot+0.003, a*(ybot+0.003)+b])
    mb=mp[mp[:,1]<mp[:,1].min()+0.006]
    cur=np.array([(mp[:,0].min()+mp[:,0].max())/2, mp[:,1].min(), (mb[:,2].min()+mb[:,2].max())/2])
    newpos=body['pos'].copy(); sel=np.unique(body['idx'][magm])
    newpos[sel]=body['pos'][sel]@Rx.T+(tgt-cur)
    nn=body['nrm'].copy(); nn[sel]=body['nrm'][sel]@Rx.T
    seated=dict(body,pos=newpos,nrm=nn)
    print('  mag tilt %.1f deg'%np.degrees(ang))
    FRAME=P_(seated,mask=~(magm|slidem|drop)); SLIDE=P_(seated,mask=slidem); MAG=P_(seated,mask=magm)
    R,sc,t=fit_to([FRAME,SLIDE,MAG],'D_E_Pistol.x')
    back=shift_back(R,0.035,(0,0,1))*sc
    tex='VRReload_DEagle'
    variants('VRReload_DEagle','D_E_Pistol.x',[FRAME],[SLIDE],[MAG],back,R,sc,t,tex)
    emit('VRReload_DEagleMag','D_E_Pistol.x',[(MAG,None)],R,sc,t,tex)
    texture([(TEXDIR(name)+'initialShadingGroup_baseColor.jpeg',(0,0,1,1))],TEXOUT(tex),(1024,1024))


def gun_box(R,sc,t,lo,hi,uv):
    """closed box given in gun-frame coordinates (lo/hi corners), one flat texel uv, returned as a source-frame
    Part (merge() maps it back); faces wound outward in source space like the source parts"""
    lo=np.asarray(lo,float); hi=np.asarray(hi,float)
    C=np.array([[x,y,z] for x in (lo[0],hi[0]) for y in (lo[1],hi[1]) for z in (lo[2],hi[2])])
    S=((C-t)/sc)@R                                   # gun -> source (R orthogonal)
    quads=[(0,1,3,2),(4,6,7,5),(0,4,5,1),(2,3,7,6),(0,2,6,4),(1,5,7,3)]
    c0=S.mean(0); P=[];N=[];T=[]
    for q in quads:
        for tri in ((q[0],q[1],q[2]),(q[0],q[2],q[3])):
            a,b,c=S[list(tri)]; n=np.cross(b-a,c-a)
            if np.dot(n,(a+b+c)/3-c0)<0: tri=(tri[0],tri[2],tri[1]); n=-n
            k=len(P); P+=list(S[list(tri)]); N+=[n/np.linalg.norm(n)]*3; T.append((k,k+1,k+2))
    P=np.array(P); return Part(P,np.array(N),np.tile(uv,(len(P),1)),np.array(T))

# ---------------- Desert Eagle, second source (Pistol3, vanilla D_E_Pistol) ----------------
# "Desert Eagle (Game Ready)" by Yolan Goedertier (CC BY 4.0): one texture, parts as named nodes, closed meshes
# (the first source, desert_eagle__free_model, was an unwelded panel soup that stayed see-through in game).
# Source: barrel +z, up +y. Slide = Cockback + rear sight (Scope) + slide safety (Safety_Screw); the barrel with its
# top rib and front sight (Scope_Pin) stays put, as on the real gun. The source Clip is only the base plate and a
# short stub below the grip: its top ring is raised to just under the slide so the hand mag is a full magazine
# (hidden inside the grip when seated).
DE_TRAVEL=0.019     # gun-frame units, slide stroke (same as the first DE build)
DE_MAG_TOP=14.0     # source y for the stretched magazine top (grip top ~16.4, slide bottom 16.5)
@gun('deagle')
def build_deagle():
    print('Desert Eagle (game ready)')
    name='desert_eagle_game_ready'; g=G_(name); pr=prims_by_name(g)
    SLIDE_N=('Cockback_Lowpoly__0','Scope_Lowpoly__0','Safety_Screw_Lowpoly__0')
    clip=pr['Clip_Lowpoly__0']; pos=clip['pos'].copy()
    top=pos[:,1]>pos[:,1].max()-0.05
    pos[top,1]=DE_MAG_TOP
    MAG=Part(pos,clip['nrm'],clip['uv'],clip['idx'])
    SLIDE=[P_(pr[k]) for k in SLIDE_N]
    FRAME=[P_(p) for k,p in pr.items() if k not in SLIDE_N and k!='Clip_Lowpoly__0']
    R,sc,t=fit_to(FRAME+SLIDE+[MAG],'D_E_Pistol.x')
    # real left (slide-stop lever 'Safety_Lowpoly', pins) must end up at -x, like the 1911's slide stop
    ss=pr['Safety_Lowpoly__0']['pos']@R.T*sc+t
    if ss[:,0].mean()>0:
        print('  slide stop on +x: mirroring'); R,t=mirror(R,t)
    back=np.array([0,-DE_TRAVEL,0])
    # the source has no barrel tube inside the slide: with the slide back a window opened through the gun just
    # behind the barrel block. Fixed dark box filling the slide's cross-section over the stroke (hidden inside
    # the slide when closed).
    p,_=stack(SLIDE); q=p@R.T*sc+t; yf=q[:,1].max(); f=q[q[:,1]>yf-0.002]
    FRAME=FRAME+[gun_box(R,sc,t,(f[:,0].min()+0.0008,yf-DE_TRAVEL-0.001,f[:,2].min()+0.0003),
                         (f[:,0].max()-0.0008,yf,f[:,2].max()-0.0003),(0.9668,0.1895))]
    tex='VRReload_DEagle'
    variants('VRReload_DEagle','D_E_Pistol.x',FRAME,SLIDE,[MAG],back,R,sc,t,tex)
    emit('VRReload_DEagleMag','D_E_Pistol.x',[(MAG,None)],R,sc,t,tex)
    texture([(TEXDIR(name)+'Scene_-_Root_baseColor.png',(0,0,1,1))],TEXOUT(tex),(1024,1024))

# ---------------- Mossberg 590 (Shotgun, vanilla PumpAction_Shotgun) ----------------
def _m590_parts():
    name='mossberg_590'; g=G_(name); pr=prims_by_name(g)
    jn=lambda j:g.d['nodes'][j].get('name','')
    tiles={}; fixed=[]; pump=[]; cols=[]
    for k,p in pr.items():
        tri_j=np.array([jn(j) for j in p['dom']])[p['idx']][:,0]
        if (tri_j=='Shell_2').all(): continue                 # loose shell
        mi=p['mat']
        if mi not in tiles:
            n=len(tiles); tiles[mi]=((n%2)*0.5,(n//2)*0.5,0.5,0.5); cols.append((mat_color(g,p),tiles[mi]))
        pm=tri_j=='Pump_1'
        if (~pm).any(): fixed.append(solid(p,tiles[mi],~pm))
        if pm.any(): pump.append(solid(p,tiles[mi],pm))
    R,sc,t=fit_to(fixed+pump,'PumpAction_Shotgun.x')
    back=shift_back(R,0.75,(0,0,-1))*sc
    return fixed,pump,R,sc,t,back,cols

def _pump_set(base,template,fixed,pump,back,R,sc,t,tex):
    emit(base,template,[(x,None) for x in fixed+pump],R,sc,t,tex)
    emit(base+'_Back',template,[(x,None) for x in fixed]+[(x,back) for x in pump],R,sc,t,tex)
    for k in (1,2):  # partial strokes: 1/3 and 2/3 of the pump travel
        emit(base+'_Back%d'%k,template,[(x,None) for x in fixed]+[(x,back*k/3) for x in pump],R,sc,t,tex)

@gun('m590')
def build_m590():
    print('Mossberg 590')
    fixed,pump,R,sc,t,back,cols=_m590_parts()
    _pump_set('VRReload_M590','PumpAction_Shotgun.x',fixed,pump,back,R,sc,t,'VRReload_M590')
    texture(cols,TEXOUT('VRReload_M590'),(64,64))

# sawn-off pump (ShotgunSawnoff, vanilla PumpAction_Shotgun_Sawn: muzzle y 0.3249, stock end y -0.052, same frame
# as the full gun): the converted M590 sawn through barrel + magazine tube and through the butt stock
SAWN_M590=(0.325,-0.05)
@gun('m590sawn')
def build_m590sawn():
    print('Mossberg 590 sawn-off')
    fixed,pump,R,sc,t,back,cols=_m590_parts()
    yf,yb=SAWN_M590
    cutp=lambda x: clip_part(clip_part(x,R,sc,t,yf,'below'),R,sc,t,yb,'above')
    fixed=[cutp(x) for x in fixed]; pump=[cutp(x) for x in pump]
    fixed=[x for x in fixed if len(x.idx)]; pump=[x for x in pump if len(x.idx)]
    _pump_set('VRReload_M590Sawn','PumpAction_Shotgun_Sawn.x',fixed,pump,back,R,sc,t,'VRReload_M590')

# ---------------- Double barrel (DoubleBarrelShotgun, vanilla JS_2000 / JS_2000_Open) ----------------
def _rot_part(p,ang_deg,pivot):
    """copy of a Part with its vertices rotated about the x axis through pivot (source frame)"""
    a=np.radians(ang_deg); c,s=np.cos(a),np.sin(a); Rx=np.array([[1,0,0],[0,c,-s],[0,s,c]])
    return Part((p.pos-pivot)@Rx.T+pivot,p.nrm@Rx.T,p.uv,p.idx,p.region)

def _db_parts():
    name='double_barrel_shotgun'; g=G_(name); pr=prims_by_name(g)
    BARREL_N=('pasted__barrel_Shotgun_0','pasted__base_upper_Shotgun_0')
    fixed=[];barrels=[]
    for k,p in pr.items():
        if k.startswith('shell'): continue
        (barrels if k in BARREL_N else fixed).append(P_(p))
    # the source barrels hang ~7.7 deg open; swing them shut about the breech before fitting
    barrels=[_rot_part(x,-7.7,np.array([0.0,0.065,0.0])) for x in barrels]
    R,sc,t=fit_to(fixed+barrels,'JS_2000.x')
    t=snap_muzzle(barrels,R,sc,t,0.0205)
    return name,fixed,barrels,R,sc,t
DB_HINGE=np.array([0.0,0.045,0.02])   # hinge pin (source frame): bottom front of the receiver

@gun('db')
def build_db():
    print('Double barrel')
    name,fixed,barrels,R,sc,t=_db_parts()
    tex='VRReload_DB'
    emit('VRReload_DB','JS_2000.x',[(x,None) for x in fixed+barrels],R,sc,t,tex)
    emit('VRReload_DB_Open','JS_2000_Open.x',[(x,None) for x in fixed]+[(_rot_part(x,45,DB_HINGE),None) for x in barrels],R,sc,t,tex)
    texture([(TEXDIR(name)+'Shotgun_baseColor.png',(0,0,1,1))],TEXOUT(tex),(1024,1024))

# sawn-off double barrel (DoubleBarrelShotgunSawnoff, vanilla JS_2000_Sawn: muzzle y 0.3138, stock end y -0.044)
SAWN_DB=(0.314,-0.045)
@gun('dbsawn')
def build_dbsawn():
    print('Double barrel sawn-off')
    name,fixed,barrels,R,sc,t=_db_parts()
    yf,yb=SAWN_DB
    cutp=lambda x: clip_part(clip_part(x,R,sc,t,yf,'below'),R,sc,t,yb,'above')
    fixed=[x for x in map(cutp,fixed) if len(x.idx)]; barrels=[x for x in map(cutp,barrels) if len(x.idx)]
    tex='VRReload_DB'
    emit('VRReload_DBSawn','JS_2000_Sawn.x',[(x,None) for x in fixed+barrels],R,sc,t,tex)
    emit('VRReload_DBSawn_Open','JS_2000_Sawn_Open.x',[(x,None) for x in fixed]+[(_rot_part(x,45,DB_HINGE),None) for x in barrels],R,sc,t,tex)

# ---------------- static replacements (no moving parts yet) ----------------
def tilt_parts(parts,axis,deg):
    a=np.radians(deg); c,s_=np.cos(a),np.sin(a)
    i,j=[k for k in range(3) if k!=axis]
    M=np.eye(3); M[i,i]=c; M[i,j]=-s_; M[j,i]=s_; M[j,j]=c
    return [Part(p.pos@M.T,p.nrm@M.T,p.uv,p.idx,p.region) for p in parts]
def best_tilt(parts,template,axis,rng=range(-40,41,2)):
    """search a rotation about one source axis (for sources not modelled axis-aligned)"""
    p,f=stack(parts); v,F,_=read_x_vertices(V+template); dst=samples(v,F); src=samples(p,f)
    best=None
    for d in rng:
        a=np.radians(d); c,s_=np.cos(a),np.sin(a); i,j=[k for k in range(3) if k!=axis]
        M=np.eye(3); M[i,i]=c; M[i,j]=-s_; M[j,i]=s_; M[j,j]=c
        iou=fit(src@M.T,dst)[0][0]
        if best is None or iou>best[0]: best=(iou,d)
    print('  best tilt about axis %d: %d deg (iou %.3f)'%(axis,best[1],best[0]))
    return best[1]
def orient(barrel,up,rifle=True):
    """rotation taking source barrel/up directions to the gun frame (barrel +y; up +z for rifles, -z for pistols)"""
    y=np.asarray(barrel,float); z=np.asarray(up,float)*(1 if rifle else -1); x=np.cross(y,z)
    return np.array([x,y,z])
def fit_fixed(parts,template,R,length_axis=1):
    """scale/centre like align.fit but with a given rotation"""
    p,f=stack(parts); src=samples(p,f)@R.T
    v,F,_=read_x_vertices(V+template); dst=samples(v,F)
    dlo,dhi=dst.min(0),dst.max(0); lo,hi=src.min(0),src.max(0)
    sc=(dhi[length_axis]-dlo[length_axis])/(hi[length_axis]-lo[length_axis])
    t=(dlo+dhi)/2-(lo+hi)/2*sc
    print('  fixed orientation, scale %.4f'%sc)
    return R,sc,t
def drop_components(pr,pred):
    """mask of triangles to keep: drops welded components where pred(ntris,lo,hi) is true"""
    cc=comps(pr); keep=np.ones(len(pr['idx']),bool)
    for c,(n,lo,hi) in comp_boxes(pr,cc).items():
        if pred(n,lo,hi): keep&=cc!=c
    print('  dropped %d of %d tris'%((~keep).sum(),len(keep)))
    return keep
def gun_rot_part(p,R,sc,t,pivot,deg):
    """copy of a Part whose final (gun-frame) geometry is rotated by deg about the gun y axis (bore direction)
    through the gun-frame point pivot; returned in source coordinates so merge() can transform it as usual"""
    a=np.radians(deg); c,s_=np.cos(a),np.sin(a)
    M=np.array([[c,0,s_],[0,1,0],[-s_,0,c]])
    g=p.pos@R.T*sc+t; g=(g-pivot)@M.T+pivot
    return Part(((g-t)/sc)@R,((p.nrm@R.T)@M.T)@R,p.uv,p.idx,p.region)

def swing_out(parts_fixed,parts_cyl,R,sc,t,deg=85,extra=()):
    """revolver cylinder + crane swung out to the gun's real LEFT about a crane pivot parallel to the bore,
    placed below the cylinder axis (pistols: down = +z) and slightly to the left.
    Pistol meshes: real left = -x. Evidence: the 1911's slide stop / thumb safety stick out on -x, and the
    first build swung to +x, which the VR test showed on the right (2026-12-06)."""
    p,_=stack(parts_cyl); g=p@R.T*sc+t
    lo,hi=g.min(0),g.max(0); C=(lo+hi)/2; r=(hi[0]-lo[0])/2
    pivot=np.array([C[0]-0.3*r,0,C[2]+1.0*r])
    best=None
    for d in (deg,-deg):
        a=np.radians(d); v=C-pivot; nx=np.cos(a)*v[0]+np.sin(a)*v[2]
        if best is None or nx<best[0]: best=(nx,d)
    sw=[gun_rot_part(x,R,sc,t,pivot,best[1]) for x in parts_cyl]
    # the plain swing leaves the cylinder sunk ~3-5 mm into the frame's left side (VR test 2026-12-08, Python):
    # slide it out along -x until it clears the frame beside it (middle of its length, its swung height band)
    q,_=stack(sw); q=q@R.T*sc+t; qlo,qhi=q.min(0),q.max(0)
    f,_=stack(parts_fixed); f=f@R.T*sc+t
    y0,y1=lo[1]+0.25*(hi[1]-lo[1]),lo[1]+0.75*(hi[1]-lo[1])
    band=f[(f[:,1]>y0)&(f[:,1]<y1)&(f[:,2]>qlo[2])&(f[:,2]<qhi[2])]
    dx=0.0
    if len(band): dx=min(0.0,band[:,0].min()-0.0015-r-(qlo[0]+qhi[0])/2)
    if dx:
        sh=np.array([dx,0,0]); sw=[Part(((x.pos@R.T*sc+t+sh-t)/sc)@R,x.nrm,x.uv,x.idx,x.region) for x in sw]
    # extra: parts that ride in the cylinder (loaded rounds), moved the same way
    ex=[gun_rot_part(x,R,sc,t,pivot,best[1]) for x in extra]
    if dx: ex=[Part(((x.pos@R.T*sc+t+sh-t)/sc)@R,x.nrm,x.uv,x.idx,x.region) for x in ex]
    print('  cylinder r %.4f swing %d deg, slid out %.4f, %d round part(s)'%(r,best[1],dx,len(ex)))
    return [(x,None) for x in parts_fixed]+[(x,None) for x in sw]+[(x,None) for x in ex]

def cylinder_frame(parts_cyl,R,sc,t):
    """gun-frame cylinder: axis centre (x, z), outer radius, rear face y, body length (ejector rod excluded)"""
    p,_=stack(parts_cyl); g=p@R.T*sc+t
    lo,hi=g.min(0),g.max(0); C=(lo+hi)/2; r=(hi[0]-lo[0])/2
    rad=np.hypot(g[:,0]-C[0],g[:,2]-C[2]); body=g[rad>0.8*r]
    return C,r,body[:,1].min(),body[:,1].max()-body[:,1].min()

def find_chambers(parts_cyl,R,sc,t,res=240):
    """chamber centres (gun-frame x, z) and hole radius, from the holes in the cylinder's rear face.
    Order: from the top chamber (pistols: up = -z) round the cylinder."""
    from PIL import ImageDraw
    C,r,y0,L=cylinder_frame(parts_cyl,R,sc,t)
    img=Image.new('L',(res,res),0); dr=ImageDraw.Draw(img)
    px=lambda q: ((q[...,0]-C[0])/(2.2*r)*res+res/2,(q[...,2]-C[2])/(2.2*r)*res+res/2)
    for prt in parts_cyl:
        g=prt.pos@R.T*sc+t
        for tri in prt.idx:
            q=g[tri]
            if q[:,1].max()>y0+0.12*L: continue
            X,Z=px(q); dr.polygon(list(zip(X,Z)),fill=255)
    a=np.asarray(img)>0; seen=a.copy(); holes=[]
    def blob(y,x):   # 4-connected empty pixels from (y, x)
        st=[(y,x)]; seen[y,x]=True; out=[]
        while st:
            y,x=st.pop(); out.append((y,x))
            for yy,xx in ((y+1,x),(y-1,x),(y,x+1),(y,x-1)):
                if 0<=yy<res and 0<=xx<res and not seen[yy,xx]: seen[yy,xx]=True; st.append((yy,xx))
        return np.array(out)
    blob(0,0)   # outside
    for yy,xx in zip(*np.nonzero(~a)):
        if seen[yy,xx]: continue
        b=blob(yy,xx)
        if len(b)<20: continue
        cx=(b[:,1].mean()-res/2)/res*2.2*r+C[0]; cz=(b[:,0].mean()-res/2)/res*2.2*r+C[2]
        holes.append((len(b),cx,cz,np.sqrt(len(b)/np.pi)/res*2.2*r))
    holes=sorted(holes,reverse=True)
    print('  rear-face holes (px, r):',[(h[0],round(h[3],4)) for h in holes[:9]])
    ch=[h for h in holes if np.hypot(h[1]-C[0],h[2]-C[2])>0.25*r][:6]
    ch=sorted(ch,key=lambda h:(np.arctan2(h[1]-C[0],-(h[2]-C[2])))%(2*np.pi))
    hr=float(np.median([h[3] for h in ch])) if ch else 0
    return [(h[1],h[2]) for h in ch],hr,C,r,y0,L

def round_parts(round_model,chambers,hole_r,y0,L,R,sc,t,region):
    """one Part per chamber: VR Reload's loose-round mesh (axis = y, tip at +y) scaled to the chamber,
    case head at the rear face of the cylinder"""
    import render
    v,F,uv,_=render.read_x_full(OUT+'models_X/WorldItems/%s.x'%round_model)
    c=(v.min(0)+v.max(0))/2; v=v-c
    k=0.97*hole_r/max(np.abs(v[:,0]).max(),np.abs(v[:,2]).max())
    v=v*np.array([k,0.9*L/np.ptp(v[:,1]),k])   # fat enough for the chamber, 90% of the cylinder long
    a,b,cc=v[F[:,0]],v[F[:,1]],v[F[:,2]]; fn=np.cross(b-a,cc-a)
    n=np.zeros_like(v)
    for j in range(3): np.add.at(n,F[:,j],fn)
    n/=np.maximum(np.linalg.norm(n,axis=1),1e-12)[:,None]
    out=[]
    for x,z in chambers:
        g=v+np.array([x,y0-0.0004-v[:,1].min(),z])
        out.append(Part(((g-t)/sc)@R,n@R,uv,F,region))
    print('  rounds: %s scale %.3f length %.4f in a %.4f cylinder'%(round_model,k,np.ptp(v[:,1]),L))
    return out

def static_gun(label,name,model,template,tex,texsize,exclude=(),pick=0,muzzle_z=None,textured=True,keep=None,tilt_axis=None,masks=None,R=None,mirrored=False,cylinder=None,rounds=None):
    """one-piece replacement. textured: single baseColor texture (first image) for every material,
    else flat colour tiles from the material colours. cylinder: {item name: tri mask or True} of revolver
    cylinder/crane triangles -> also emits <model>_Open with them swung out."""
    print(label)
    g=G_(name); pr=prims_by_name(g)
    parts=[]; cols=[]; tiles={}
    items=[(k,p) for k,p in pr.items() if k not in exclude and (keep is None or keep(k,p))]
    if textured:
        img=g.d['images'][g.d['textures'][g.d['materials'][items[0][1]['mat']]['pbrMetallicRoughness']['baseColorTexture']['index']]['source']]['uri']
        # rounds (a loose-round model name): the gun texture gives up its bottom 1/16 to the round texture
        GR=(0,0,1,15/16) if isinstance(rounds,str) else (0,0,1,1)
        parts=[P_(p,GR,mask=(masks or {}).get(k)) for k,p in items]
        mk=lambda p,region,m: P_(p,region,m)
        srcs=[(U+'Guns/%s/'%name+img,GR)]
        if isinstance(rounds,str): srcs.append((W_TEX+'BulletRound.png',ROUND_REGION))
    else:
        mats=sorted({p['mat'] for k,p in items}); n=int(np.ceil(np.sqrt(len(mats))))
        for i,mi in enumerate(mats): tiles[mi]=((i%n)/n,(i//n)/n,1/n,1/n)
        for k,p in items:
            parts.append(solid(p,tiles[p['mat']]))
        mk=lambda p,region,m: solid(p,region,m)
        srcs=[(mat_color(g,p),tiles[p['mat']]) for mi in mats for k,p in items if p['mat']==mi][:0]
        seen=set()
        for k,p in items:
            if p['mat'] not in seen: seen.add(p['mat']); srcs.append((mat_color(g,p),tiles[p['mat']]))
    ncyl=0
    if cylinder:  # re-split: fixed parts first, cylinder parts appended at the end
        fx=[];cy=[];cyk=[]
        for (k,p),part in zip(items,parts):
            m=cylinder.get(k)
            if m is None: fx.append(part); continue
            m=np.ones(len(p['idx']),bool) if m is True else m
            if (~m).any(): fx.append(Part(part.pos,part.nrm,part.uv,p['idx'][~m],part.region))
            cy.append(Part(part.pos,part.nrm,part.uv,p['idx'][m],part.region)); cyk.append(k)
        parts=fx+cy; ncyl=len(cy)
    if tilt_axis is not None:
        parts=tilt_parts(parts,tilt_axis,best_tilt(parts,template,tilt_axis))
    R,sc,t=fit_to(parts,template,pick) if R is None else fit_fixed(parts,template,R)
    if mirrored: R,t=mirror(R,t)
    if muzzle_z is not None: t=snap_muzzle(parts,R,sc,t,muzzle_z)
    if not ncyl: emit(model,template,[(x,None) for x in parts],R,sc,t,tex)
    if ncyl:
        fixed,cyl=parts[:-ncyl],parts[-ncyl:]
        rp=[]
        if isinstance(rounds,str):
            ch,hr,C,r,y0,L=find_chambers(cyl,R,sc,t)
            print('  %d chambers, hole r %.4f, cylinder r %.4f'%(len(ch),hr,r))
            rp=round_parts(rounds,ch,hr,y0,L,R,sc,t,ROUND_REGION)
        elif rounds:   # keys of the model's own chambered rounds: split out of the cylinder, one Part per chamber
            own=[x for x,k in zip(cyl,cyk) if k in rounds]; cyl=[x for x,k in zip(cyl,cyk) if k not in rounds]
            parts=fixed+cyl; ncyl=len(cyl)
            C,r,y0,L=cylinder_frame(cyl,R,sc,t)
            pieces=[]
            for x in own:
                lab=weld_components(x.pos,x.idx)
                for c in np.unique(lab):
                    g=x.pos[np.unique(x.idx[lab==c])]@R.T*sc+t; m=g.mean(0)
                    pieces.append((np.degrees(np.arctan2(m[0]-C[0],-(m[2]-C[2])))%360,x.sub(lab==c)))
            pieces.sort(key=lambda a:a[0]); rp=[]; last=None
            for ang,x in pieces:   # same chamber: within 20 degrees of the previous piece
                if last is None or ang-last>20: rp.append([])
                rp[-1].append(x); last=ang
            if len(rp)>1 and pieces[0][0]+360-pieces[-1][0]<20: rp[0]=rp.pop()+rp[0]
            print('  own rounds: %d chambers, %s pieces'%(len(rp),[len(g) for g in rp]))
        emit(model,template,[(x,None) for x in fixed+cyl],R,sc,t,tex)
        emit(model+'_Open',template,swing_out(fixed,cyl,R,sc,t),R,sc,t,tex)
        for n in range(1,len(rp)+1):
            ex=[q for g in rp[:n] for q in (g if isinstance(g,list) else [g])]
            emit(model+'_Open%d'%n,template,swing_out(fixed,cyl,R,sc,t,extra=ex),R,sc,t,tex)
    texture(srcs,TEXOUT(tex),texsize)
    return parts,R,sc,t

def bolt_open(model,template,parts,R,sc,t,tex,pick,travel=0.045,deg=75,bolt_parts=None):
    """bolt-action open states. pick(n,lo,hi): gun-frame box of a connected component -> part of the bolt
    (or pick=None and bolt_parts = the bolt Parts, parts = the fixed ones).
    _Back1 = handle lifted deg about the bolt axis, _Back2 = lifted + half travel back, _Back = full travel
    (travel in gun-frame units along -y; rifle meshes are ~0.58 scale, 0.045 ~ 8 cm). The handle may be on
    either side: its tip is the bolt point furthest from the bolt axis in x."""
    if pick is None:
        fixed=list(parts); bolt=list(bolt_parts)
    else:
        fixed=[];bolt=[]
        for p in parts:
            lab=weld_components(p.pos,p.idx); m=np.zeros(len(p.idx),bool)
            for L in np.unique(lab):
                g=p.pos[np.unique(p.idx[lab==L])]@R.T*sc+t
                if pick(int((lab==L).sum()),g.min(0),g.max(0)): m|=lab==L
            if (~m).any(): fixed.append(p.sub(~m))
            if m.any(): bolt.append(p.sub(m))
    bp,_=stack(bolt); g=bp@R.T*sc+t
    body=g[np.abs(g[:,0]-np.median(g[:,0]))<0.008]          # bolt body / shroud around its axis, not the handle
    pivot=np.array([(body[:,0].min()+body[:,0].max())/2,0,(body[:,2].min()+body[:,2].max())/2])
    knob=g[np.argmax(np.abs(g[:,0]-pivot[0]))]                # handle tip: the bolt point furthest out to the side
    a=np.radians(deg); v=knob-pivot
    sgn=1 if (-np.sin(a)*v[0]+np.cos(a)*v[2])>(np.sin(a)*v[0]+np.cos(a)*v[2]) else -1   # lift the handle (+z = up)
    up=[gun_rot_part(x,R,sc,t,pivot,sgn*deg) for x in bolt]
    print('  bolt tris %d, axis x %.4f z %.4f, handle lift %+d deg, travel %.3f'%(sum(len(x.idx) for x in bolt),pivot[0],pivot[2],sgn*deg,travel))
    for suf,k in (('_Back1',0),('_Back2',0.5),('_Back',1.0)):
        sh=np.array([0,-travel*k,0])
        emit(model+suf,template,[(x,None) for x in fixed]+[(x,sh if k else None) for x in up],R,sc,t,tex)

def clip_part(p,R,sc,t,y0,keep='below'):
    """saw a Part off at the gun-frame plane y=y0 (keep 'below' = y<y0, or 'above'), splitting the crossing
    triangles and capping every cut loop (outermost loops only: bores are closed over) with a flat face.
    Returned in source coordinates like gun_rot_part, so merge()/_rot_part work on it as usual."""
    g=p.pos@R.T*sc+t; n=p.nrm@R.T
    sgn=1.0 if keep=='below' else -1.0
    d=(g[:,1]-y0)*sgn                      # <=0 kept
    d=np.where(np.abs(d)<1e-7,-1e-7,d)     # nothing exactly on the plane
    P=list(g); N=list(n); UV=list(p.uv); T=[]; segs=[]
    cache={}
    def cut(i,j):
        k=(min(i,j),max(i,j))
        if k not in cache:
            a=d[i]/(d[i]-d[j]); cache[k]=len(P)
            P.append(g[i]+(g[j]-g[i])*a); N.append(n[i]+(n[j]-n[i])*a); UV.append(p.uv[i]+(p.uv[j]-p.uv[i])*a)
        return cache[k]
    for tri in p.idx:
        ins=d[tri]<=0
        if ins.all(): T.append(list(tri)); continue
        if not ins.any(): continue
        # rotate so the odd vertex is first
        if ins.sum()==1: r=int(np.argmax(ins))
        else: r=int(np.argmax(~ins))
        a,b,c=tri[r],tri[(r+1)%3],tri[(r+2)%3]
        ab=cut(a,b); ac=cut(a,c)
        if ins.sum()==1: T.append([a,ab,ac]); segs.append((ab,ac))
        else: T.append([ab,b,c]); T.append([ab,c,ac]); segs.append((ab,ac))
    P=np.array(P); N=np.array(N); UV=np.array(UV)
    # chain cut segments into loops (weld by position)
    key={}
    def kid(i):
        k=tuple(np.round(P[i,[0,2]]/1e-6).astype(np.int64)); return key.setdefault(k,i)
    adj={}
    for a,b in segs:
        a,b=kid(a),kid(b)
        if a==b: continue
        adj.setdefault(a,[]).append(b); adj.setdefault(b,[]).append(a)
    seen=set(); loops=[]
    for s0 in adj:
        if s0 in seen: continue
        loop=[s0]; seen.add(s0); prev=None; cur=s0
        while True:
            nx=[x for x in adj[cur] if x!=prev and (x not in seen or (x==s0 and len(loop)>2))]
            if not nx: break
            if nx[0]==s0: break
            prev,cur=cur,nx[0]; loop.append(cur); seen.add(cur)
        if len(loop)>=3: loops.append(loop)
    def inside(pt,poly):
        x,z=pt; c=False
        for i in range(len(poly)):
            x1,z1=poly[i]; x2,z2=poly[i-1]
            if (z1>z)!=(z2>z) and x<(x2-x1)*(z-z1)/(z2-z1)+x1: c=not c
        return c
    polys=[P[l][:,[0,2]] for l in loops]
    capn=np.array([0,sgn,0.0])
    ncap=0
    for li,l in enumerate(loops):
        if any(inside(polys[li].mean(0),polys[k]) and len(polys[k])>=3 and
               np.ptp(polys[k][:,0])*np.ptp(polys[k][:,1])>np.ptp(polys[li][:,0])*np.ptp(polys[li][:,1]) for k in range(len(loops)) if k!=li):
            continue   # inner loop (bore): covered by the outer cap
        c=len(P); P=np.vstack([P,P[l].mean(0)]); N=np.vstack([N,capn]); UV=np.vstack([UV,UV[l[0]]])
        base=len(P); P=np.vstack([P,P[l]]); N=np.vstack([N,np.tile(capn,(len(l),1))]); UV=np.vstack([UV,np.tile(UV[l[0]],(len(l),1))])
        for k in range(len(l)):
            tri=[c,base+k,base+(k+1)%len(l)]
            if np.cross(P[tri[1]]-P[tri[0]],P[tri[2]]-P[tri[0]])@capn<0: tri=[tri[0],tri[2],tri[1]]
            T.append(tri); ncap+=1
    T=np.array(T,np.int64)
    # the source winding may be the mirror of the gun frame's (merge() re-winds globally): keep caps consistent
    # with the source faces by matching each cap tri to its own normal the same way the source tris match theirs
    src_agree=((np.cross(P[T[:-ncap or None,1]]-P[T[:-ncap or None,0]],P[T[:-ncap or None,2]]-P[T[:-ncap or None,0]])*N[T[:-ncap or None,0]]).sum(1)>0).mean() if ncap else 1
    if ncap and src_agree<0.5: T[-ncap:]=T[-ncap:][:,[0,2,1]]
    print('  clip y=%.3f keep %s: %d loops, %d capped tris'%(y0,keep,len(loops),ncap))
    return Part(((P-t)/sc)@R,N@R,UV,T,p.region)

@gun('python')
def build_python():
    name='colt_python'; p=prims_by_name(G_(name))['studio_python.smd_ts_python_skin_0']
    cc=comps(p); cyl=np.zeros(len(p['idx']),bool)
    for c,(n,lo,hi) in comp_boxes(p,cc).items():
        # cylinder (444) and the ejector rod (108, on the cylinder axis). The rear pieces behind it (146, 78 tris)
        # are the frame's recoil shield: they stay in the gun (VR test 2026-12-08)
        if (n,round(lo[0],2)) in ((444,0.4),(108,-0.29)): cyl|=cc==c
    print('  cylinder tris',cyl.sum())
    static_gun('Colt Python',name,'VRReload_Python','M625_Revolver.x','VRReload_Python',(1024,1024),
               cylinder={'studio_python.smd_ts_python_skin_0':cyl},rounds='VRReload_Round357')

@gun('sw629')
def build_sw629():
    name='low-poly_sw_629_stealth_hunter'; pr=prims_by_name(G_(name))
    def compmask(k,n_want):
        p=pr[k]; cc=comps(p); m=np.zeros(len(p['idx']),bool)
        for c,(n,lo,hi) in comp_boxes(p,cc).items():
            if n==n_want: m|=cc==c
        return m
    # cylinder (11), chambered rounds (4-7), ejector rod (8: 104-tri piece), crane (9: 52-tri piece)
    cyl={'Object_11':True,'Object_4':True,'Object_5':True,'Object_6':True,'Object_7':True,
         'Object_8':compmask('Object_8',104),'Object_9':compmask('Object_9',52)}
    static_gun('S&W 629',name,'VRReload_SW629','Magnum_Revolver.x','VRReload_SW629',(64,64),
               exclude=('Object_17','Object_18','Object_19','Object_20','Object_21'),textured=False,cylinder=cyl,
               rounds=('Object_4','Object_5','Object_6','Object_7'))   # its own chambered rounds: one per _Open<n>

@gun('snub')
def build_snub():
    static_gun('.38 snub','38_snub_nose_revolver','VRReload_Snub','M36_Revolver.x','VRReload_Snub',(1024,1024),tilt_axis=0,
               cylinder={'Revolver12_low_M_PROPS3_0':True,'Revolver16_low_M_PROPS3_0':True},rounds='VRReload_Round38')  # cylinder + ejector rod


@gun('hunting_old')   # Charlie Tinley hunting rifle, superseded 2026-12-06 by the Remington 700
def build_hunting_old():
    name='hunting_rifle'; pr=prims_by_name(G_(name))
    # scope + rings ride on top (vanilla fits scopes as attachments); detachable box mag under the stock
    keep=drop_components(pr['defaultMaterial'],lambda n,lo,hi: lo[1]>=0.1 or (n==512 and hi[1]<0))
    parts,R,sc,t=static_gun('Hunting rifle',name,'VRReload_HuntingRifle','MSR788_Rifle.x','VRReload_HuntingRifle',(2048,2048),muzzle_z=0.0308,masks={'defaultMaterial':keep},mirrored=True)
    # bolt = 804-tri bolt (shroud, body in the port, handle stem) + 160-tri knob, both on the right (-x)
    bolt_open('VRReload_HuntingRifle','MSR788_Rifle.x',parts,R,sc,t,'VRReload_HuntingRifle',
              lambda n,lo,hi: (n==804 and lo[1]>0.03) or (n==160 and hi[0]<-0.009))

# ---------------- Remington 700s by calico16 (CC BY 4.0), material colours only ----------------
# source: barrel -z, up +y, real right = +x; bolt handle on +x. Proper rotation (orient), no mirror: in game +x shows
# on the RIGHT (VR evidence 2026-12-06: the +x revolver swing showed right, the -x hunting-rifle bolt showed left),
# so these bolts are right-handed like the real rifles (vanilla MSR meshes have theirs at -x = left).
def _r700(label,name,model,template,muzzle_z,bolt_names):
    print(label)
    g=G_(name); pr=prims_by_name(g)
    mats=sorted({p['mat'] for p in pr.values()}); n=int(np.ceil(np.sqrt(len(mats))))
    tiles={mi:((i%n)/n,(i//n)/n,1/n,1/n) for i,mi in enumerate(mats)}
    fixed=[solid(p,tiles[p['mat']]) for k,p in pr.items() if k not in bolt_names]
    bolt=[solid(pr[k],tiles[pr[k]['mat']]) for k in bolt_names]
    R,sc,t=fit_fixed(fixed+bolt,template,orient((0,0,-1),(0,1,0)))
    t=snap_muzzle(fixed,R,sc,t,muzzle_z)
    hx=(stack([solid(pr[bolt_names[-1]],(0,0,1,1))])[0]@R.T*sc+t)[:,0]
    print('  bolt handle x %.4f..%.4f (+x = right)'%(hx.min(),hx.max()))
    emit(model,template,[(x,None) for x in fixed+bolt],R,sc,t,model)
    bolt_open(model,template,fixed,R,sc,t,model,None,bolt_parts=bolt)
    cols=[]; seen=set()
    for p in pr.values():
        if p['mat'] not in seen: seen.add(p['mat']); cols.append((mat_color(g,p),tiles[p['mat']]))
    texture(cols,TEXOUT(model),(64,64))

@gun('hunting')
def build_hunting():
    # bolt = body (Cylinder.001), shroud (Cylinder.002), handle (Cylinder.004, last: used for the side check)
    _r700('Remington 700 (HuntingRifle)','remington_700','VRReload_HuntingRifle','MSR788_Rifle.x',0.0308,
          ('Cylinder.001_0','Cylinder.002_0','Cylinder.004_0'))

@gun('r700t')
def build_r700t():
    _r700('Remington 700 Police Tactical (VarmintRifle)','remington_700_police_tactical','VRReload_R700T','MSR700_Rifle.x',0.0331,
          ('Cylinder.003_0','Cylinder.001_0','Cylinder.004_0'))

@gun('m24')
def build_m24():
    print('M24')
    name='m24_bounty_hunter_sniper_rifle'; g=G_(name); pr=prims_by_name(g)
    SCOPE=('Object_20','Object_21','Object_22','Object_23')
    RB=(0,0,0.5,0.5); RM=(0.5,0,0.5,0.5); tiles={}; cols=[]; parts=[]
    for k,p in pr.items():
        if k in SCOPE: continue
        mat=g.d['materials'][p['mat']]; pb=mat['pbrMetallicRoughness']
        if 'baseColorTexture' in pb:
            parts.append(P_(p,RB if pb['baseColorTexture']['index']==0 else RM))
        else:
            if p['mat'] not in tiles:
                n=len(tiles); tiles[p['mat']]=(n*0.125,0.5,0.125,0.125); cols.append((mat_color(g,p),tiles[p['mat']]))
            parts.append(solid(p,tiles[p['mat']]))
    R,sc,t=fit_fixed(parts,'MSR788_Rifle.x',orient((1,0,0),(0,1,0)))
    R,t=mirror(R,t)
    t=snap_muzzle(parts,R,sc,t,0.0308)
    tex='VRReload_M24'
    emit('VRReload_M24','MSR788_Rifle.x',[(x,None) for x in parts],R,sc,t,tex)
    # bolt = 484-tri bolt (shroud, body, handle) + 304-tri knob, on the right (-x)
    bolt_open('VRReload_M24','MSR788_Rifle.x',parts,R,sc,t,tex,
              lambda n,lo,hi: (n==484 and lo[1]>0.03) or (n==304 and hi[0]<-0.02))
    td=TEXDIR(name)
    texture([(td+'Body_baseColor.png',RB),(td+'Metal_Stratched_baseColor.png',RM)]+cols,TEXOUT(tex),(1024,1024))

@gun('win1894')
def build_win1894():
    static_gun('Winchester 1894','winchester_1894','VRReload_Win1894','L92_Carbine.x','VRReload_Win1894',(2048,2048),muzzle_z=0.0263)


# ---------------- Mini-14 (JS14_Rifle, vanilla JS14) ----------------
# source: barrel along -z, up +y. Object_2/3 + Object_6 rings = scope (dropped), Object_4 = loose .223 rounds
# (dropped), Object_5 = two identical mags (seated at x~0, loose one at x~0.95: dropped) + bolt (1238 + 116 tris
# on top of the receiver), Object_6's 1028-tri piece = op rod with its handle, Object_7 = rifle, Object_8 = trigger.
MINI14_TRAVEL=0.6   # source units (~6 cm real): bolt / op-rod handle stroke
@gun('mini14')
def build_mini14():
    print('Mini-14')
    name='mini-14_ranch_rifle'; g=G_(name); pr=prims_by_name(g)
    o5=pr['Object_5']; c5=comps(o5); b5=comp_boxes(o5,c5)
    mag=np.zeros(len(o5['idx']),bool); bolt=np.zeros_like(mag)
    for c,(n,lo,hi) in b5.items():
        if hi[0]<0.5 and n==2556: mag|=c5==c          # seated magazine
        elif hi[0]<0.5: bolt|=c5==c                     # bolt + its small lug, on top of the receiver
    o6=pr['Object_6']; c6=comps(o6); b6=comp_boxes(o6,c6)
    oprod=np.zeros(len(o6['idx']),bool)
    for c,(n,lo,hi) in b6.items():
        if hi[1]<0.72 and lo[2]<-1.0: oprod|=c6==c
    print('  mag tris',mag.sum(),'bolt',bolt.sum(),'op rod',oprod.sum())
    FRAME=[P_(pr['Object_7']),P_(pr['Object_8'])]; MAG=P_(o5,mask=mag); BOLT=P_(o5,mask=bolt); OPROD=P_(o6,mask=oprod)
    R,sc,t=fit_to(FRAME+[MAG,BOLT,OPROD],'JS14.x')
    # real right side = -x (vanilla convention): the op-rod handle must end up there
    hx=(np.vstack([OPROD.pos[np.unique(OPROD.idx)]])@R.T*sc+t)[:,0]
    if hx.mean()>0:
        print('  op rod on +x: mirroring'); R,t=mirror(R,t)
    t=snap_muzzle(FRAME,R,sc,t,0.0321)
    back=shift_back(R,MINI14_TRAVEL,(0,0,-1))*sc
    tex='VRReload_Mini14'
    variants('VRReload_Mini14','JS14.x',FRAME,[BOLT,OPROD],[MAG],back,R,sc,t,tex)
    rifle_hand_mag('VRReload_Mini14Mag','JS14.x',[MAG],R,sc,tex)
    texture([(TEXDIR(name)+'mini14_baseColor.png',(0,0,1,1))],TEXOUT(tex),(2048,2048))

# ---------------- Mossberg 590 Mariner (JS3T_Shotgun, vanilla JS-3T_Tactical_Shotgun) ----------------
# source: barrel along -z, up +y, real right = +x; the fit is a proper rotation (no mirror), so the gun keeps its
# real handedness (ejection port on the right, like the real 590).
# Two primitives: receiver (metal) and furniture. Pump = furniture forend (3364 tris) + its inner sleeve (504)
# + front ring (456) + the two action bars of the receiver primitive (thin strips at x +-0.12, z -1.5..0.73).
JS3T_TRAVEL=0.85    # source units (~9 cm real): pump stroke
@gun('js3t')
def build_js3t():
    print('Mossberg 590 Mariner (JS3T)')
    name='mossberg_590_mariner'; g=G_(name); pr=prims_by_name(g)
    rec=pr['m590_receiver_m590_receiver_0']; fur=pr['m590_receiver_m590_furniture_0']
    RR=(0,0,0.5,1); RF=(0.5,0,0.5,1)
    cf=comps(fur); pf=np.zeros(len(fur['idx']),bool)
    for c,(n,lo,hi) in comp_boxes(fur,cf).items():
        if lo[2]>-3.05 and hi[2]<-1.13: pf|=cf==c          # forend + sleeve + front ring (+ any small bits on it)
    cr=comps(rec); prm=np.zeros(len(rec['idx']),bool)
    for c,(n,lo,hi) in comp_boxes(rec,cr).items():
        if abs(lo[2]+1.5)<0.01 and abs(hi[2]-0.73)<0.01 and hi[0]-lo[0]<0.03: prm|=cr==c   # action bars
    print('  pump tris: forend %d, action bars %d'%(pf.sum(),prm.sum()))
    fixed=[P_(rec,RR,~prm),P_(fur,RF,~pf)]; pump=[P_(fur,RF,pf),P_(rec,RR,prm)]
    R,sc,t=fit_to(fixed+pump,'JS-3T_Tactical_Shotgun.x')
    # bore centre at the muzzle (barrel end ring, source z < -4.88) onto the vanilla muzzle point (y 0.3822, z 0.025)
    P=rec['pos'][np.unique(rec['idx'])]; e=P[P[:,2]<-4.88]@R.T*sc+t
    bc=(e.min(0)+e.max(0))/2; t=t+np.array([-bc[0],0.3822-e[:,1].max(),0.025-bc[2]])
    print('  muzzle snap',(np.array([-bc[0],0.3822-e[:,1].max(),0.025-bc[2]])).round(4))
    back=shift_back(R,JS3T_TRAVEL,(0,0,-1))*sc
    tex='VRReload_JS3T'
    _pump_set('VRReload_JS3T','JS-3T_Tactical_Shotgun.x',fixed,pump,back,R,sc,t,tex)
    texture([(TEXDIR(name)+'m590_receiver_baseColor.png',RR),(TEXDIR(name)+'m590_furniture_baseColor.png',RF)],TEXOUT(tex),(2048,2048))
    p,_=stack(pump); q=p@R.T*sc+t
    print('  pump (closed) gun frame lo %s hi %s'%(q.min(0).round(4),q.max(0).round(4)))

# ---------------- Trapper carbine (TrapperCarbine): the VANILLA mesh T_Carabine articulated ----------------
# No downloadable model, so the vanilla mesh is split as-is (vanilla texture + UVs, gun frame unchanged).
# The magazine (12-tri box under the receiver) and the charging handle (20-tri block on the -x side of the
# receiver) are separate welded components; the body is closed under the magwell, so nothing needs patching.
TRAPPER_TRAVEL=0.035   # mesh units: charging-handle stroke (same as the M16 charging handle)
@gun('trapper')
def build_trapper():
    from render import read_x_full
    print('Trapper carbine (vanilla T_Carabine)')
    tpl='T_Carabine.x'
    v,F,uv,_=read_x_full(V+tpl); _,_,N=read_x_vertices(V+tpl)
    assert len(N)==len(v)
    cc=weld_components(v,F); mag=np.zeros(len(F),bool); hnd=np.zeros_like(mag)
    for c in np.unique(cc):
        m=cc==c; p=v[F[m].ravel()]; lo,hi=p.min(0),p.max(0)
        if hi[2]<0.001 and lo[2]<-0.04 and 0.06<lo[1] and hi[1]<0.11: mag|=m        # magazine
        elif hi[0]<-0.004 and lo[2]>0.01: hnd|=m                                    # charging handle
    print('  mag tris %d, handle tris %d, body %d'%(mag.sum(),hnd.sum(),(~(mag|hnd)).sum()))
    assert mag.sum() and hnd.sum()
    ALL=Part(v,N,uv,F); BODY=ALL.sub(~(mag|hnd)); MAG=ALL.sub(mag); HND=ALL.sub(hnd)
    I=np.eye(3); z=np.zeros(3); tex='T_Carabine'
    back=np.array([0,-TRAPPER_TRAVEL,0])
    for s,k in (('',0),('_Back1',1),('_Back2',2),('_Back',3)):
        sh=None if k==0 else back*k/3
        emit('VRReload_Trapper'+s,tpl,[(BODY,None),(HND,sh),(MAG,None)],I,1.0,z,tex)
        emit('VRReload_Trapper'+s+'_NoMag',tpl,[(BODY,None),(HND,sh)],I,1.0,z,tex)

# ---------------- single loose rounds for the hand (vanilla floor models show 3 bullets) ----------------
W_='C:/Program Files (x86)/Steam/steamapps/common/ProjectZomboid/media/models_X/WorldItems/'
W_TEX='C:/Program Files (x86)/Steam/steamapps/common/ProjectZomboid/media/textures/WorldItems/'
ROUND_REGION=(0,15/16,1/16,1/16)
# model: (vanilla FBX to take one bullet from, overall length m, case/rim diameter m)
ROUNDS={
    'VRReload_Round9mm': ('9mmRounds', 0.0297, 0.0099),
    'VRReload_Round45':  ('9mmRounds', 0.0324, 0.0120),
    'VRReload_Round38':  ('38SpecialBullets', 0.0394, 0.0112),
    'VRReload_Round357': ('38SpecialBullets', 0.0400, 0.0112),
    'VRReload_Round44':  ('38SpecialBullets', 0.0406, 0.0131),
    'VRReload_Round308': ('RifleAmmo', 0.0711, 0.0120),
    'VRReload_Round3030':('RifleAmmo', 0.0648, 0.0128),
    'VRReload_Round556': ('RifleAmmo', 0.0574, 0.0096),
}
# in the hand-mag frame (VRReload_M9MagHand's Bip01_Prop2 point): round along +y (tip forward, as in a mag),
# centred where the hand holds a magazine body
ROUND_CENTRE=np.array([0.0,0.021,0.02])
# VR tests 2026-12-06: revolver rounds at half size (confirmed); rifle rounds at 0.8 of real size (user's call);
# 9mm / .45 at real size (not tested yet).
ROUND_SCALE={'VRReload_Round38':0.5,'VRReload_Round357':0.5,'VRReload_Round44':0.5,
             'VRReload_Round308':0.8,'VRReload_Round3030':0.8,'VRReload_Round556':0.8}

@gun('rounds')
def build_rounds():
    from fbx import read_fbx_meshes
    print('Loose rounds')
    os.makedirs(OUT+'models_X/WorldItems',exist_ok=True)
    for name,(src,L,D) in ROUNDS.items():
        k=ROUND_SCALE.get(name,1.0); L,D=L*k,D*k
        g=read_fbx_meshes(W_+src+'.FBX')[0]
        lab=weld_components(g['pos'],g['idx'])
        best=None
        for c in np.unique(lab):   # one bullet: the component lying flattest (smallest z extent)
            vv=g['pos'][np.unique(g['idx'][lab==c])]
            if best is None or np.ptp(vv[:,2])<best[0]: best=(np.ptp(vv[:,2]),c)
        m=lab==best[1]
        corners=g['idx'][m].reshape(-1); p=g['pos'][corners]
        uv=g['uv'][m].reshape(-1,2); n=g['nrm'][m].reshape(-1,3)
        cen=p.mean(0); q=p-cen
        ax=np.linalg.svd(q,full_matrices=False)[2][0]
        s=q@ax; r=np.linalg.norm(q-np.outer(s,ax),axis=1)
        lo_end=r[s<s.min()+0.15*np.ptp(s)].mean(); hi_end=r[s>s.max()-0.15*np.ptp(s)].mean()
        if hi_end>lo_end: ax=-ax; s=-s        # tip (narrow end) at +s
        e2=np.cross(ax,[0,0,1.0]) if abs(ax[2])<0.9 else np.cross(ax,[1.0,0,0]); e2/=np.linalg.norm(e2); e3=np.cross(ax,e2)
        B=np.stack([e2,ax,e3])                # rows: new x, y (axis), z
        loc=q@B.T; loc[:,1]-=(loc[:,1].min()+loc[:,1].max())/2
        k=np.array([D/(2*max(np.abs(loc[:,0]).max(),np.abs(loc[:,2]).max())),L/np.ptp(loc[:,1]),0])
        k[2]=k[0]
        P=loc*k+ROUND_CENTRE
        N=(n@B.T)/k; N/=np.linalg.norm(N,axis=1)[:,None]
        UV=np.c_[uv[:,0],1-uv[:,1]]
        T=np.arange(len(P)).reshape(-1,3)
        a,b_,c_=P[T[:,0]],P[T[:,1]],P[T[:,2]]
        if ((np.cross(b_-a,c_-a)*(N[T[:,0]]+N[T[:,1]]+N[T[:,2]])).sum(1)>0).mean()<0.5: T=T[:,[0,2,1]]
        write_x(OUT+'models_X/WorldItems/%s.x'%name,V+'D_E_Pistol.x',name,P,N,UV,T,'BulletRound.png')
        print('  %-20s from %-16s tris=%d bbox=%s..%s'%(name,src,len(T),np.round(P.min(0),4),np.round(P.max(0),4)))

#@@NEW@@

if __name__=='__main__':
    os.makedirs(OUT+'models_X/weapons/firearm',exist_ok=True)
    os.makedirs(OUT+'textures/weapons/firearm',exist_ok=True)
    for k in (sys.argv[1:] or list(BUILDERS)):
        BUILDERS[k]()
