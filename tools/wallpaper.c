#include <stdio.h>
#include <stdlib.h>
#include <math.h>
typedef struct{float x,y,z;}V;
static inline V v(float a,float b,float c){V r={a,b,c};return r;}
static inline V add(V a,V b){return v(a.x+b.x,a.y+b.y,a.z+b.z);} static inline V mul(V a,float s){return v(a.x*s,a.y*s,a.z*s);} static inline V had(V a,V b){return v(a.x*b.x,a.y*b.y,a.z*b.z);}
static inline float dot(V a,V b){return a.x*b.x+a.y*b.y+a.z*b.z;} static inline V norm(V a){return mul(a,1/sqrtf(dot(a,a)));} static inline V mix(V a,V b,float t){return add(mul(a,1-t),mul(b,t));}
static inline float cl(float x,float a,float b){return x<a?a:x>b?b:x;} static inline float ss(float a,float b,float x){float t=cl((x-a)/(b-a),0,1);return t*t*(3-2*t);}
static inline float hs(int x,int y){unsigned n=(unsigned)x*374761393u+(unsigned)y*668265263u;n=(n^(n>>13))*1274126177u;return ((n^(n>>16))&0xffffff)/16777215.f;}
static inline float ns(float x,float y){float fx=floorf(x),fy=floorf(y);int i=fx,j=fy;float u=x-fx,w=y-fy;u=u*u*u*(u*(u*6-15)+10);w=w*w*w*(w*(w*6-15)+10);float a=hs(i,j),b=hs(i+1,j),c=hs(i,j+1),d=hs(i+1,j+1);return a+(b-a)*u+(c-a)*w+(a-b-c+d)*u*w;}
static float fbm(float x,float y,int o){float s=0,a=.5;for(;o--;){s+=a*ns(x,y);float t=x*1.6f-y*1.2f;y=x*1.2f+y*1.6f+7.3f;x=t+3.1f;a*=.5f;}return s;}
static float ridge(float x,float y,int o){float s=0,a=.55f,p=1;for(;o--;){float n=1-fabsf(ns(x,y)*2-1);n*=n;s+=a*n*p;p=cl(n*1.6f,0,1);float t=x*1.6f-y*1.2f;y=x*1.2f+y*1.6f+5.7f;x=t+1.9f;a*=.48f;}return s;}
int MODE,SEA=-1;   /* SEA: the season of the living landscape. 0 winter, 1 spring, 2 summer, 3 autumn, -1 as the older wallpapers */
#define LX 33.f
#define LZ 88.f
static float H(float x,float z,int o){
  float m=ss(150,330,z+fabsf(x)*.55f)*1.f; float valley=.38f+.62f*ss(10,150,fabsf(x+18));
  float h=-3; if(m>0){float r=ridge(x*.0083f+4.2f,z*.0083f+1.7f,o);h+=m*valley*(r*165-8);}
  float dx=(x-LX-10)/34,dz=(z-LZ-4)/19,d=dx*dx+dz*dz; if(d<2.2f){float b=exp(-d*1.7)*12.5f; b*=.62f+.62f*fbm(x*.09f,z*.09f,o); b+=(ridge(x*.17f+9,z*.17f,o>5?5:o)-.35f)*2.2f*exp(-d*1.5); float f=exp(-((x-LX)*(x-LX)+(z-LZ)*(z-LZ))/22); b=b*(1-f)+8.6f*f; if(SEA>=0){float hx=(x-LX-8.6f)/4.6f,hz=(z-LZ-1.0f)/3.4f,g=hx*hx+hz*hz;g=expf(-g*g*.8f);b=b*(1-g)+9.25f*g;}float k=b-3;if(k>h)h=k;}
  float ex=(x+62)/40,ez=(z-70)/14,e=ex*ex+ez*ez; if(e<2.2f){float b=exp(-e*1.6)*9*(.5f+.8f*fbm(x*.08f+3,z*.08f,o))+(ridge(x*.15f,z*.15f+4,o>5?5:o)-.4f)*2*exp(-e*1.4);if(b-3.4f>h)h=b-3.4f;}
  return h;}
static V aur(V d){V c=v(0,0,0);if(d.y<.015f||MODE)return c;const int N=170;float j=hs(d.x*91000,d.y*87000+d.z*5000);
  for(int i=0;i<N;i++){float a=(i+j)/N,alt=1+a*a*2.7f,t=alt/(d.y+.035f);float x=d.x*t,z=d.z*t;if(z>9||z<.4f)continue;float s=0,ray=0;
    for(int k=0;k<3;k++){float X=x*(k==1?-1:1)+k*4.7f;float f=(k==0?3.1f:k==1?4.6f:6.3f)+.62f*x*(k==1?-.35f:.42f)+.75f*sinf(X*1.05f+.6f+k)+.95f*(fbm(X*.55f+3+k,2.3f+k*3,3)-.45f)+.20f*sinf(X*4.3f+2*fbm(X*.9f,k,2));
      float w=(k==0?.085f:.11f)*(1+a*1.6f),q=(z-f)/w;if(fabsf(q)>3)continue;float g=expf(-q*q);float r=.30f+1.1f*ns(X*9+k*7,.5f)*ns(X*2.3f+4,1.5f)+.35f*ns(X*31,k);float env=.16f+ss(.16f,.60f,ns(X*.62f+1.7f+k*2.1f,8.4f))*(k==0?1.15f:k==1?.75f:.5f);s+=g*r*env;}
    if(s<=0)continue;float e=a<.06f?a/.06f:expf(-(a-.06f)*3.6f);V k=mix(v(.10f,1.f,.48f),v(.50f,.20f,.95f),ss(.25f,.80f,a));if(a<.08f)k=mix(v(.95f,.40f,.60f),k,a/.08f);c=add(c,mul(k,s*e));}
  return mul(c,.062f*ss(.015f,.10f,d.y));}
static V MOON;
static V sky(V d,int st){float y=d.y<0?0:d.y;V c;
  if(MODE==0){c=mix(v(.022f,.062f,.092f),v(.004f,.010f,.030f),ss(0,.55f,y));c=add(c,mul(v(.012f,.060f,.050f),expf(-y*8)));}
  else if(MODE==1){float s=d.x*-.55f+d.z*.83f;c=mix(v(1.0f,.42f,.16f),v(.42f,.17f,.30f),ss(.0f,.16f,y));c=mix(c,v(.10f,.09f,.25f),ss(.10f,.40f,y));c=mix(c,v(.025f,.035f,.12f),ss(.35f,.8f,y));c=add(c,mul(v(1.1f,.42f,.10f),powf(cl(s,0,1),14)*expf(-y*7)*.9f));}
  else{c=mix(v(.060f,.092f,.145f),v(.008f,.016f,.042f),ss(0,.6f,y));float m=cl(dot(d,MOON),0,1);c=add(c,mul(v(.55f,.65f,.8f),powf(m,900)*1.2f+powf(m,60)*.10f+powf(m,8)*.05f));if(st&&m>.99965f)c=mul(v(1.f,.97f,.88f),1.5f+.35f*fbm(d.x*160,d.y*160,4));}
  if(st){float u=atan2f(d.x,d.z)*420,w=asinf(cl(d.y,-1,1))*420;int i=floorf(u),k=floorf(w);float q=0;for(int a=-1;a<2;a++)for(int b=-1;b<2;b++){float r=hs(i+a+9000,k+b+7000);if(r>.984f){float px=i+a+.2f+.6f*hs(i+a+77,k+b),py=k+b+.2f+.6f*hs(i+a,k+b+99),g=(u-px)*(u-px)+(w-py)*(w-py);float mg=powf((r-.984f)/.016f,6);q+=expf(-g*(22-13*mg))*(.07f+1.5f*mg);}}
    float mw=expf(-powf((d.x*.75f+d.y*.55f-.30f)*3.6f,2))*fbm(d.x*7+3,d.y*7+d.z*3,5);if(MODE!=1)c=add(c,mul(v(.10f,.11f,.15f),mw*mw*1.1f*ss(.05f,.4f,y)));
    c=add(c,mul(v(.85f,.92f,1.f),q*ss(.02f,.25f,y)*(MODE==1?.35f*ss(.3f,.7f,y):MODE==2?.6f:1)));}
  if(MODE){/* thin clouds */float t=1/(d.y+.12f),x=d.x*t,z=d.z*t;float f=ss(.50f,.78f,fbm(x*.7f+1.2f,z*1.7f+3,6))*ss(.0f,.10f,d.y);V k=MODE==1?mix(v(1.f,.40f,.22f),v(.30f,.16f,.30f),ss(.05f,.42f,y)):v(.12f,.155f,.22f);c=mix(c,k,f*(MODE==1?.75f:.55f));}
  return add(c,aur(d));}
static V LD,LC,AMB,HAZE;
static float hit(V o,V d,float tm,int oc,float q){float t=1,pt=0,pd=1;for(int i=0;i<1400&&t<tm;i++){V p=add(o,mul(d,t));if(p.y>190&&d.y>0)return -1;float g=p.y-H(p.x,p.z,t>220?oc-2:oc);if(g<.0007f*t){for(int k=0;k<7;k++){float m=(pt+t)/2;V r=add(o,mul(d,m));if(r.y<H(r.x,r.z,oc))t=m;else pt=m;}return t;}pt=t;pd=g;t+=fmaxf(.05f,g*q+.0012f*t);}return -1;}
static V ter(V p,float t,V rd){float e=.0011f*t+.02f;int o=t>220?7:8;float h=H(p.x,p.z,o);V n=norm(v(h-H(p.x+e,p.z,o),e,h-H(p.x,p.z+e,o)));
  float far=ss(120,190,t);V rock=mul(mix(v(.10f,.095f,.10f),v(.19f,.175f,.165f),fbm(p.x*.6f,p.y*.9f+p.z*.6f,4)),1);if(far<.5f)rock=mul(rock,.62f);
  float sn=ss(.50f,.74f,n.y+.16f*(fbm(p.x*.11f,p.z*.11f,5)-.5f)*2)*ss(4,26,p.y+14*fbm(p.x*.05f,p.z*.05f,3))*far; float gr=(1-far)*ss(.72f,.9f,n.y)*ss(1.2f,3.5f,p.y);
  V al=mix(rock,v(.075f,.085f,.05f),gr*.8f);
  if(SEA>=0){static const float S0[4]={-14,18,84,50},S1[4]={6,62,132,100},G1[4]={10,52,86,70};
    float w=fbm(p.x*.05f,p.z*.05f,4)-.5f,fine=fbm(p.x*.35f+3,p.z*.35f,4),y=p.y+38*w;
    sn=ss(SEA==0?.34f:.44f,SEA==0?.60f:.70f,n.y+.16f*(fbm(p.x*.11f,p.z*.11f,5)-.5f)*2)*ss(S0[SEA],S1[SEA],y)*far;
    float steep=ss(.24f,.52f,n.y+.22f*(fine-.5f)),gm=SEA==0?0:steep*(1-ss(G1[SEA]-26,G1[SEA]+8,y))*far;
    V a=SEA==1?v(.085f,.135f,.040f):SEA==2?v(.060f,.118f,.032f):v(.205f,.088f,.026f),b=SEA==1?v(.135f,.150f,.050f):SEA==2?v(.105f,.140f,.042f):v(.215f,.150f,.040f);V g=mix(a,b,ss(.35f,.68f,fbm(p.x*.09f+9,p.z*.09f+2,4)));g=mul(g,.70f+.62f*fine);
    V near=SEA==0?v(.075f,.080f,.052f):SEA==3?mix(v(.150f,.082f,.028f),v(.130f,.115f,.038f),fine):mul(mix(a,b,fine),.95f);al=mix(mix(rock,near,gr*(SEA==0?.6f:.95f)),g,gm*.92f);
    if(SEA==1&&gr>.3f){float q=ns(p.x*9,p.z*9)*ns(p.x*23+4,p.z*23);if(q>.60f&&fine>.42f)al=mix(al,ns(p.x*1.3f,p.z*1.3f)>.5f?v(.85f,.72f,.12f):v(.80f,.36f,.58f),.85f);}
    if(SEA==0&&far<.5f)sn=ss(.62f,.86f,n.y+.30f*(fine-.5f))*ss(.9f,2.6f,p.y+1.4f*(fine-.5f));}
  if(SEA>=0&&far<.5f){static const float P[5][2]={{30.2f,75.6f},{31.2f,80.2f},{34.6f,83.4f},{38.2f,84.6f},{41.6f,86.6f}};float m=9;for(int i=0;i<4;i++){float ax=P[i][0],az=P[i][1],bx=P[i+1][0]-ax,bz=P[i+1][1]-az,q=cl(((p.x-ax)*bx+(p.z-az)*bz)/(bx*bx+bz*bz),0,1),ex=p.x-ax-bx*q,ez=p.z-az-bz*q;m=fminf(m,sqrtf(ex*ex+ez*ez));}
    float e=1-ss(.38f,.62f,m+.30f*(fbm(p.x*2.1f,p.z*2.1f,3)-.5f));al=mix(al,mul(v(.33f,.305f,.265f),.66f+.6f*hs((int)floorf(p.x*3.1f),(int)floorf(p.z*3.1f))),e*.92f);sn*=1-.72f*e;}
  al=mix(al,v(.80f,.86f,.95f),sn);
  float df=cl(dot(n,LD),0,1);if(df>0){float s=1;V q=add(p,mul(n,.3f));for(float k=2;k<130;k*=1.22f){V r=add(q,mul(LD,k));float g=(r.y-H(r.x,r.z,5))/k;s=fminf(s,.5f+9*g);if(s<=0)break;}df*=cl(s,0,1);}
  float ao=.45f+.55f*n.y;V c=had(al,add(mul(LC,df),mul(AMB,ao*(.65f+.35f*ss(-3,14,p.y)))));
  if(p.y<1.4f&&far<.5f)c=mul(c,.45f+.55f*ss(.1f,1.4f,p.y));
  float fg=1-expf(-powf(t*.0021f,1.5f));fg*=expf(-fmaxf(p.y,0)*.011f);if(SEA>0)fg*=MODE==4?.85f:.62f;return mix(c,HAZE,cl(fg+.10f*ss(150,300,t)*expf(-p.y*.05f),0,1));}
/* lighthouse: round tower, gallery, lantern, dome */
static float prof(float y){if(y<0)return 2.35f;if(y<13)return 2.2f-.85f*powf(y/13,.8f);if(y<13.35f)return 1.95f;if(y<13.6f)return 2.05f;if(y<16.1f)return 1.0f;if(y<16.35f)return 1.35f;if(y<17.7f){float k=(y-16.35f)/1.35f;return 1.28f*sqrtf(fmaxf(0,1-k*k));}if(y<19)return .06f;return 0;}
static int tower(V o,V d,float mx,float*T,V*col){V c=v(LX,5.2f,LZ);float a=d.x*d.x+d.z*d.z,b=(o.x-c.x)*d.x+(o.z-c.z)*d.z,k=(o.x-c.x)*(o.x-c.x)+(o.z-c.z)*(o.z-c.z)-2.5f*2.5f,D=b*b-a*k;if(D<0)return 0;float t=(-b-sqrtf(D))/a,t1=(-b+sqrtf(D))/a;if(t1<0)return 0;if(t<0)t=0;
  for(;t<t1&&t<mx;t+=.02f){V p=add(o,mul(d,t));float y=p.y-c.y,x=p.x-c.x,z=p.z-c.z,r=sqrtf(x*x+z*z);if(y<-3||y>19)continue;float R=prof(y);
    float rail=(y>13.6f&&y<14.7f&&r>1.86f&&r<1.98f);int post=rail&&(y>14.6f||(y>14.05f&&y<14.12f)||fabsf(sinf(atan2f(z,x)*10))<.20f);
    if(r<R||post){V n=norm(v(x,y>16.35f?(y-16.35f)*1.1f:.07f,z));float df=cl(dot(n,LD),0,1),rim=powf(1-fabsf(n.x*d.x+n.z*d.z),2.f);V al;float ang=atan2f(z,x);
      if(y<13){int red=((int)floorf((y+.2f)/2.64f))&1;al=red?v(.50f,.055f,.045f):v(.78f,.78f,.76f);float dirt=fbm(ang*3,y*.28f,5);al=mul(al,.68f+.55f*dirt);if(((y>2.4f&&y<3.3f)||(y>7.6f&&y<8.4f))&&fabsf(ang+1.25f)<.16f)al=v(.9f,.55f,.2f);}
      else if(y<13.6f)al=v(.13f,.14f,.15f);else if(y<16.1f)al=v(.10f,.11f,.12f);else al=v(.33f,.045f,.04f);if(post)al=v(.11f,.12f,.13f);
      V l=add(mul(LC,df*1.05f),add(mul(AMB,.62f+.38f*n.y),mul(AMB,rim*.9f)));*col=had(al,l);
      if(y<13&&fabsf(al.x-.9f)<.01f&&al.z<.25f)*col=SEA>=0&&MODE==3?v(.10f,.13f,.16f):SEA>=0&&MODE==4?v(.55f,.32f,.13f):v(1.15f,.62f,.20f);
      if(!post&&y>13.75f&&y<16.0f&&r<1.01f){float m=fabsf(sinf(ang*4));*col=m<.13f?v(.05f,.05f,.05f):SEA>=0&&MODE>2?add(mul(HAZE,.62f),v(.05f,.06f,.06f)):v(1.1f,1.05f,.95f);}
      *T=t;return 1;}}return 0;}
/* keeper's house */
static int house(V o,V d,float mx,float*T,V*col){float cx=LX+8.6f,cz=LZ+1.5f,by=4.4f;V lo=v(cx-3.4f,by-2,cz-2.1f),hi=v(cx+3.4f,by+5,cz+2.1f);float t0=0,t1=mx;float O[3]={o.x,o.y,o.z},DD[3]={d.x,d.y,d.z},L[3]={lo.x,lo.y,lo.z},Hh[3]={hi.x,hi.y,hi.z};for(int i=0;i<3;i++){float a=(L[i]-O[i])/DD[i],b=(Hh[i]-O[i])/DD[i];if(a>b){float q=a;a=b;b=q;}if(a>t0)t0=a;if(b<t1)t1=b;}if(t0>t1)return 0;
  for(float t=t0;t<t1;t+=.02f){V p=add(o,mul(d,t));float x=p.x-cx,y=p.y-by,z=p.z-cz;float top=2.6f+2.2f*(1-fabsf(z)/2.1f);int ch=fabsf(x-1.5f)<.32f&&fabsf(z)<.32f&&y<5.3f;if(y<top||ch){int roof=y>2.55f&&!ch&&fabsf(x)<3.39f;V n=roof?norm(v(0,1,z<0?-1:1)):fabsf(x)>3.37f?v(x<0?-1:1,0,0):v(0,0,-1);V al=roof?v(.10f,.09f,.10f):ch?v(.2f,.1f,.08f):mul(v(.50f,.11f,.07f),.75f+.4f*ns(x*7,y*.5f));if(roof)al=mul(al,.8f+.5f*ns(x*5,y*9));if(roof&&SEA==0)al=mul(v(.78f,.84f,.93f),.88f+.2f*ns(x*3,y*4));
      V l=add(mul(LC,cl(dot(n,LD),0,1)),mul(AMB,.7f+.3f*n.y));*col=had(al,l);if(!roof&&!ch&&z<-2.0f&&y>.95f&&y<2.05f){float w=fmodf(x+10.1f,2.1f);if(w<.95f){int bar=fabsf(w-.475f)<.045f||fabsf(y-1.5f)<.04f||w<.06f||w>.89f||y<1.02f||y>1.98f;*col=bar?mul(v(.8f,.8f,.78f),.18f):v(1.5f,.85f,.30f);}}*T=t;return 1;}}return 0;}
/* the same house in the living landscape: it stands on the ground, with a door, white frames, and light in the windows only when it is dark */
static int house2(V o,V d,float mx,float*T,V*col){float cx=LX+8.6f,cz=LZ+1.5f,by=6.15f;V c=v(cx-o.x,by+2.4f-o.y,cz-o.z);float b=dot(c,d);if(dot(c,c)-b*b>5.6f*5.6f)return 0;float t0=fmaxf(b-5.6f,0),t1=fminf(b+5.6f,mx);int dark=MODE!=3;float glow=MODE==2?1.f:MODE==1?.9f:MODE==4?.55f:0;
  for(float t=t0;t<t1;t+=.014f){V p=add(o,mul(d,t));float x=p.x-cx,y=p.y-by,z=p.z-cz,ax=fabsf(x),az=fabsf(z);if(y<-1||ax>3.75f||az>2.55f)continue;
    float ridge=4.75f-2.25f*az/2.1f;int ch=fabsf(x-1.5f)<.32f&&az<.32f&&y<5.55f&&y>2;int cap=fabsf(x-1.5f)<.40f&&az<.40f&&y>5.38f&&y<5.55f;
    int roof=y<ridge+.13f&&y>ridge-.06f&&y>1.95f&&ax<3.72f&&az<2.5f;int wall=ax<3.4f&&az<2.1f&&y<ridge&&!roof;if(!(ch||cap||roof||wall))continue;V n,al;
    if(roof&&!ch){n=ax>3.68f?v(x<0?-1:1,0,0):norm(v(0,1,z<0?-.95f:.95f));float row=fmodf((ridge+9)*3.1f,1.f);al=mul(v(.105f,.095f,.105f),(.72f+.5f*ns(x*5,y*9))*(row<.16f?.62f:1));if(az>2.42f||ax>3.62f)al=v(.74f,.74f,.71f);if(SEA==0&&n.y>.3f)al=mul(v(.78f,.84f,.93f),.90f+.18f*ns(x*3,y*4));}
    else if(ch||cap){n=norm(v(-d.x*.5f,y>5.5f?1:0,-d.z));al=mul(v(.27f,.13f,.10f),.7f+.5f*hs((int)(x*6+90),(int)(y*7)));if(cap)al=SEA==0?v(.78f,.84f,.93f):v(.12f,.12f,.12f);}
    else{int side=ax>3.37f;n=side?v(x<0?-1:1,0,0):v(0,0,z<0?-1:1);float q=side?z:x;al=mul(v(.50f,.105f,.065f),(.80f+.3f*ns(q*6,y*.6f))*(fmodf(q*3.2f+60,1.f)<.10f?.70f:1));if(y<.32f)al=mul(v(.30f,.29f,.28f),.6f+.7f*hs((int)(q*3+50),(int)(y*7+9)));
      if((side?az>1.97f:ax>3.24f)&&y>=.32f)al=v(.78f,.78f,.75f);
      float wx=side?fabsf(z):fminf(fabsf(x+2.05f),fabsf(x-2.05f)),wy=fabsf(y-1.48f);if(wx<.62f&&wy<.60f){al=v(.80f,.80f,.77f);if(wx<.50f&&wy<.48f&&wx>.045f&&wy>.04f){if(dark){V w=mul(v(1.75f,1.0f,.36f),glow*(.72f+.28f*(1-wy*2)));*col=MODE==4?add(w,v(.05f,.06f,.07f)):w;}else*col=add(mul(HAZE,.34f),v(.02f,.03f,.04f));*T=t;return 1;}}
      if(!side&&z<0&&fabsf(x-.05f)<.54f&&y<2.12f&&y>.26f){al=v(.80f,.80f,.77f);if(fabsf(x-.05f)<.43f&&y<2.0f){al=mul(v(.055f,.145f,.115f),fabsf(fabsf(x-.05f)-.2f)<.02f?.6f:1);if(fabsf(x-.32f)<.035f&&fabsf(y-1.1f)<.04f)al=v(.6f,.5f,.25f);if(y>1.52f&&y<1.86f&&fabsf(x-.05f)<.27f&&dark){*col=mul(v(1.6f,.9f,.34f),glow);*T=t;return 1;}}}
      if(!side&&z<0&&y<.14f&&fabsf(x-.05f)<.8f)al=v(.42f,.41f,.39f);}
    V l=add(mul(LC,cl(dot(n,LD),0,1)),mul(AMB,.66f+.34f*n.y));if(dark&&z<-2&&y<2.4f)l=add(l,mul(v(1.f,.55f,.2f),glow*.30f*expf(-.6f*(x-.05f)*(x-.05f)-.5f*(y-1.9f)*(y-1.9f))));*col=had(al,l);*T=t;return 1;}return 0;}
/* the little pier at the island of the lighthouse, with a lamp at its end. The boat beside it is drawn by the browser, because it rocks */
#define PX 30.6f
#define PZ 76.2f
#define PL 11.5f
static int dock(V o,V d,float mx,float*T,V*col){const float ux=-.80f,uz=-.60f;float cx=PX+ux*PL*.5f,cz=PZ+uz*PL*.5f;{V c=v(cx-o.x,1.6f-o.y,cz-o.z);float b=dot(c,d);if(dot(c,c)-b*b>7.6f*7.6f)return 0;float t0=b-7.6f,t1=b+7.6f;if(t1<0)return 0;if(t0<0)t0=0;if(t1>mx)t1=mx;
  for(float t=t0;t<t1;t+=.012f){V p=add(o,mul(d,t));if(p.y>4.3f||p.y<-1.2f)continue;float x=p.x-PX,z=p.z-PZ,s=x*ux+z*uz,w=-x*uz+z*ux,y=p.y;if(s<-1.5f||s>PL+.4f||fabsf(w)>1.5f)continue;V al,n=v(0,1,0);int k=0;
    if(y>.92f&&y<1.08f&&s<PL&&fabsf(w)<.95f){float q=fmodf(s+9,.34f);if(!(q<.035f&&y>1.02f)){k=1;float pl=hs((int)((s+9)/.34f),3);al=mul(v(.30f,.235f,.165f),.62f+.55f*pl+.25f*ns(w*9,s*40));if(y<1.05f){n=fabsf(w)>.90f?v(-uz*(w>0?1:-1),0,ux*(w>0?1:-1)):v(ux,0,uz);al=mul(al,.7f);}}}
    if(!k){float a=s-.5f*PL*floorf(s/(.25f*PL)+.5f)*.5f,b=fabsf(w)-.86f;if(s>.3f&&a*a+b*b<.0169f&&y<1.72f){k=1;float l=sqrtf(a*a+b*b)+1e-4f;n=y>1.69f?v(0,1,0):norm(v((a*ux-(w>0?1:-1)*b*uz)/l,0,(a*uz+(w>0?1:-1)*b*ux)/l));al=mul(v(.21f,.165f,.125f),.7f+.5f*ns(y*6,s*9));if(y>1.52f)al=v(.62f,.62f,.60f);}}
    if(!k){float a=s-PL+.22f,b=w+.86f;if(a*a+b*b<.0036f&&y<3.3f&&y>1){k=1;n=norm(v(d.x*-1,0,d.z*-1));al=v(.06f,.065f,.07f);}
      if(!k&&y>3.18f&&y<3.66f&&fabsf(a)<.19f&&fabsf(b)<.19f){k=1;if(y>3.58f||y<3.23f){al=v(.05f,.055f,.06f);}else{*col=MODE==3?v(.85f,.72f,.50f):MODE==4?v(1.5f,1.0f,.48f):v(2.3f,1.35f,.52f);*T=t;return 1;}}}
    if(!k&&y>1.07f&&y<1.72f&&s>2.0f&&s<2.75f&&w>.12f&&w<.82f){k=1;al=mul(v(.34f,.24f,.13f),fmodf(y*4.6f,1.f)<.12f?.4f:.9f);n=y>1.69f?v(0,1,0):norm(v(-d.x,0,-d.z));}
    if(!k){float a=s-1.35f,b=w-.45f,R=.30f+.05f*(1-(y-1.45f)*(y-1.45f)*6);if(y>1.07f&&y<1.86f&&a*a+b*b<R*R){k=1;n=y>1.83f?v(0,1,0):norm(v(a*ux-b*uz,0,a*uz+b*ux));al=fabsf(y-1.25f)<.035f||fabsf(y-1.68f)<.035f?v(.10f,.10f,.11f):v(.13f,.24f,.34f);}}
    if(k){if(SEA==0&&n.y>.9f)al=mix(al,v(.78f,.84f,.93f),.80f);V l=add(mul(LC,cl(dot(n,LD),0,1)),mul(AMB,.62f+.38f*n.y));float q=(s-PL+.2f)*(s-PL+.2f)+(w+.86f)*(w+.86f)+(y-3.4f)*(y-3.4f);if(MODE!=3)l=add(l,mul(v(1.f,.58f,.22f),(MODE==2?1.5f:MODE==1?1.1f:.5f)/(1.2f+q)));*col=had(al,l);*T=t;return 1;}}}return 0;}
static V trace(V o,V d,int st){float t=hit(o,d,760,st?8:6,st?.13f:.22f);float T;V c;float m=t>0?t:900;int a=tower(o,d,m,&T,&c);if(a)m=T;V c2;float T2;if(house(o,d,m,&T2,&c2))return c2;if(a)return c;if(t>0)return ter(add(o,mul(d,t)),t,d);return sky(d,st);}
int main(int ac,char**av){int W=ac>4?atoi(av[1]):2,Ht=ac>4?atoi(av[2]):2;MODE=ac>4?atoi(av[3]):3;int AA=ac>4?atoi(av[4]):1;
  if(MODE==0){LD=norm(v(-.55f,.62f,-.35f));LC=v(.10f,.20f,.21f);AMB=v(.026f,.082f,.078f);HAZE=v(.018f,.054f,.070f);}
  if(MODE==1){LD=norm(v(-.72f,.17f,.42f));LC=v(2.1f,.92f,.42f);AMB=v(.17f,.14f,.24f);HAZE=v(.50f,.22f,.20f);}
  if(MODE==2){MOON=norm(v(-.30f,.43f,.85f));LD=norm(v(-.60f,.55f,.10f));LC=v(.42f,.52f,.68f);AMB=v(.060f,.085f,.125f);HAZE=v(.050f,.080f,.125f);}
  if(MODE==3){LD=norm(v(-.62f,.55f,-.30f));LC=v(1.55f,1.42f,1.20f);AMB=v(.30f,.41f,.56f);HAZE=v(.42f,.57f,.74f);}
  if(MODE==4){LD=norm(v(-.2f,.95f,-.2f));LC=v(.22f,.23f,.24f);AMB=v(.40f,.44f,.49f);HAZE=v(.40f,.44f,.48f);}
  V o=v(0,7.2f,0);float pit=.135f,f=1.28f;float*B=malloc(W*Ht*12);
  if(ac==2){for(float z=82;z<93;z+=1.5f){fprintf(stderr,"z %.1f:",z);for(float x=36;x<48;x+=1.5f)fprintf(stderr," %.1f",H(x,z,8));fprintf(stderr,"\n");}for(float x=18;x<50;x+=4){for(float z=60;z<92;z+=.2f)if(H(x,z,8)>0){fprintf(stderr,"shore x %.0f z %.1f\n",x,z);break;}}return 0;}
  {V p=v(LX-o.x,5.2f+14.9f-o.y,LZ);float z=p.z*cosf(pit)+p.y*sinf(pit),y=p.y*cosf(pit)-p.z*sinf(pit);fprintf(stderr,"lamp %.4f %.4f\n",.5+p.x/z*f*Ht/2/W,.5-y/z*f/2);}
  /* for the living landscape: only land and the land mirrored in still water. The browser draws the sky, the waves and the light itself.
     Out come six numbers: the colour, how much is sky, how much is water, and the distance (on water: how much of the mirror is sky) */
  if(ac>5){SEA=ac>6?atoi(av[6]):-1;float*Q=malloc((size_t)W*Ht*24);
    #pragma omp parallel for schedule(dynamic,4)
    for(int j=0;j<Ht;j++)for(int i=0;i<W;i++){V s=v(0,0,0);float n=0,sk=0,wa=0,ms=0,dp=0;for(int k=0;k<AA*AA;k++){float jx=(k%AA+.5f)/AA,jy=(k/AA+.5f)/AA;float x=(2*(i+jx)-W)/Ht/f,y=(Ht-2*(j+jy))/Ht/f;V d=norm(v(x,y*cosf(pit)+sinf(pit),cosf(pit)-y*sinf(pit)));
      float tw=d.y<-.0005f?-o.y/d.y:1e9f,th=hit(o,d,fminf(tw,760),8,.13f),T,T2;V q,c;float m=th>0?th:fminf(tw,900);int land=1;float t=m;
      if(house2(o,d,m,&T2,&q)){c=q;t=T2;int b=tower(o,d,T2,&T,&q);if(b){c=q;t=T;}}else if(tower(o,d,m,&T,&q)){c=q;t=T;}else if(th>0)c=ter(add(o,mul(d,th)),th,d);else land=0;
      if(SEA>=0&&dock(o,d,land?t:fminf(tw,900),&T,&q)){c=q;t=T;land=1;}
      if(land){s=add(s,c);n++;dp+=1-expf(-t*.004f);}
      else if(tw<1e8f){wa++;V p=add(o,mul(d,tw));p.y=.05f;V r=d;r.y=fmaxf(-r.y,.004f);r=norm(r);float h=hit(p,r,760,7,.16f),mm=h>0?h:900;int a=0;
        if(house2(p,r,mm,&T2,&q)){c=q;a=1;}else if(tower(p,r,mm,&T,&q)){c=q;a=1;}else if(h>0){c=ter(add(p,mul(r,h)),h,r);a=1;}if(SEA>=0&&dock(p,r,mm,&T,&q)){c=q;a=1;}
        float fm=H(p.x,p.z,7);if(fm>-.9f){float u=ss(-.9f,-.05f,fm)*ss(.42f,.7f,fbm(p.x*1.7f,p.z*1.7f,4));V w=mul(add(AMB,mul(LC,.15f)),.8f);if(u>.35f){c=w;a=1;}}
        if(a){s=add(s,c);n++;}else ms++;}
      else sk++;}
      float A=AA*AA,*P=Q+6*((size_t)j*W+i);if(n>0)s=mul(s,1/n);P[0]=fminf(s.x,6);P[1]=fminf(s.y,6);P[2]=fminf(s.z,6);P[3]=sk/A;P[4]=wa/A;P[5]=(wa>0?ms/wa:n>0?dp/n:1);if(n==0)P[0]=-1;}
    fwrite(Q,24,(size_t)W*Ht,stdout);return 0;}
  #pragma omp parallel for schedule(dynamic,4)
  for(int j=0;j<Ht;j++)for(int i=0;i<W;i++){V s=v(0,0,0);for(int k=0;k<AA*AA;k++){float jx=(k%AA+.5f)/AA,jy=(k/AA+.5f)/AA;float x=(2*(i+jx)-W)/Ht/f,y=(Ht-2*(j+jy))/Ht/f;V d=norm(v(x,y*cosf(pit)+sinf(pit),cosf(pit)-y*sinf(pit)));V c;float tw=d.y<-.0005f?-o.y/d.y:1e9f;
      float th=hit(o,d,fminf(tw,760),8,.13f);float T,T2;V q;float m=th>0?th:fminf(tw,900);
      if(house(o,d,m,&T2,&q)||tower(o,d,m,&T,&q))c=trace(o,d,1);else if(th>0)c=ter(add(o,mul(d,th)),th,d);else if(tw<1e8f){V p=add(o,mul(d,tw));float a=1/(1+tw*.010f);float e=.07f;float w0=fbm(p.x*.55f,p.z*1.0f,5)+.6f*fbm(p.x*.12f+4,p.z*.30f,4);float wx=fbm((p.x+e)*.55f,p.z*1.0f,5)+.6f*fbm((p.x+e)*.12f+4,p.z*.30f,4),wz=fbm(p.x*.55f,(p.z+e)*1.0f,5)+.6f*fbm(p.x*.12f+4,(p.z+e)*.30f,4);
        V n=norm(v((w0-wx)/e*.055f*a,1,(w0-wz)/e*.13f*a));float b=dot(d,n);V r=add(d,mul(n,-2*b));if(r.y<.004f)r.y=.004f;r=norm(r);float F=.03f+.97f*powf(1-cl(-b,0,1),5);V rc=trace(add(p,v(0,.05f,0)),r,0);V dp=mul(HAZE,.16f);c=mix(dp,rc,cl(F*1.12f,0,1));float fo=1-expf(-powf(tw*.0022f,1.6f));c=mix(c,HAZE,cl(fo*.75f,0,1));
        float fm=H(p.x,p.z,7);if(fm>-.9f){float u=ss(-.9f,-.05f,fm)*ss(.42f,.7f,fbm(p.x*1.7f,p.z*1.7f,4));c=add(c,mul(add(AMB,mul(LC,.15f)),u*.8f));}}
      else c=sky(d,1);s=add(s,v(fminf(c.x,6),fminf(c.y,6),fminf(c.z,6)));}
    s=mul(s,1.f/(AA*AA));float*P=B+3*(j*W+i);P[0]=s.x;P[1]=s.y;P[2]=s.z;}
  fwrite(B,12,W*Ht,stdout);return 0;}
