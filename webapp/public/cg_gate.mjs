const N=2048,NH=1024,F=n=>new Float64Array(n),A=(k,m)=>Array.from({length:k},()=>F(m)),{log,max,min,abs,sqrt,ceil,floor,cos,sin,PI}=Math,l1=v=>log(v>1?v:1),isA=Array.isArray,isSeq=v=>isA(v)||ArrayBuffer.isView(v),fin=Number.isFinite,nRgb=x=>!x?null:isA(x)?(x.length===3?x:null):(x.r&&x.g&&x.b?[x.r,x.g,x.b]:null),MAD=.6744897501960817*Math.SQRT2,AWB_E=[.04,.04,.065],AWB_S=[[6,[.022,.022,.035,.035]],[10,[.02,.02,.032,.03]]],RK=['awb_step','low_light','specular_clip','spectral_tilt','monitor_glow','spatial_lighting_gradient'];
const TK='policy,cg1HardY,cg1HardG,cg1HardMin,cg1JointY,cg1JointG,cg1JointMin,cg1JointSigmaHfG,cg2ClipAbstain,cg2ForeheadDrop,cg3Tier2CRgHi,cg3Tier2CRgLo,cg3Tier2CBgHi,cg3Tier2CBgLo,cg3Tier2SigmaHfGMed,cg3Tier1CRgLo,cg3Tier1CBgLo,cg3Tier1RhoB,cg4BgCardiac,cg4Corr,cg4PeakDiffBpm,cg4KappaBg,cg4SkinCeiling,cg4CheekGlareClip,cg4CheekGlareSkin,cg5StaticLr,cg5DynLr,cg6FaceLumaFloor,cg6BgLumaMax,cg6FaceBgRatio'.split(','),CV=['calibrated',26,22,10,50,44,20,.0028,.2,.35,.85,-.1,.3,-1.1,.0055,.45,-.55,2.5,.0028,.3,3,.18,.015,.1,.0085,.25,.004,28,25,2.5],VV=['verbatim',45,40,18,null,null,null,null,.2,.35,.85,-.1,.3,-1.1,null,.45,-.55,2.5,.0035,.35,3,null,.015,null,null,.25,.004,45,25,2.5],mkTh=v=>Object.freeze(Object.fromEntries(TK.map((k,i)=>[k,v[i]])));
export const CG_THRESHOLDS_CALIBRATED=mkTh(CV),CG_THRESHOLDS_VERBATIM=mkTh(VV);
function mkHann(n){const w=F(n);if(n<2){w[0]=1;return{w,e:1};}let e=0,s=2*PI/(n-1);for(let i=0;i<n;i++){const v=.5-.5*cos(s*i);w[i]=v;e+=v*v;}return{w,e};}
const H600=mkHann(600),BR=new Uint16Array(N),STR=[],STI=[];
for(let i=0;i<N;i++){let x=i,r=0;for(let b=0;b<11;b++){r=(r<<1)|(x&1);x>>=1;}BR[i]=r;}
for(let h=4;h<N;h<<=1){const s=h<<1,tr=F(h),ti=F(h),a=-2*PI/s;for(let k=0;k<h;k++){tr[k]=cos(a*k);ti[k]=sin(a*k);}STR.push(tr);STI.push(ti);}
const[_r,_i,_ab,_m2,_sR,_sG,_sB,_z]=A(8,N),[_xr,_xi,_yr,_yi,_sxr,_sxi,_syr,_syi,_P0,_P1,_P2,_P3]=A(12,N+1);
const _st=A(3,N),_pb=F(NH),_P=[_P0,_P1,_P2,_P3],_cs=A(12,N+1),_ch=A(17,N),_sg=F(12),_hi=new Int32Array(65);let _mb=F(N+1);
function selK(a,l,r,k){while(l<r){const p=a[(l+r)>>1];let i=l-1,j=r+1;for(;;){do i++;while(a[i]<p);do j--;while(a[j]>p);if(i>=j)break;const t=a[i];a[i]=a[j];a[j]=t;}if(k<=j)r=j;else l=j+1;}return a[l];}
const med3=a=>{const x=a[0],y=a[1],z=a[2];return x<y?(y<z?y:x<z?z:x):(x<z?x:y<z?z:y);};
function med(a,n=a.length){
if(n<3)return n===1?a[0]:.5*(a[0]+a[1]);
if(_mb.length<=n)_mb=F(n+1);const m=n>>1,mb=_mb;let c=n,k=m,ok=0;
if(n>32){
let mn=a[0],mx=mn;for(let i=1;i<n;i++){const v=a[i];if(v<mn)mn=v;else if(v>mx)mx=v;}
if(mx===mn)return mn;const iv=63/(mx-mn);
if(fin(iv)&&iv>0){
const h=_hi;h.fill(0);for(let i=0;i<n;i++)h[((a[i]-mn)*iv)|0]++;
let nl=n&1?m:m-1,ac=0,l=0;while(ac+h[l]<=nl)ac+=h[l++];
let u=l,ah=ac+h[l];while(ah<=m)ah+=h[++u];
c=0;for(let i=0;i<n;i++){const v=a[i],b=((v-mn)*iv)|0;mb[c]=v;c+=+(b>=l)&+(b<=u);}
k=m-ac;ok=1;
}
}
if(!ok)for(let i=0;i<n;i++)mb[i]=a[i];
const hi=selK(mb,0,c-1,k);if(n&1)return hi;
let lo=mb[0];for(let i=1;i<k;i++)if(mb[i]>lo)lo=mb[i];return .5*(lo+hi);
}
function rfft2(x,y,w,n,s=0){
const r=_r,m=_i;let sx=0,sy=0;for(let i=0;i<n;i++){sx+=x[i];sy+=y[i];}
const mx=sx/n,my=sy/n;r.fill(0);m.fill(0);
for(let i=0;i<n;i++){const d=BR[i],wi=w[i];r[d]=(x[i]-mx)*wi;m[d]=(y[i]-my)*wi;}
for(let b=0;b<N;b+=4){
const a=r[b]+r[b+1],b0=m[b]+m[b+1],c=r[b]-r[b+1],d=m[b]-m[b+1],e=r[b+2]+r[b+3],f=m[b+2]+m[b+3],g=r[b+2]-r[b+3],h=m[b+2]-m[b+3];
r[b]=a+e;m[b]=b0+f;r[b+2]=a-e;m[b+2]=b0-f;r[b+1]=c+h;m[b+1]=d-g;r[b+3]=c-h;m[b+3]=d+g;
}
for(let q=0;q<9;q++){const h=4<<q,st=h<<1,tr=STR[q],ti=STI[q];for(let b=0;b<N;b+=st)for(let k=0;k<h;k++){const j=b+k,l=j+h,ar=r[l],ai=m[l],cr=tr[k],ci=ti[k],vr=ar*cr-ai*ci,vi=ar*ci+ai*cr,ur=r[j],ui=m[j];r[j]=ur+vr;m[j]=ui+vi;r[l]=ur-vr;m[l]=ui-vi;}}
const xr=s?_sxr:_xr,xi=s?_sxi:_xi,yr=s?_syr:_yr,yi=s?_syi:_yi;
xr[0]=r[0];xr[NH]=r[NH];xi[0]=xi[NH]=0;yr[0]=m[0];yr[NH]=m[NH];yi[0]=yi[NH]=0;
for(let k=1;k<NH;k++){const u=N-k,a=r[k],b=m[k],c=r[u],d=m[u];xr[k]=.5*(a+c);xi[k]=.5*(b-d);yr[k]=.5*(b+d);yi[k]=.5*(c-a);}
return[xr,xi,yr,yi];
}
const p2=(r,i,k)=>r[k]*r[k]+i[k]*i[k];
function pkStats(b,l,k0,df){let bi=0,bv=-1,sig=0,d=0;for(let i=0;i<l;i++)if(b[i]>bv){bv=b[i];bi=i;}if(bi>0&&bi<l-1){const x=b[bi-1]-2*b[bi]+b[bi+1];if(x<-1e-18)d=max(-.5,min(.5,.5*(b[bi-1]-b[bi+1])/x));}for(let i=max(0,bi-5),e=min(l,bi+6);i<e;i++)sig+=b[i];return[(k0+bi+d)*df*60,sig];}
function bandCP(xr,xi,yr,yi,hE,df){const k0=ceil(.7/df),k1=floor(3/df),bl=k1-k0+1,sc=2/(N*hE);let x2=0,y2=0,xy=0;for(let k=k0;k<=k1;k++){const px=p2(xr,xi,k),py=p2(yr,yi,k);x2+=px;y2+=py;xy+=xr[k]*yr[k]+xi[k]*yi[k];_pb[k-k0]=py;}const[pk,sp]=pkStats(_pb,bl,k0,df);return[sqrt(max(sc*x2,0)),sqrt(max(sc*y2,0)),x2<=1e-18||y2<=1e-18?0:min(1,abs(xy)/sqrt(x2*y2)),pk,y2>1e-18?sp/y2:0];}
export function estimateHrAndSnr(tr,ex=null,fps=30){const n=tr.length,h=n===600?H600:mkHann(n),df=fps/N,k0=ceil(.7/df),k1=floor(3/df),bl=k1-k0+1,[xr,xi,yr,yi]=rfft2(tr,ex||_z,h.w,n);let t1=0,t2=0,tot=0;for(let k=k0;k<=k1;k++){t1+=p2(xr,xi,k);if(ex)t2+=p2(yr,yi,k);}const i1=1/max(t1,1e-18),i2=1/max(t2,1e-18);for(let k=k0;k<=k1;k++){const v=ex?.5*(p2(xr,xi,k)*i1+p2(yr,yi,k)*i2):p2(xr,xi,k)*i1;_pb[k-k0]=v;tot+=v;}const[bpm,sig]=pkStats(_pb,bl,k0,df);return{bpm,snrDb:10*Math.log10(max(sig,1e-12)/max(tot-sig,1e-12))};}

export function posTrace(R,G,B,w=48){
const n=R.length,o=F(n);if(n<w)return o;
const iw=1/w,m=n-w+1,[wr,wg,wb,wc]=_P;wr[0]=wg[0]=wb[0]=wc[0]=0;
let r1=0,g1=0,b1=0,r2=0,g2=0,b2=0,rg=0,rb=0,gb=0;
for(let k=0;k<n;k++){
const r=R[k],g=G[k],b=B[k];r1+=r;g1+=g;b1+=b;r2+=r*r;g2+=g*g;b2+=b*b;rg+=r*g;rb+=r*b;gb+=g*b;
if(k>=w){const x=R[k-w],y=G[k-w],z=B[k-w];r1-=x;g1-=y;b1-=z;r2-=x*x;g2-=y*y;b2-=z*z;rg-=x*y;rb-=x*z;gb-=y*z;}
if(k>=w-1){
const j=k-w+2,mr=r1*iw,mg=g1*iw,mb=b1*iw,ir=1/max(mr,1),ig=1/max(mg,1),ib=1/max(mb,1),G2=g2*iw*ig*ig,B2=b2*iw*ib*ib,GB=gb*iw*ig*ib;
const v1=G2+B2-2*GB-(mg*ig-mb*ib)**2,v2=G2+B2+4*r2*iw*ir*ir+2*GB-4*(rg*iw*ir*ig+rb*iw*ir*ib)-(mg*ig+mb*ib-2*mr*ir)**2;
const al=(v1>0?sqrt(v1):0)/max(v2>0?sqrt(v2):0,1e-9),a=-2*al*ir,d=(1+al)*ig,c=(al-1)*ib;
wr[j]=wr[j-1]+a;wg[j]=wg[j-1]+d;wb[j]=wb[j-1]+c;wc[j]=wc[j-1]-(a*mr+d*mg+c*mb);
}
}
for(let t=0;t<n;t++){const k0=max(0,t-w+1),k1=min(m,t+1);o[t]=(R[t]*(wr[k1]-wr[k0])+G[t]*(wg[k1]-wg[k0])+B[t]*(wb[k1]-wb[k0])+wc[k1]-wc[k0])*iw;}
return o;
}
function ma44(a){const n=a.length,cs=_P[0],o=F(n);let s=0;cs[0]=0;for(let i=0;i<22;i++)cs[i+1]=(s+=a[22-i]);for(let i=0;i<n;i++)cs[23+i]=(s+=a[i]);for(let i=0;i<22;i++)cs[23+n+i]=(s+=a[n-2-i]);for(let i=0;i<n;i++)o[i]=(cs[i+44]-cs[i])/44;return o;}
export function gMinusRTrace(R,G){const n=R.length,br=ma44(R),bg=ma44(G),o=F(n);for(let i=0;i<n;i++)o[i]=(G[i]/max(bg[i],1)-1)-(R[i]/max(br[i],1)-1);return o;}

function qm(l,o,s,m){
const[a,b,c]=_st,u=max(m,3.8*_sg[o]*s),v=max(m,3.8*_sg[o+1]*s),w=max(m,3.8*_sg[o+2]*s),x=max(m,4.6*_sg[o]*s),y=max(m,4.6*_sg[o+1]*s),z=max(m,4.6*_sg[o+2]*s);
for(let i=0;i<l;i++){const p=a[i],q=b[i],r=c[i];if((p>u&&q>v&&r>w)||(p<-u&&q<-v&&r<-w)||(p>x)+(q>y)+(r>z)>1||(p<-x)+(q<-y)+(r<-z)>1)return!0;}
return!1;
}
function mad(a,n,g){const d=n-g;for(let i=0;i<d;i++)_ab[i]=a[i+g]-a[i];const m=med(_ab,d);for(let i=0;i<d;i++)_ab[i]=abs(_ab[i]-m);return med(_ab,d)/MAD;}
function rStep(p,w,iw,ml,sl,o){
const m=_m2;for(let i=0;i<ml;i++)m[i]=(p[i+w]-p[i])*iw;
if(sl<=w){for(let i=0;i<sl;i++)o[i]=m[i+w]-m[i];return;}
for(let i=0;i<sl;i++){const u=m[i],v=m[i+w],d=v-u,f=i<w?m[i+2*w]-v:i<sl-w?.5*(u-m[i-w]+m[i+2*w]-v):u-m[i-w];o[i]=d>0?max(0,d-max(f,0)):d<0?-max(0,-d-max(-f,0)):0;}
}
function awbCh(ch,n){
for(let k=0;k<12;k++){const a=ch[k],s1=mad(a,n,1),p=_cs[k];_sg[k]=max(s1,n>3?mad(a,n,2):s1,1e-4);p[0]=0;for(let t=0;t<n;t++)p[t+1]=p[t]+a[t];}
for(let q=0;q<2;q++){
const[w,ls]=AWB_S[q],iw=1/w,sc=sqrt(2/w),ml=n-w+1,sl=ml-w;if(sl<=0)continue;
for(let c=0;c<4;c++){for(let r=0;r<3;r++)rStep(_cs[c*3+r],w,iw,ml,sl,_st[r]);if(qm(sl,c*3,sc,ls[c]))return!0;}
}
const sc=sqrt(2/3),ml=n-2,m=_m2;
for(let c=0;c<3;c++){let e=0;for(let r=0;r<3;r++){const p=_cs[c*3+r];for(let i=0;i<ml;i++)m[i]=(p[i+3]-p[i])/3;e=0;for(let i=3;i<ml;i++)if(i<7||i>=n-6)_st[r][e++]=m[i]-m[i-3];}if(qm(e,c*3,sc,AWB_E[c]))return!0;}
return!1;
}
function fillLog(r,g,b,n,o,f){
const rg=_ch[o],bg=_ch[o+1],rb=f?_ch[o+2]:0,lg=f?_ch[o+3]:0,lb=f?_ch[o+4]:0;
for(let t=0;t<n;t++){const lr=l1(r[t]),g1=l1(g[t]),b1=l1(b[t]);rg[t]=lr-g1;bg[t]=b1-g1;if(f){rb[t]=lr-b1;lg[t]=g1;lb[t]=b1;}}
return[rg,bg,rb,lg,lb];
}
function chkRgb(raw,cnt,expN,tag,cF=1){
if(!isA(raw)||raw.length!==cnt)return{e:tag};const out=[];let n=expN;
for(let r=0;r<cnt;r++){const t=nRgb(raw[r]);if(!t)return{e:tag};for(let c=0;c<3;c++){const s=t[c];if(!isSeq(s))return{e:tag};const l=s.length;if(n<0)n=l;else if(l!==n)return{e:tag+'_len'};if(cF)for(let i=0;i<l;i++)if(!fin(s[i]))return{e:tag+'_nan'};}out.push(t);}
return{out,n};
}
export function detectAwbStep(rois){
const rv=chkRgb(rois,3,-1,'roi',0);if(rv.e)return!0;const n=rv.n;if(n<6)return!1;const ch=[];
for(let r=0;r<3;r++){const[a,b,c]=rv.out[r];for(let t=0;t<n;t++)if(!fin(a[t])||!fin(b[t])||!fin(c[t]))return!0;const l=fillLog(a,b,c,n,r*5,1);for(let k=0;k<4;k++)ch[k*3+r]=l[k];}
return awbCh(ch,n);
}
export function extractObservables(wd,th=CG_THRESHOLDS_CALIBRATED){
const fl=r=>({ok:!1,invalidReason:r,observables:null});if(!wd||typeof wd!=='object')return fl('no_window');
const fps=wd.fps===undefined?30:wd.fps;if(typeof fps!=='number'||!fin(fps)||fps<=0)return fl('bad_fps');
const rv=chkRgb(wd.roisMasked??wd.rois,3,-1,'roi');if(rv.e)return fl(rv.e);
const n=rv.n;if(n<48||n>N)return fl(n?'bad_len':'zero_len');
const bv=chkRgb(wd.bgPatches,2,n,'bg');if(bv.e)return fl(bv.e);
const fc=[0,0,0],wfc=wd.fClip;
if(wfc!=null){if(!isA(wfc)||wfc.length!==3)return fl('fclip');for(let r=0;r<3;r++){const v=wfc[r];if(typeof v==='number'){if(!fin(v))return fl('fclip_nan');fc[r]=v;}else if(isSeq(v)&&v.length===n){for(let t=0;t<n;t++)if(!fin(v[t]))return fl('fclip_nan');fc[r]=med(v,n);}else return fl('fclip');}}
const rois=rv.out,bg=bv.out,h=n===600?H600:mkHann(n),df=fps/N,kH0=ceil(4.5/df),kH1=floor(14.5/df),hD=(kH1-kH0+1)*h.e,kC0=ceil(.7/df),kC1=floor(3/df),mR=[],mG=[],mB=[],yR=[],mM=[],sG=[],sB=[],cR=[],cB=[],rL=[],awb=[];
for(let r=0;r<3;r++){
const[rr,gg,bb]=rois[r],mr=med(rr,n),mg=med(gg,n),mb=med(bb,n),lc=fillLog(rr,gg,bb,n,r*5,1),[xr,xi,yr,yi]=rfft2(lc[3],lc[4],h.w,n);
mR[r]=mr;mG[r]=mg;mB[r]=mb;yR[r]=.299*mr+.587*mg+.114*mb;mM[r]=min(mr,mg,mb);
let g2=0,b2=0;for(let k=kH0;k<=kH1;k++){g2+=p2(xr,xi,k);b2+=p2(yr,yi,k);}
sG[r]=sqrt(max(g2/hD,0));sB[r]=sqrt(max(b2/hD,0));rL[r]=sB[r]/max(sG[r],1e-5);cR[r]=l1(mr)-l1(mg);cB[r]=l1(mb)-l1(mg);for(let c=0;c<4;c++)awb[c*3+r]=lc[c];
}
const rhoB=med3(rL),yFace=med3(yR),cRg=med3(cR),cBg=med3(cB),tv=th===CG_THRESHOLDS_CALIBRATED?CV:th===CG_THRESHOLDS_VERBATIM?VV:TK.map(k=>th[k]),act=fc[0]>tv[9]&&fc[1]<=tv[8]&&fc[2]<=tv[8]?[1,2]:[0,1,2],ik=1/act.length,r0=_sR.subarray(0,n),g0=_sG.subarray(0,n),b0=_sB.subarray(0,n);
r0.fill(0);g0.fill(0);b0.fill(0);for(const i of act)for(let t=0;t<n;t++){r0[t]+=rois[i][0][t]*ik;g0[t]+=rois[i][1][t]*ik;b0[t]+=rois[i][2][t]*ik;}
const[sRg,sBg]=fillLog(r0,g0,b0,n,15,0),[sxr,sxi,syr,syi]=rfft2(sRg,sBg,h.w,n,1),aPos=posTrace(r0,g0,b0,fps===30?48:max(4,Math.round(1.6*fps))),pR=estimateHrAndSnr(aPos,null,fps);
let t1B=pR.bpm,t1S=pR.snrDb;if((cRg>tv[15]&&cRg<=tv[10])||cBg<tv[16]||rhoB>tv[17]){const t1=estimateHrAndSnr(aPos,gMinusRTrace(r0,g0),fps);t1B=t1.bpm;t1S=t1.snrDb;}
let eBg=0,rSB=0,fBg=0,kap=0,srR=0,srB=0,yBg=0;
for(let k=0;k<2;k++){
const[br,bgc,bb]=bg[k];for(let t=0;t<n;t++)_ab[t]=.299*br[t]+.587*bgc[t]+.114*bb[t];yBg+=.5*med(_ab,n);
const[bRg,bBg]=fillLog(br,bgc,bb,n,15,0),[bxr,bxi,byr,byi]=rfft2(bRg,bBg,h.w,n),c1=bandCP(sxr,sxi,bxr,bxi,h.e,df),c2=bandCP(syr,syi,byr,byi,h.e,df),eK=sqrt(c1[1]*c1[1]+c2[1]*c2[1]);
srR=c1[0];srB=c2[0];if(eK>eBg){eBg=eK;const w=c1[1]>=c2[1]?c1:c2;fBg=w[3];kap=w[4];}rSB=max(rSB,c1[2],c2[2]);
}
for(let t=0;t<n;t++){_ab[t]=awb[1][t]-awb[2][t];_m2[t]=awb[4][t]-awb[5][t];}
const dS=max(abs(med(_ab,n)),abs(med(_m2,n))),[dxr,dxi,dyr,dyi]=rfft2(_ab,_m2,h.w,n);let pS=0,pH=0;for(let k=kC0;k<=kC1;k++)pS+=p2(dxr,dxi,k)+p2(dyr,dyi,k);for(let k=kH0;k<=kH1;k++)pH+=p2(dxr,dxi,k)+p2(dyr,dyi,k);const pN=pH*(kC1-kC0+1)/max(1,kH1-kH0+1);
return{ok:!0,invalidReason:null,observables:{muR:mR,muG:mG,muB:mB,yRoi:yR,muMin:mM,yFace,yBg,fClip:fc,sigmaHfG:sG,sigmaHfB:sB,rhoB,cRg,cBg,eBgCardiac:eBg,rSkinBg:rSB,fPeakBgBpm:fBg,fPeakSkinBpm:pR.bpm,kappaBg:kap,eSkinCardiac:max(srR,srB),deltaCLrStatic:dS,deltaCLrDyn:sqrt(max(2/(N*h.e)*(pS-1.35*pN),0)),awbStepMasked:awbCh(awb,n),activePosBpm:pR.bpm,activePosSnr:pR.snrDb,activeTier1Bpm:t1B,activeTier1Snr:t1S}};
}
const HM=[['Exposure jump','Hold still while exposure settles.'],['Too dim','Add front light or light theme.'],['Strong glare','Tilt screen or lower brightness.'],['Colored light','Pause Night Shift or RGB lights.'],['Screen flicker','Pause video/scroll; stay static.'],['Uneven light','Use even front lighting.']];
export function buildCoachingHint(x){
const{accepted:a,reasons:R=[],uxAdvisories:u=[],adaptiveMode:m,droppedForehead:d,invalidInput:iv}=x,tags=[...new Set([...R,...u])],mk=(severity,headline,message)=>({severity,headline,message,tags});
if(iv)return mk('block','Signal unavailable','Check camera and hold still.');
if(!a){const p=HM[RK.indexOf(R[0])]||['Capture paused','Use steady light.'];return mk('block',p[0],p[1]);}
if(d)return mk('warn','Forehead glare masked','Glare excluded; tilt slightly.');
if(m==='cg3_tier1_pos_plus_gr')return mk('info','Warm light mode','Adaptive mode; pause Night Shift.');
if(u.includes('recommend_light_theme'))return mk('info','Dark room','Keep a steady light theme open.');
return mk('ok','Lighting good','Steady lighting for sensing.');
}
export function evaluateCaptureGates(wd,opt={}){
const cal=opt.policy!=='verbatim',policy=cal?'calibrated':'verbatim',base=cal?CG_THRESHOLDS_CALIBRATED:CG_THRESHOLDS_VERBATIM,T=opt.thresholds?Object.freeze({...base,...opt.thresholds}):base,v=opt.thresholds?TK.map(k=>T[k]):(cal?CV:VV),ext=extractObservables(wd,T),ok=ext.ok,o=ext.observables,iv='invalid_input',R=[],ux=[];
let hh=0,jh=0,ch=0,cg1,cg2,dfh,t1,t2,bgH,scH,cgH,cg4,sH,dH,cg5,fld,bpm=null,snrDb=0;
if(!ok)R.push(iv);else{
const{yRoi:Y,muG:G,muMin:M,sigmaHfG:S,fClip:C,cRg,cBg,yFace:yF,yBg:yB,eSkinCardiac:eS}=o;if(o.awbStepMasked)R.push(RK[0]);
for(let r=0;r<3;r++){if(Y[r]<v[1]||G[r]<v[2]||M[r]<v[3])hh++;if(cal&&(Y[r]<v[4]||G[r]<v[5]||M[r]<v[6])&&S[r]>v[7])jh++;if(C[r]>v[8])ch++;}
cg1=hh>1||(cal&&(jh>1||med3(S)>v[14]));cg2=ch>1;dfh=!cg2&&C[0]>v[9];if(cg1)R.push(RK[1]);if(cg2)R.push(RK[2]);
t2=cRg>v[10]||cRg<v[11]||cBg>v[12]||cBg<v[13];t1=!t2&&((cRg>v[15]&&cRg<=v[10])||cBg<v[16]||o.rhoB>v[17]);if(t2)R.push(RK[3]);
bgH=o.eBgCardiac>v[18]&&(o.rSkinBg>v[19]||(abs(o.fPeakBgBpm-o.fPeakSkinBpm)<=v[20]&&(!cal||o.kappaBg>=v[21])));
scH=eS>v[22];cgH=cal&&max(C[1],C[2])>v[23]&&eS>v[24];cg4=bgH||scH||cgH;if(cg4)R.push(RK[4]);
sH=o.deltaCLrStatic>v[25];dH=o.deltaCLrDyn>v[26];cg5=sH||dH;if(cg5)R.push(RK[5]);
fld=yF>=v[27]&&yB<v[28]&&yF/max(yB,1)>v[29];if(fld||cg1||cg4)ux.push('recommend_light_theme','keep_screen_static');
if(t1||(t2&&cRg>v[15]))ux.push('pause_night_shift');if(cg2||dfh)ux.push('reduce_glare');
snrDb=t1?o.activeTier1Snr:o.activePosSnr;if(!R.length)bpm=t1?o.activeTier1Bpm:o.activePosBpm;
}
const am=t1?'cg3_tier1_pos_plus_gr':'standard_pos',accepted=ok&&!R.length,df=!!dfh,g=(t,k,e)=>({pass:ok&&!t,triggered:!ok||!!t,reason:!ok?iv:t?k:null,...e});
return{policy,accepted,bpm,snrDb,reasons:R,adaptiveMode:am,droppedForehead:df,uxAdvisories:ux,invalidInput:!ok,invalidReason:ext.invalidReason,observables:o,thresholds:T,
gates:{awbStep:g(ok&&o.awbStepMasked,RK[0]),cg1:g(cg1,RK[1],{hardHits:hh,jointHits:jh}),cg2:g(cg2,RK[2],{clipHits:ch,droppedForehead:df}),cg3:g(t2,RK[3],{tier:!ok||t2?2:t1?1:0,adaptiveMode:am}),cg4:g(cg4,RK[4],{bgHit:!!bgH,skinCeilingHit:!!scH,cheekGlareHit:!!cgH}),cg5:g(cg5,RK[5],{staticHit:!!sH,dynamicHit:!!dH}),cg6:{pass:!0,active:ux.length>0,frontLitDark:!!fld,advisories:ux}},
coachingHint:buildCoachingHint({accepted,reasons:R,uxAdvisories:ux,adaptiveMode:am,droppedForehead:df,invalidInput:!ok})};
}
