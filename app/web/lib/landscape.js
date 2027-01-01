/* MorphyOS: the living landscape. The mountains are pictures (made by tools/wallpaper.c). The sky, the sun, the moon, the
   clouds, the sea, the light of the lighthouse and the whale are drawn here, by the graphics card, a few times a second.
   It knows nothing about your home: the page tells it the colour of the light, and the weather if you have turned that on. */
window.Landscape=(()=>{
const VERT="attribute vec2 a;void main(){gl_Position=vec4(a,0.,1.);}";
const FRAG=`precision highp float;
uniform vec2 res;uniform vec4 view;uniform float t,th,wind,day,night,cloud,rain,snow,fog,flash,pic,power,whT,gain;
uniform vec4 W;uniform vec3 zen,hor,glow,sun,moon,phase,ccol,cdark,lamp,amb,fogc;uniform vec4 star;uniform float starT;uniform vec3 whP;uniform float birds,aur,goats,burn,smoke;uniform vec2 drift;
uniform sampler2D A,B,C,D,M,N,S;
const vec3 O=vec3(0.,7.2,0.),L=vec3(33.,20.1,88.);const float F=1.28;
float h1(vec2 p){p=fract(p*vec2(.1031,.1030));p+=dot(p,p.yx+33.33);return fract((p.x+p.y)*p.x);}
float ns(vec2 p){vec2 i=floor(p),f=p-i;f=f*f*f*(f*(f*6.-15.)+10.);return texture2D(N,(i+f+.5)/256.,-16.).r;}
float fbm(vec2 p){float s=0.,a=.5;for(int i=0;i<5;i++){s+=a*ns(p);p=mat2(1.6,1.2,-1.2,1.6)*p+7.3;a*=.5;}return s;}
vec3 land(vec2 u){vec3 c=vec3(0.);if(W.x>.002)c+=W.x*texture2D(A,u).rgb;if(W.y>.002)c+=W.y*texture2D(B,u).rgb;if(W.z>.002)c+=W.z*texture2D(C,u).rgb;if(W.w>.002)c+=W.w*texture2D(D,u).rgb;return c;}
vec2 clouds(vec3 d){if(cloud<.02)return vec2(0.);vec2 p=d.xz/(d.y+.17);p=p*vec2(.62,1.25)+drift;float q=fbm(p)+.18*(ns(p*3.1+drift*3.)-.5);
  float e=mix(.70,.20,cloud),a=smoothstep(e,e+.30,q);float l=clamp((fbm(p+vec2(.16,-.20))-q)*3.2+.55,0.,1.);return vec2(max(a*mix(.72,1.,cloud),smoothstep(.72,.97,cloud))*smoothstep(-.02,.07,d.y),l);}
vec3 sky(vec3 d,float direct){float y=max(d.y,0.);vec3 c=mix(hor,zen,1.-exp(-y*3.1));float s=max(dot(d,sun),0.);
  if(aur>.01){float ya=asin(clamp(d.y,0.,1.)),xa=atan(d.x,d.z);for(int i=0;i<2;i++){float k=float(i),b=.20+.11*k+.075*sin(xa*(2.1+k)+t*.035+k*2.)+.05*sin(xa*5.3-t*.05+k),h=ya-b;float ray=.45+.75*ns(vec2(xa*34.+t*.10+k*40.,t*.05))*ns(vec2(xa*9.-t*.04,k*7.+t*.02))*2.;
      float e=smoothstep(-.012,.016,h)*exp(-max(h,0.)*(5.2+2.*k)),env=smoothstep(.22,.62,ns(vec2(xa*1.7+t*.018+k*9.,3.+t*.012)));vec3 q=mix(vec3(.16,1.,.52),vec3(.52,.24,.95),smoothstep(.02,.34,h));c+=aur*q*e*ray*env*(.50-.14*k);}}
  c+=glow*(pow(s,5.)*.42*exp(-y*3.2)+pow(s,40.)*.22);float m=max(dot(d,moon),0.);c+=vec3(.55,.66,.85)*night*power*(pow(m,700.)*.30+pow(m,60.)*.13+pow(m,7.)*.07);
  if(direct>.5){
    if(night>.01){vec2 u=vec2(atan(d.x,d.z),asin(clamp(d.y,-1.,1.)))*230.,i=floor(u);float q=0.;for(int a=0;a<2;a++)for(int b=0;b<2;b++){vec2 k=i+vec2(a,b);float r=h1(k+91.);if(r>.975){vec2 o=k+vec2(h1(k+7.),h1(k+51.))*.8-.4-u+.0;float g=(r-.975)/.025;g*=g*g;q+=exp(-dot(o,o)*(22.-12.*g))*(.16+1.3*g)*(.82+.18*sin(t*(1.+3.*h1(k))+r*900.));}}
      float mw=exp(-pow((d.x*.75+d.y*.55-.30)*3.4,2.))*fbm(d.xy*6.+3.);c+=night*(vec3(.86,.92,1.)*q*smoothstep(.02,.22,y)+vec3(.20,.22,.32)*mw*mw*.9*smoothstep(.05,.4,y));}
    vec3 r=normalize(cross(vec3(0.,1.,0.),moon)),up=cross(moon,r);vec2 q=vec2(dot(d,r),dot(d,up))/.030;float k=dot(q,q);
    if(night>.01&&k<1.2&&dot(d,moon)>0.){float e=1.-smoothstep(.93,1.,sqrt(k));vec3 n=vec3(q,sqrt(max(0.,1.-k)));float lit=smoothstep(-.06,.20,dot(n,phase));float f=.80+.34*(fbm(q*1.7+4.)-.35)-.22*smoothstep(.45,.62,fbm(q*1.1+9.));c=mix(c,c*.55+vec3(.035,.045,.07)+vec3(1.,.97,.88)*lit*f*1.06,e*min(1.,night*1.4));}
    float a=acos(min(s,1.));c=mix(c,vec3(1.,.97,.86),(1.-smoothstep(.024,.030,a))*smoothstep(-.05,.0,sun.y)*step(.01,day));c+=vec3(1.,.82,.55)*exp(-a*a*190.)*.50*day;}
  vec2 cl=clouds(d);vec3 cc=mix(cdark,ccol,cl.y)+glow*pow(s,8.)*.35+vec3(.30,.36,.46)*pow(m,12.)*night*power*.55;cc=mix(cc,hor,.55*exp(-y*9.));c=mix(c,cc,cl.x*mix(.86,.985,cloud));
  return c+flash*vec3(.55,.6,.75)*(.25+.75*cl.x);}
/* the two beams that turn with the lamp */
float beam(vec3 o,vec3 d,float far){float sum=0.;for(int i=0;i<2;i++){float an=th+float(i)*3.14159;vec3 b=vec3(sin(an),-.018,cos(an)),w=o-L;float bb=dot(d,b),dd=dot(d,w),ee=dot(b,w),den=max(1.-bb*bb,.004),q=max((ee-bb*dd)/den,0.),s=dot(L+b*q-o,d);if(s<0.)continue;
  float wd=.55+q*.040,r=length(o+d*s-L-b*q);sum+=exp(-r*r/(wd*wd))/(wd*sqrt(den+.05))*exp(-q*.011)*smoothstep(far+3.,far-3.,s);}return sum;}
float lit(vec3 p){vec3 v=p-L;float r=length(v.xz),a=abs(sin(atan(v.x,v.z)-th)),e=abs(v.y/r+.018);return exp(-a*a*330.)*exp(-e*e*26.)*exp(-r*.0055);}
/* the whale: it rolls over an arch, so first the head comes, then the long back, and the tail at last */
float wr(float u){return 2.15*pow(clamp(u*3.6,0.,1.),.45)*(1.-.60*smoothstep(.38,.86,u)-.30*smoothstep(.70,1.,u));}
vec3 wl(vec3 p){p-=whP;p.x*=sign(whT);p.xz=mat2(.90,-.436,.436,.90)*p.xz;return p;}
float wd(vec3 w){vec3 p=wl(w);float T=abs(whT),R=mix(17.,10.,smoothstep(.62,.84,T)),h=mix(.55,2.3,smoothstep(.66,.84,T))-5.*smoothstep(.90,1.,T)-4.*(1.-smoothstep(0.,.10,T));p.y+=R-h;float a=atan(p.x,p.y),q=length(p.xy)-R,LL=25.,u=(mix(-9.,31.5,T)-a*R)/LL,c=clamp(u,0.,1.),r=wr(c);
  float b=length(vec3(q,p.z*.92,(u-c)*LL))-r;vec3 f=vec3((u-.74)*LL-.5*(q-wr(.74)),q-wr(.74)-.05,p.z);b=min(b,(length(f/vec3(.55,.36,.11))-1.)*.11);
  float z=abs(p.z),x=(u-1.02)*LL-z*.42;float k=length(vec3(x/(1.15-.24*z),(q-.24*z)/.30,max(z-.1,0.)/3.1));b=min(b,(k-1.)*.15);return b;}
vec4 whale(vec3 o,vec3 d,float far){if(whT==0.)return vec4(0.);vec3 c=whP+vec3(0.,1.,0.)-o;float s=dot(c,d);if(length(c-d*s)>17.||s<0.)return vec4(0.);float x=max(s-15.,.1);
  float best=9.,xb=0.;bool hit=false;for(int i=0;i<90;i++){float g=wd(o+d*x),q=g/(x*.00105);if(q<best){best=q;xb=x;}if(g<.008){hit=true;break;}x+=max(g*.8,.016);if(x>s+17.)break;}
  if(!hit&&best>1.3)return vec4(0.);if(!hit)x=xb;vec3 p=o+d*x;if(p.y<-.12||x>far+.5)return vec4(0.);float g=wd(p);vec2 e=vec2(.05,0.);vec3 n=normalize(vec3(wd(p+e.xyy)-g,wd(p+e.yxy)-g,wd(p+e.yyx)-g));vec3 q=wl(p);float sp=fbm(q.xz*2.2+p.y);
  vec3 l=normalize(mix(moon,sun,step(.01,day)));vec3 r=reflect(d,n);float fr=pow(1.-max(dot(-d,n),0.),3.);vec3 al=mix(vec3(.20,.27,.34),vec3(.31,.39,.47),smoothstep(.36,.72,sp));
  return vec4(al*(amb*(.55+.45*n.y)*(1.+.55*night)+ccol*(1.1+.5*night)*max(dot(n,l),0.))+vec3(.34,.42,.55)*night*fr*.38+mix(hor,zen,clamp(r.y,0.,1.))*(.10+.55*fr)+ccol*pow(max(dot(r,l),0.),30.)*.55+lamp*lit(p)*.35,hit?1.:1.-max(best,0.)/1.3);}
float blow(vec3 o,vec3 d){float T=abs(whT);if(T<.13||T>.52)return 0.;float s=(whP.z-o.z)/d.z;if(s<0.)return 0.;vec3 p=o+d*s-whP;p.x+=sign(whT)*-1.2;float g=(T-.13)/.39,y=p.y-1.1,H=7.5*min(1.,g*5.5);if(y<0.||y>H*1.15)return 0.;float w=.25+y*.20+g*1.1;p.x-=g*y*.35;
  return exp(-p.x*p.x/(w*w))*smoothstep(H*1.1,H*.5,y)*smoothstep(0.,.02,g)*pow(1.-g,1.3)*(.30+1.15*fbm(vec2(p.x*1.1,y*.8-t*2.2)));}
/* the little boat at the pier. It rocks with the waves, and has a warm light in its window when it is dark */
const vec3 BP=vec3(24.6,0.,69.7);
vec3 bl(vec3 p){p-=BP+vec3(0.,.05*sin(t*1.1),0.);float a=.045*sin(t*.9+1.),b=.022*sin(t*1.3);p.xz=mat2(-.80,.60,-.60,-.80)*p.xz;p.yz=mat2(cos(a),-sin(a),sin(a),cos(a))*p.yz;p.xy=mat2(cos(b),-sin(b),sin(b),cos(b))*p.xy;return p;}
float bx(vec3 p,vec3 b){vec3 q=abs(p)-b;return length(max(q,0.))+min(max(q.x,max(q.y,q.z)),0.);}
float bd(vec3 w){vec3 p=bl(w);float u=p.x/(2.6*(.74+.26*smoothstep(-.35,.55,p.y))),sh=.62+.34*u*u+.16*max(u,0.),wi=.98*pow(max(1.-u*u*u*u,.0),.75)*smoothstep(-.75,.45,p.y)*(1.-.35*smoothstep(.2,1.,u));float h=max(max(abs(p.z)-wi,p.y-sh),max((abs(u)-1.)*2.2,-p.y-.4))*.62;
  float c=max(max(abs(p.z)-wi+.13,abs(p.x)-2.3),-(p.y-.28))*.62;h=max(h,-c);h=min(h,bx(p-vec3(.15,.95,0.),vec3(.66,.72,.52))-.03);h=min(h,bx(p-vec3(.13,1.74,0.),vec3(.80,.05,.66))-.02);h=min(h,max(length(p.xz-vec2(-.95,0.))-.045,abs(p.y-1.6)-1.15));return h;}
vec4 boat(vec3 o,vec3 d,float far){vec3 c=BP+vec3(0.,1.,0.)-o;float s=dot(c,d);if(s<0.||length(c-d*s)>3.3)return vec4(0.);float x=s-3.4,best=9.,xb=0.;bool hit=false;for(int i=0;i<44;i++){float g=bd(o+d*x),q=g/(x*.00105);if(q<best){best=q;xb=x;}if(g<.006){hit=true;break;}x+=max(g*.85,.012);if(x>s+3.4)break;}
  if(!hit&&best>1.2)return vec4(0.);if(!hit)x=xb;vec3 w=o+d*x;if(w.y<-.05||x>far+.3)return vec4(0.);float g=bd(w);vec2 e=vec2(.02,0.);vec3 n=normalize(vec3(bd(w+e.xyy)-g,bd(w+e.yxy)-g,bd(w+e.yyx)-g)),p=bl(w),al=vec3(.86,.87,.84);if(p.y<.14&&(abs(p.x)>1.95||!hit))return vec4(0.);float dark=1.-day*.9;
  float u=p.x/2.6,sh=.62+.34*u*u+.16*max(u,0.);bool cab=abs(p.x-.15)<.72&&abs(p.z)<.58&&p.y>.5&&p.y<1.66;if(cab)al=vec3(.50,.10,.07);else if(p.y>1.66&&abs(p.x-.13)<.9)al=vec3(.88,.88,.85);else if(p.y>sh+.05)al=vec3(.34,.24,.15);else if(p.y>sh-.13)al=vec3(.16,.30,.46);else if(p.y<.12)al=vec3(.48,.09,.07);if(!cab&&p.y<sh-.05&&p.y>.2&&abs(p.z)<.55&&abs(p.x)<1.6&&n.y>.5)al=vec3(.42,.30,.19);
  vec3 l=normalize(mix(moon,sun,step(.01,day)));float lk=length(w-vec3(22.1,3.4,69.6));vec3 cc=al*(amb*(.60+.40*n.y)+ccol*.95*max(dot(n,l),0.)+vec3(1.,.60,.26)*dark*1.1/(1.+lk*lk*.16)+lamp*lit(w)*.6);
  if(cab&&p.y>1.02&&p.y<1.46){bool win=abs(p.z)>.5?abs(abs(p.x-.15)-.31)<.20:abs(p.z)<.34;if(win)cc=mix(vec3(.16,.22,.27)+hor*.25,vec3(1.2,.86,.48),dark);}
  return vec4(cc,hit?1.:1.-max(best,0.)/1.2);}
/* mountain goats, when there is grass */
float sg(vec2 p,vec2 a,vec2 b,float r){vec2 q=p-a,e=b-a;return length(q-e*clamp(dot(q,e)/dot(e,e),0.,1.))-r;}
vec2 goat(vec2 q,float k){float eat=smoothstep(-.1,.5,sin(t*.21+k*2.4)),nod=eat*.05*sin(t*3.1+k);vec2 hd=mix(vec2(.47,.90),vec2(.60,.20+nod),eat),nk=vec2(.27,.64);
  float b=length((q-vec2(0.,.56))*vec2(1.,2.05))-.35;b=max(b*.6,-1.);b=min(b,sg(q,nk,hd,.075));b=min(b,sg(q,hd,hd+mix(vec2(.13,-.05),vec2(.06,-.12),eat),.052));
  float st=.03*sin(t*.5+k*3.);b=min(b,min(min(sg(q,vec2(-.25,.45),vec2(-.27+st,0.),.034),sg(q,vec2(-.16,.42),vec2(-.14,0.),.030)),min(sg(q,vec2(.19,.45),vec2(.17,0.),.032),sg(q,vec2(.27,.45),vec2(.29-st,0.),.034))));b=min(b,sg(q,vec2(-.34,.66),vec2(-.43,.74),.028));
  float h=sg(q,hd+vec2(-.01,.05),hd+mix(vec2(-.10,.21),vec2(-.14,.12),eat),.020);h=min(h,sg(q,hd+mix(vec2(-.10,.21),vec2(-.14,.12),eat),hd+mix(vec2(-.21,.24),vec2(-.24,.08),eat),.016));return vec2(b,h);}
vec4 herd(vec2 px){vec4 o=vec4(0.);for(int i=0;i<6;i++){float k=float(i);vec3 g=i==0?vec3(545.,981.,27.):i==1?vec3(596.,990.,24.):i==2?vec3(478.,974.,19.):i==3?vec3(1874.,947.,25.):i==4?vec3(1925.,961.,22.):vec3(1988.,977.,18.);
  vec2 q=(px-g.xy)/g.z;q.y=-q.y;if(k==1.||k==3.)q.x=-q.x;if(abs(q.x)>1.||q.y<-.1||q.y>1.4)continue;vec2 f=goat(q,k);float w=1.1/g.z,a=smoothstep(w,-w,f.x),h=smoothstep(w,-w,f.y);vec3 al=(k==2.||k==4.)?vec3(.34,.24,.17):vec3(.86,.83,.76);al*=.62+.55*smoothstep(.2,.8,q.y);if(k==0.&&q.x<-.02&&q.y>.3)al*=vec3(.45,.36,.30);o=mix(o,vec4(al*(amb*.75+ccol*.55),1.),a);o=mix(o,vec4(vec3(.20,.17,.14)*(amb+ccol*.4),1.),h);}return o;}
/* gulls: two bent wings and a small body, sailing in wide rings around the lighthouse */
vec2 gulls(vec2 px){float a=0.,sh=0.;for(int i=0;i<5;i++){float k=float(i),w=t*(.10+.017*k)*(k==1.||k==4.?-1.:1.)+k*1.9,dp=.5+.5*sin(w),z=mix(24.,50.,dp)*(1.-.07*k);vec2 c=vec2(1660.-90.*k,610.+38.*k)+vec2(cos(w)*(330.+75.*k),sin(w)*(62.+12.*k)+22.*sin(t*.31+k*2.));
  vec2 q=(px-c)/z;float bank=.35*sin(w+.6);q=mat2(cos(bank),-sin(bank),sin(bank),cos(bank))*q;if(abs(q.x)>1.15||abs(q.y)>1.1)continue;float g=smoothstep(-.25,.35,sin(t*.43+k*2.3)),fl=mix(.16,.16+.55*sin(t*(7.+k*.4)+k),g),x=abs(q.x),y=-(fl*1.9*x-(fl*1.1+.22)*x*x);
  float e=1.6/z,d=abs(q.y-y)-.105*(1.-x*x*.85),v=smoothstep(e,-e,max(d,x-1.)),b=smoothstep(e,-e,length(q*vec2(1./.13,1./.17))*.14-.14);v=max(v,b);a=max(a,v);sh=max(sh,v*(smoothstep(.68,.86,x)*.75+smoothstep(-.02,.12,q.y-y)*.25));}return vec2(a,sh);}
vec2 wave(vec2 p){float k=.55+.75*wind;vec2 a=texture2D(S,p*.021+vec2(.006,-.011)*t).rg-.5,b=texture2D(S,p.yx*.057+vec2(-.013,.017)*t).gr-.5,c=texture2D(S,p*.17+vec2(.03,-.041)*t).rg-.5;return(a*.16+b*.15+c*.13)*k;}
float spec(vec3 v,vec3 l,vec2 n,float s){vec3 h=normalize(l-v);vec2 q=-h.xz/max(h.y,.05)-n;return exp(-dot(q*vec2(1.25,.55),q*vec2(1.25,.55))/(s*s));}
void main(){vec2 f=gl_FragCoord.xy/res;f.y=1.-f.y;vec2 px=view.xy+f*view.zw,u=px/vec2(2560.,1600.);float x=(2.*px.x-2560.)/1600./F,y=(1600.-2.*px.y)/1600./F;const float cp=.990901,sp=.134590;
  vec3 d=normalize(vec3(x,y*cp+sp,cp-y*sp));vec3 m=texture2D(M,u).rgb;float gr=1.-m.r-m.g;vec3 c=vec3(0.);float far=900.;if(gr>.5)far=-log(max(1.-m.b,.002))/.004;
  if(pic>.5)c=texture2D(A,u).rgb;else{c=land(u)*gain;if(m.r>.002)c=mix(c,sky(d,1.),m.r);}
  if(gr>.02){float q=-log(max(1.-m.b,.002))/.004;if(gr>.5)c+=(c*.9+.03)*lamp*lit(O+d*q)*(1.5-1.1*day);}
  float fo=fog*(gr>.5?1.-exp(-far*.011):m.g>.5?0.:exp(-max(d.y,0.)*5.)*.95);
  if(m.g>.002&&d.y<-.0005){float s=-O.y/d.y;vec3 p=O+d*s;vec2 n=wave(p.xz)/(1.+s*.006);vec3 N3=normalize(vec3(-n.x,1.,-n.y)),r=reflect(d,N3);r.y=max(r.y,.004);r=normalize(r);vec3 w;
    if(pic>.5){vec2 k=u+vec2(n.x*.012,n.y*.05);if(texture2D(M,k).g<.9)k=u;w=texture2D(A,k).rgb;w*=1.+n.y*1.6;}
    else{vec2 k=u+vec2(n.x*(-d.y)*F*.625*1.6,-n.y*F*.80);vec3 q=texture2D(M,k).rgb;if(q.g<.9){k=u;q=m;}vec3 a=land(k)*gain,z=sky(r,0.);float c0=clamp(-dot(d,N3),0.,1.),fr=.10+.90*pow(1.-c0,3.2);
      vec3 deep=mix(zen*.34,hor*.20,.35)+vec3(0.,.010,.018)*day+vec3(.006,.016,.034)*night;w=mix(deep,mix(a,z,q.b),fr*.92);
      float sg=.028+.0012*min(s,80.);float clr=1.-.88*smoothstep(.25,.95,cloud);
      if(day>.01&&sun.y>-.03)w+=(glow*.7+vec3(.45,.42,.34))*spec(d,sun,n,sg)*day*clr*.72;if(night>.01)w+=vec3(.70,.78,.92)*spec(d,moon,n,sg)*night*power*clr*.95;}
    vec3 l=L-p;w+=lamp*spec(d,normalize(l),n,.050)*.55*(1.-.6*day);w+=(w*.8+.03)*lamp*lit(p)*(1.5-1.2*day);w+=lamp*beam(p,r,900.)*.10*(1.-.8*day);
    if(pic<.5){vec4 k=boat(p,r,900.);w=mix(w,k.rgb,k.a*.72);if(day<.95){vec3 v=vec3(22.1,3.4,69.6)-p;w+=vec3(1.,.62,.27)*spec(d,normalize(v),n,.060)*.42*(1.-day)*smoothstep(75.,40.,length(v));}}
    if(whT!=0.){vec4 k=whale(p,r,900.);w=mix(w,k.rgb,k.a*.5);vec3 q=wl(p);float T=abs(whT),e=exp(-pow(q.x/8.,2.)-pow(q.z/2.6,2.))*smoothstep(.06,.2,T)*(1.-smoothstep(.93,1.,T));w=mix(w,amb*.62+.05,e*smoothstep(.40,.66,fbm(q.xz*vec2(1.1,2.6)+vec2(t*.5,0.)))*.75);}
    w=mix(w,fogc,fog*(1.-exp(-s*.011)));c=mix(c,w,m.g);far=min(far,m.g>.5?s:far);}
  if(goats>.01&&gr>.0){vec4 k=herd(px);c=mix(c,k.rgb,k.a*goats);}
  if(pic<.5){vec4 k=boat(O,d,m.g>.5?900.:far);c=mix(c,k.rgb,k.a);}
  vec4 wh=whale(O,d,m.g>.5?900.:far);c=mix(c,wh.rgb,wh.a);if(whT!=0.)c=mix(c,amb*.8+.12,clamp(blow(O,d)*.8,0.,.75));
  if(starT>0.){vec2 q=mix(star.xy,star.zw,starT),e=normalize(star.zw-star.xy),v=px-q;float a=dot(v,-e),b=dot(v,vec2(-e.y,e.x));float g=a>0.?exp(-a/150.)*exp(-b*b/(1.6+5.*max(0.,1.-a/330.))):exp(-dot(v,v)/9.);g+=exp(-dot(v,v)/170.)*.75+exp(-length(v)/38.)*.16;c+=vec3(.86,.94,1.)*g*m.r*sin(3.14159*clamp(starT,0.,1.))*1.5*(1.-.9*cloud);}
  if(smoke>.01&&px.y<905.&&px.y>600.){vec2 v=(px-vec2(1774.,886.))/vec2(1.,-1.);float y=v.y,dr=(6.+46.*wind)*pow(max(y,0.)/70.,1.35)+min(y*.1,5.)*sin(y*.045-t*.7),w=5.5+y*.19;if(y>0.&&y<270.){float a=exp(-pow((v.x-dr)/w,2.))*(.50+1.3*fbm(vec2((v.x-dr)*.055,y*.030-t*.55)))*smoothstep(-1.,3.,y)*pow(1.-y/270.,1.6);c=mix(c,mix(vec3(.60,.64,.70)*(.35+.65*day),vec3(.60,.62,.68),night)*mix(1.,.9,cloud)+vec3(.14,.09,.03)*night*exp(-y/45.),clamp(a*1.5*smoke,0.,.78));}}
  if(birds>.01){vec2 g=gulls(px);c=mix(c,mix(amb*.55+ccol*.42+.06,amb*.30,g.y),g.x*birds*(1.-.8*fog));}
  c=mix(c,fogc,fo);
  c+=lamp*beam(O,d,gr>.5?far:900.)*.42*(1.-.78*day)*(1.+fog*.8+rain*.3);
  /* the lamp itself: this is where you see how your home is doing */
  vec2 q=(px-vec2(1660.,789.));float r=length(q),face=pow(abs(cos(th-atan(-33.,-88.))),26.);vec3 tint=lamp/max(max(lamp.r,lamp.g),max(lamp.b,.01));
  c=mix(c,tint*(.72+.5*dot(c,vec3(.33))),smoothstep(17.,11.,length(q*vec2(1.,.92)))*.88*burn);c+=lamp*((.34+.24*face)*exp(-r*r/1500.)+(.20+.16*face)*exp(-r/92.))*(1.-.35*day);
  /* now and then the lamp looks straight at you */
  float glare=burn*pow(max(cos(th-atan(-33.,-88.)),0.),110.)*mix(1.,.22,day);if(glare>.004){vec2 z=abs(q);float an=atan(q.y,q.x),ray=pow(abs(cos(an*3.+.35)),38.)*exp(-r/190.)+pow(abs(cos(an*4.+1.1)),60.)*exp(-r/120.)*.6;vec3 w=mix(tint,vec3(1.,.97,.90),.45);c+=glare*(w*(1.15*exp(-r*r/2600.)+.55*exp(-r/120.)+.55*ray+.50*exp(-z.y/5.)*exp(-z.x/330.))+tint*(.20*exp(-r/620.)+.035));}
  if(rain>.01){float a=0.;for(int i=0;i<3;i++){float k=1.+float(i)*.7;vec2 g=vec2(px.x+px.y*(.06+.20*wind),px.y)/vec2(19.,210.)*k;g.x+=float(i)*31.;float j=floor(g.x);g.y-=t*(3.4+h1(vec2(j,3.))*1.5)+h1(vec2(j,9.))*40.;float e=h1(vec2(j,floor(g.y))+float(i)*17.);if(e<rain*.5){vec2 b=fract(g);a+=exp(-pow((b.x-.5)*13./k,2.))*smoothstep(0.,.7,b.y)*smoothstep(1.,.9,b.y)*(.55/k);}}c+=(amb*.35+.06)*a;}
  if(snow>.01){float a=0.;for(int i=0;i<4;i++){float k=1.+float(i)*.75,z=90./k;vec2 g=vec2(px.x+sin(t*.5+float(i))*22.+t*wind*60./k,px.y-t*95./k)/z+float(i)*13.;vec2 j=floor(g),b=fract(g)-.5;float e=h1(j+5.);if(e<snow*.62){b-=vec2(h1(j)-.5,h1(j+9.)-.5)*.6;a+=exp(-dot(b,b)*900./(1.+1.5*h1(j+3.)))*(.9-.13*float(i));}}c=mix(c,amb*.6+.42,clamp(a,0.,.9));}
  c*=1.-.36*(1.-smoothstep(0.,.34,f.y))-.30*smoothstep(.72,1.,f.y);c+=(h1(gl_FragCoord.xy+fract(t)*61.)-.5)/200.;gl_FragColor=vec4(c,1.);}`;
const rad=Math.PI/180,mix=(a,b,t)=>a+(b-a)*t,mx=(a,b,t)=>a.map((v,i)=>mix(v,b[i],t)),st=(a,b,x)=>{x=Math.max(0,Math.min(1,(x-a)/(b-a)));return x*x*(3-2*x)},rgb=(r,g,b)=>[r/255,g/255,b/255];
/* where the sun is, for this place and this moment (the short formulas, good to a fraction of a degree) */
function sunAt(ms,lat,lon){const n=ms/864e5-10957.5,g=(357.529+.98560028*n)*rad,l=(280.459+.98564736*n+1.915*Math.sin(g)+.02*Math.sin(2*g))*rad,e=23.439*rad,dec=Math.asin(Math.sin(e)*Math.sin(l)),ra=Math.atan2(Math.cos(e)*Math.sin(l),Math.cos(l));
  let H=((280.46062+360.98564737*n+lon)*rad-ra)%(2*Math.PI);if(H>Math.PI)H-=2*Math.PI;if(H<-Math.PI)H+=2*Math.PI;const f=lat*rad,alt=Math.asin(Math.sin(f)*Math.sin(dec)+Math.cos(f)*Math.cos(dec)*Math.cos(H)),k=(Math.sin(-.833*rad)-Math.sin(f)*Math.sin(dec))/(Math.cos(f)*Math.cos(dec)),H0=Math.acos(Math.max(-.97,Math.min(.97,k)));
  return{alt:alt/rad,H,H0,top:90-Math.abs(lat-dec/rad)}}
const age=ms=>(((ms/864e5-10962.6)/29.530588853)%1+1)%1;            /* 0 new moon, .5 full moon */
const dir=(az,el)=>[Math.sin(az)*Math.cos(el),Math.sin(el),Math.cos(az)*Math.cos(el)];
/* the colours of the sky at some heights of the sun */
const KEY=[[-16,rgb(8,17,50),rgb(44,72,118),rgb(0,0,0),[1,0,0,0],rgb(60,76,108),rgb(20,29,52),rgb(62,78,108)],[-8,rgb(15,26,74),rgb(104,92,142),rgb(120,50,40),[.62,.38,0,0],rgb(104,92,132),rgb(36,38,76),rgb(84,82,120)],[-2,rgb(44,54,128),rgb(238,148,112),rgb(255,120,50),[0,1,0,0],rgb(246,150,128),rgb(96,70,116),rgb(170,120,130)],
  [3,rgb(62,98,172),rgb(246,194,146),rgb(255,160,80),[0,.85,.15,0],rgb(255,208,170),rgb(140,116,142),rgb(198,160,150)],[9,rgb(40,96,172),rgb(160,200,230),rgb(255,214,150),[0,0,1,0],rgb(250,251,253),rgb(146,166,192),rgb(178,196,214)]];
function scene(o){const now=o.now,u=sunAt(now,o.lat,o.lon),south=o.lat<0?-1:1,a=u.alt;let i=0;while(i<KEY.length-2&&a>KEY[i+1][0])i++;const A=KEY[i],B=KEY[i+1],k=Math.max(0,Math.min(1,(a-A[0])/(B[0]-A[0])));
  let[zen,hor,glow,W,ccol,cdark,amb]=[1,2,3,4,5,6,7].map(n=>mx(A[n],B[n],k));const day=st(-5,1.5,a),night=1-st(-13,-5,a),s=u.H/u.H0,n=Math.PI-u.H0;let v=u.H>0?(u.H-u.H0)/(2*n):(u.H+2*Math.PI-u.H0)/(2*n);v=Math.max(0,Math.min(1,v));
  const up=18+Math.max(0,u.top)*.24,el=Math.cos(Math.max(-1.25,Math.min(1.25,s))*Math.PI/2)*up-2,ph=age(now)*2*Math.PI,c=o.cloud||0,w=st(.55,1,c);
  /* an overcast sky has hardly any colour, and lets less light through */
  const L=.30*zen[0]+.5*zen[1]+.2*zen[2],lum=mix(.12,.60,day)*(1-.18*(o.rain||0)),g=[lum*.93,lum,lum*1.06];zen=mx(zen,g.map(x=>x*.86),w*.94);hor=mx(hor,g.map(x=>x*1.06),w*.90);glow=glow.map(x=>x*(1-w*.92));ccol=mx(ccol,g.map(x=>x*1.12),w);cdark=mx(cdark,g.map(x=>x*.70),w);amb=mx(amb,g.map(x=>x*.95),w);
  const ov=w*day;W=W.map((x,j)=>j===3?ov:x*(1-ov));const full=.5-.5*Math.cos(ph);
  return{up:a,W,zen,hor,glow,ccol,cdark,amb,day,night,cloud:c,gain:mix(1,.80,w*night)*mix(.66+.34*full,1,day),sun:dir(s*46*rad*south,el*rad),moon:dir((v-.5)*92*rad*south,(Math.sin(v*Math.PI)*29-1)*rad),phase:[Math.sin(ph)*south,.0,-Math.cos(ph)],power:(.35+.65*full)*(1-.85*w),fogc:mx(hor,amb,.5)}}
/* the season: from the date, and the other way round south of the equator. Frost or snow outside brings the winter early */
function season(ms,s){const m=new Date(ms).getMonth(),b=Math.floor(((m+1)%12)/3),e=(s.lat??52)<0?(b+2)%4:b;return s.now||e===2?e:(s.snow||0)>.3||(s.temp??9)<=-3?0:e}
function start(box,o){
  const cv=document.createElement("canvas");cv.setAttribute("aria-hidden","true");const gl=cv.getContext("webgl",{alpha:false,antialias:false,depth:false,powerPreference:"low-power"});if(!gl||gl.getShaderPrecisionFormat(gl.FRAGMENT_SHADER,gl.HIGH_FLOAT).precision<20)return null;
  const ri=gl.getExtension("WEBGL_debug_renderer_info"),soft=/swiftshader|llvmpipe|softpipe|basic render|software/i.test(String(ri&&gl.getParameter(ri.UNMASKED_RENDERER_WEBGL)||"")+gl.getParameter(gl.RENDERER));   /* no real graphics card: a picture that stands still, from the start */
  const mk=(k,s)=>{const x=gl.createShader(k);gl.shaderSource(x,s);gl.compileShader(x);if(!gl.getShaderParameter(x,gl.COMPILE_STATUS)&&!gl.isContextLost())throw Error(gl.getShaderInfoLog(x));return x};
  const P=gl.createProgram();gl.attachShader(P,mk(gl.VERTEX_SHADER,VERT));gl.attachShader(P,mk(gl.FRAGMENT_SHADER,FRAG));gl.linkProgram(P);if(!gl.getProgramParameter(P,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(P));gl.useProgram(P);
  gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),gl.STATIC_DRAW);const a=gl.getAttribLocation(P,"a");gl.enableVertexAttribArray(a);gl.vertexAttribPointer(a,2,gl.FLOAT,false,0,0);
  const U={},u=n=>n in U?U[n]:U[n]=gl.getUniformLocation(P,n),f=(n,...v)=>gl["uniform"+v.length+"f"](u(n),...v);["A","B","C","D","M","N","S"].forEach((n,i)=>gl.uniform1i(u(n),i));
  const held=[],tex=(unit,fill,rep)=>{gl.activeTexture(gl.TEXTURE0+unit);if(held[unit])gl.deleteTexture(held[unit]);gl.bindTexture(gl.TEXTURE_2D,held[unit]=gl.createTexture());fill();const w=rep?gl.REPEAT:gl.CLAMP_TO_EDGE;gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,w);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,w);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);if(rep)gl.generateMipmap(gl.TEXTURE_2D);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,rep?gl.LINEAR_MIPMAP_LINEAR:gl.LINEAR)};
  const bytes=(w,d)=>()=>gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,w,w,0,gl.RGBA,gl.UNSIGNED_BYTE,d);
  let sd=7;const rnd=()=>(sd=sd*16807%2147483647)/2147483647;{const d=new Uint8Array(256*256*4);for(let i=0;i<d.length;i++)d[i]=rnd()*256;tex(5,bytes(256,d),1)}
  /* the slopes of a small piece of sea that can be laid side by side */
  {const n=256,wv=[];for(let i=0;i<46;i++){const q=rnd()*6.283,k=2+Math.pow(rnd(),1.5)*26,x=Math.round(Math.cos(q)*k),y=Math.round(Math.sin(q)*k*1.3);wv.push([x,y,rnd()*6.283,1/Math.sqrt(3+k)])}const d=new Uint8Array(n*n*4),v=new Float32Array(n*n*2);let most=0;const T=new Float32Array(n);for(let i=0;i<n;i++)T[i]=i*2*Math.PI/n;
    for(const[x,y,p,h]of wv){const l=Math.hypot(x,y)||1;for(let j=0;j<n;j++)for(let i=0;i<n;i++){const c=Math.cos(x*T[i]+y*T[j]+p)*h;v[(j*n+i)*2]+=c*x/l;v[(j*n+i)*2+1]+=c*y/l}}for(const c of v)most=Math.max(most,Math.abs(c));for(let i=0;i<n*n;i++){d[i*4]=127.5+v[i*2]/most*127;d[i*4+1]=127.5+v[i*2+1]/most*127;d[i*4+3]=255}tex(6,bytes(n,d),1)}
  const PIC={map:4},has={},dot=bytes(1,new Uint8Array([0,0,0,255]));for(let i=0;i<5;i++)tex(i,dot);let bad=0;
  const at=n=>o.base+n+(o.v?"?"+o.v:""),kept={},early=n=>{if(!kept[n]){kept[n]=1;const i=new Image;i.src=at(n)}};
  /* a new picture comes in softly: the old one lies on top and fades away */
  const soft2=()=>{if(!shown||!cv.isConnected||!cur)return;try{const c=document.createElement("canvas");c.width=cv.width;c.height=cv.height;render();c.getContext("2d").drawImage(cv,0,0);c.className="on";c.style.transition="opacity 2s";box.append(c);requestAnimationFrame(()=>requestAnimationFrame(()=>c.style.opacity=0));setTimeout(()=>c.remove(),2200)}catch{}};const render=()=>gl.drawArrays(gl.TRIANGLES,0,3);
  const need=(name,unit)=>{if(has[unit]===name)return true;const k=unit+name;if(!has[k]){has[k]=1;const im=new Image;im.onload=()=>{try{if(want[unit]&&want[unit]!==name){has[k]=0;return}if(has[unit]&&name!=="map.webp")soft2();tex(unit,()=>gl.texImage2D(gl.TEXTURE_2D,0,gl.RGB,gl.RGB,gl.UNSIGNED_BYTE,im));has[unit]=name;has[k]=0;was=-1e9}catch(e){bad=1;o.fail?.(e)}};im.onerror=()=>{bad=1;o.fail?.(Error(name))};im.src=at(name)}return false},want={};
  const LT=["night","low","day","grey"];let nextAur=90+Math.random()*200,aurT=0,burn=-1;let was=-1e9,mv=0,th=2.2,last=0,scale=soft?.7:1,slow=soft?1:0,n=0,shown=0,cur=null,lampc=null,drift=[0,0],star=0,whale=0,nextStar=35+Math.random()*50,nextWhale=100+Math.random()*120,T=Math.random()*300;
  const size=()=>{const d=Math.min(devicePixelRatio||1,1.75),w=innerWidth,h=innerHeight,k=Math.min(1,Math.sqrt(2.3e6/(w*h*d*d)))*d*scale;const W=Math.max(2,Math.round(w*k)),H=Math.max(2,Math.round(h*k));if(cv.width!==W||cv.height!==H){cv.width=W;cv.height=H;gl.viewport(0,0,W,H)}};
  function draw(ms){if(mv&&!slow&&cur&&ms-was<40)return true;const s=o.state();mv=s?.moving;if(!s||bad||gl.isContextLost())return false;const live=s.moving&&!slow,gap=live?ms-was:ms-was;if(gap<(live?40:slow?180000:30000)&&cur&&s.key===last)return true;
    const dt=Math.min(.2,Math.max(0,(ms-was)/1e3))*(live?1:0);was=ms;last=s.key;T+=dt;size();
    const W=Math.min(2560,1600*innerWidth/innerHeight),H=W*innerHeight/innerWidth,x0=W<1500?Math.min(2560-W,Math.max(0,1610-W/2)):W<2560?(2560-W)/2:0,y0=(1600-H)/2;
    let q=scene({now:Date.now(),lat:52,lon:10,...s});const pic=s.pic?1:0;if(pic){const P={aurora:[rgb(6,16,44),rgb(40,150,140),rgb(50,120,118)],dusk:[rgb(48,54,140),rgb(214,140,150),rgb(150,104,112)],moon:[rgb(18,34,88),rgb(92,120,160),rgb(66,84,116)]}[s.pic]||[];q={...q,W:[1,0,0,0],zen:P[0],hor:P[1],amb:P[2],ccol:P[2],day:s.pic==="dusk"?.35:0,night:1,cloud:0,sun:dir(.9,.2),moon:dir(-.33,.43)};s.rain=s.snow=s.fog=0}
    let ok=need("map.webp",4);if(pic){want[0]=s.pic+".jpg";ok=need(s.pic+".jpg",0)&&ok}else{const se=season(s.now||Date.now(),s),S=LT.map(x=>`land-${se}-${x}.jpg`);q.se=se;if(s.all&&ok)for(let j=0;j<4;j++)early(`land-${s.all===2?j:se}-${s.all===2?"day":LT[j]}.jpg`);q.W.forEach((w,i)=>{if(w>.002){want[i]=S[i];ok=need(S[i],i)&&ok}})}if(!ok){if(!shown)return true;if(q.W.some((w,i)=>w>.002&&(!has[i]||pic!==(has[i].startsWith("land-")?0:1))))return true}
    const c=s.lamp;lampc=lampc&&live?mx(lampc,c,Math.min(1,dt*2.2)):c;th+=dt*(s.speed||.42);const wi=Math.min(1,(s.wind??4)/16);drift[0]+=dt*(.0016+.010*wi);drift[1]+=dt*.0012;
    if(live&&!star&&(nextStar-=dt)<0&&q.night>.6&&q.cloud<.75)star={t:0,x:x0+W*(.12+Math.random()*.6),y:60+Math.random()*260,d:Math.random()<.5?-1:1};if(star){star.t+=dt/1.5;if(star.t>=1){star=0;nextStar=60+Math.random()*120}}
    if(live&&!whale&&(nextWhale-=dt)<0)whale={t:.001,d:Math.random()<.5?-1:1,z:40+Math.random()*8,u:.26+Math.random()*.34};if(whale){whale.t+=dt/19;if(whale.t>=1){whale=0;nextWhale=240+Math.random()*300}}
    f("res",cv.width,cv.height);f("view",x0,y0,W,H);f("t",T);f("th",th%(2*Math.PI));f("wind",wi);f("pic",pic);f("W",...q.W);for(const k of["zen","hor","glow","sun","moon","phase","ccol","cdark","amb","fogc"])f(k,...q[k]);for(const k of["day","night","cloud","power","gain"])f(k,q[k]);/* a lighthouse is lit from sunset to sunrise, and in fog. But when something is wrong at home, it burns day and night */
    const on=pic||s.alarm||q.up<-.5||(s.fog||0)>.3||(s.snow||0)>.7?1:0;burn=burn<0||!live?on:burn+(on-burn)*Math.min(1,dt*.7);f("burn",burn);f("lamp",...lampc.map(x=>x*burn));f("smoke",pic?0:q.se===0||(s.temp??9)<8?1:q.se===2?0:q.night*.8);f("drift",...drift.map(x=>x%256));
    f("rain",s.rain||0);f("snow",s.snow||0);f("fog",s.fog||0);f("flash",live&&s.thunder&&Math.sin(T*.9)+Math.sin(T*.37+1)>1.86&&Math.random()<.6?.5:0);
    if(aurT){aurT+=dt/240;if(aurT>=1){aurT=0;nextAur=900+Math.random()*1500}}else if(live&&(nextAur-=dt)<0&&q.night>.9&&q.cloud<.6&&q.se!==2)aurT=.001;f("aur",pic?0:Math.sin(Math.PI*aurT)**.6*q.night*(1-st(.5,.9,q.cloud)));f("goats",pic||q.se===0?0:st(.3,.7,q.day)*(1-Math.min(1,(s.snow||0)*3)));f("birds",pic?(s.pic==="dusk"?1:0):st(.35,.8,q.day)*(1-Math.min(1,(s.rain||0)*1.6+(s.snow||0))));if(star){const e=star.t*1.0,X=star.x,Y=star.y;f("star",X,Y,X+star.d*820,Y+300);f("starT",Math.max(.001,e))}else f("starT",0);
    if(whale){const px=x0+W*whale.u,X=(2*px-2560)/1600/1.28*whale.z;f("whP",X,0,whale.z);f("whT",whale.d*Math.max(.001,whale.t))}else{f("whP",0,0,60);f("whT",0)}
    const b=performance.now();gl.drawArrays(gl.TRIANGLES,0,3);cur=q;
    /* a computer without a real graphics card (a virtual machine, say) gets a smaller picture, and then one that stands still */
    if(n<14&&live&&ok){gl.readPixels(0,0,1,1,gl.RGBA,gl.UNSIGNED_BYTE,new Uint8Array(4));const e=performance.now()-b;if(n>1)shown=Math.min(shown||1e9,e);if(++n===14&&shown>34||n>2&&e>220){if(scale===1&&e<=220){scale=.55;n=0;shown=1e-3}else{slow=1;scale=.8;was=-1e9}}}
    if(!cv.isConnected&&ok){box.append(cv);requestAnimationFrame(()=>cv.classList.add("on"));o.ready?.()}return true}
  cv.addEventListener("webglcontextlost",e=>{e.preventDefault();o.fail?.(Error("lost"))});
  let on=true;cv.addEventListener("webglcontextlost",()=>{on=false});(function loop(ms){if(!on)return;const w=document.hidden||o.rest?.();if(!w)try{draw(ms||0)}catch(e){on=false;o.fail?.(e)}w||slow||!mv?setTimeout(()=>requestAnimationFrame(loop),w?600:400):requestAnimationFrame(loop)})(0);
  return{star(){if(!cur||cur.night<.6||cur.cloud>.75)return false;nextStar=0;return true},aurora(){if(!cur||cur.night<.8||cur.cloud>.75)return false;aurT=.06;return true},whale(){whale={t:.001,d:Math.random()<.5?-1:1,z:41,u:innerWidth<700?.5:.40}},redraw(){was=-1e9},slow:()=>!!slow,stop(){on=false;cv.remove()},_:{set(k){if(k.T!=null)T=k.T;if(k.th!=null)th=k.th;if(k.whale)whale=k.whale;if(k.star)star=k.star;if(k.aur)aurT=k.aur;n=99;was=-1e9},shot(ms){cur=null;was=ms-1;return draw(ms)},cv}}}
return{start,scene,season,sunAt,age}})();
