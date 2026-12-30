import sys,numpy as np,cv2
W,H,n,out=int(sys.argv[1]),int(sys.argv[2]),sys.argv[3],sys.argv[4]
a=np.fromfile(n,np.float32).reshape(H,W,3)
ex={'0':2.5,'1':1.05,'2':2.0}[sys.argv[5]]; a=a*ex
b=np.clip(a-.75,0,3); s=W/1920
g=sum(cv2.GaussianBlur(b,(0,0),k*s) for k in(4,14,40))*.22+cv2.GaussianBlur(a,(0,0),30*s)*.10
a=a*.94+g; a=(a*(2.51*a+.03))/(a*(2.43*a+.59)+.14)
yy,xx=np.mgrid[0:H,0:W]; v=1-.30*np.clip((((xx/W-.5)/.62)**2+((yy/H-.5)/.72)**2)-.35,0,1); a=np.clip(a*v[...,None],0,1)**(1/2.2)
l=a.mean(2,keepdims=True); a=np.clip(l+(a-l)*1.12,0,1)
r=np.random.default_rng(1); a=np.clip(a+r.normal(0,.006,(H,W,1)),0,1)
cv2.imwrite(out,(a[...,::-1]*255+.5).astype(np.uint8),[cv2.IMWRITE_JPEG_QUALITY,86])
