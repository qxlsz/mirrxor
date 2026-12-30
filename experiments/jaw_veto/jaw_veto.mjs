// Browser-pure ESM port of veto.py (1b43878); mic-free, zero deps.
const fr=Object.freeze,sp=s=>s.split(" "),isF=Number.isFinite;
export const FPS=30,WINDOW_FRAMES=600,HALF_FRAMES=300,N_DFT=1800,POS_WIN=48,
BPM_MIN=42,BPM_MAX=180,BPM_SEARCH_LO=30,BPM_SEARCH_HI=210,KIN_BPM_LO=38,KIN_BPM_HI=184,CHEW_BPM_LO=51,CHEW_BPM_HI=138,
ROI_NAMES=fr(sp("glabella medial_forehead left_malar right_malar")),
UPPER_ROIS=fr(ROI_NAMES.slice(0,2)),CHEEK_ROIS=fr(ROI_NAMES.slice(2)),
POLICIES=fr(sp("legacy_3roi_pos always_forehead_only jaw_veto_only unguarded_forehead_fallback p0_p1_guarded"));
const KK=sp("d_jaw mar lip_strain brow_height yaw_deg pitch_deg forehead_skin_frac cheek_skin_frac"),
KS=sp("rms cardiac_rms chew_bpm chew_conc chew_prom peak_bpm peak_conc peak_prom pwr total_e med_cardiac"),
UF="upper_forehead_fallback",F4="full_4roi",VT="vetoed",HT="head_turn",FO="forehead_occluded",BF="brow_furrow_motion",HB="head_bob_aliasing",
INV={valid:false,legacy_3roi:null,full_4roi:null,upper_2roi:null,kin:null},
F=n=>new Float64Array(n),G=(k,n)=>Array.from({length:k},()=>F(n)),G3=n=>Array.from({length:n},()=>G(3,600)),
{PI,cos,sin,sqrt,abs,max,min,hypot,floor,round}=Math,
sSq=a=>{let s=0;for(let i=0;i<a.length;i++)s+=a[i]*a[i];return s},
hann=n=>{let o=F(n),c=n>1?2*PI/(n-1):0;for(let i=0;i<n;i++)o[i]=n>1?.5-.5*cos(c*i):1;return o},
H6=hann(600),H3=hann(300),H2=hann(200),H1=hann(100),H6E=sSq(H6),P3=450*sSq(H3),P2=300*sSq(H2),IG2=F(185),IG3=F(211),
C3=-.5,S3=-sqrt(3)*.5,C51=cos(.4*PI),S51=-sin(.4*PI),C52=cos(.8*PI),S52=-sin(.8*PI);
for(let k=38;k<=184;k++)IG2[k]=1/max(.5,cos(PI*k/N_DFT));
for(let k=30;k<=210;k++)IG3[k]=3/max(1.5,1+2*cos(2*PI*k/N_DFT));
// Stockham {2,3,5} FFT (N=600, N=900)
const mkF=(N,rads)=>{
let st=[],m=1;
for(let r of rads){let L=r*m,q=N/L,wr=F((r-1)*m),wi=F((r-1)*m);for(let j=1;j<r;j++)for(let k=0;k<m;k++){let a=-2*PI*j*k/L,o=(j-1)*m+k;wr[o]=cos(a);wi[o]=sin(a)}st.push({r,m,L,q,wr,wi});m=L}
return{N,st,ar:F(N),ai:F(N),br:F(N),bi:F(N)}
},
rFft=pl=>{
let A=pl.ar,B=pl.ai,C=pl.br,D=pl.bi;
for(let u=0;u<pl.st.length;u++){
let{r,m,L,q,wr:R,wi:I}=pl.st[u],qm=q*m,m2=2*m,m3=3*m,m4=4*m,q2=2*qm,q3=3*qm,q4=4*qm;
if(r===2)for(let p=0;p<q;p++)for(let k=0;k<m;k++){let j=p*m+k,o=p*L+k,a0=A[j],b0=B[j],x=A[j+qm],y=B[j+qm],a1=x*R[k]-y*I[k],b1=x*I[k]+y*R[k];C[o]=a0+a1;D[o]=b0+b1;C[o+m]=a0-a1;D[o+m]=b0-b1}
else if(r===3)for(let p=0;p<q;p++)for(let k=0;k<m;k++){let j=p*m+k,o=p*L+k,a0=A[j],b0=B[j],x=A[j+qm],y=B[j+qm],a1=x*R[k]-y*I[k],b1=x*I[k]+y*R[k],k1=m+k;x=A[j+q2];y=B[j+q2];let a2=x*R[k1]-y*I[k1],b2=x*I[k1]+y*R[k1],c1=a1+a2,d1=b1+b2,c2=a1-a2,d2=b1-b2,e1=a0+C3*c1,f1=b0+C3*d1;C[o]=a0+c1;D[o]=b0+d1;C[o+m]=e1-S3*d2;D[o+m]=f1+S3*c2;C[o+m2]=e1+S3*d2;D[o+m2]=f1-S3*c2}
else for(let p=0;p<q;p++)for(let k=0;k<m;k++){let j=p*m+k,o=p*L+k,k1=m+k,k2=m2+k,k3=m3+k,a0=A[j],b0=B[j],x=A[j+qm],y=B[j+qm],a1=x*R[k]-y*I[k],b1=x*I[k]+y*R[k];x=A[j+q2];y=B[j+q2];let a2=x*R[k1]-y*I[k1],b2=x*I[k1]+y*R[k1];x=A[j+q3];y=B[j+q3];let a3=x*R[k2]-y*I[k2],b3=x*I[k2]+y*R[k2];x=A[j+q4];y=B[j+q4];let a4=x*R[k3]-y*I[k3],b4=x*I[k3]+y*R[k3],c1=a1+a4,d1=b1+b4,c2=a2+a3,d2=b2+b3,c3=a1-a4,d3=b1-b4,c4=a2-a3,d4=b2-b3,e1=a0+C51*c1+C52*c2,f1=b0+C51*d1+C52*d2,e2=a0+C52*c1+C51*c2,f2=b0+C52*d1+C51*d2,g1=S51*c3+S52*c4,h1=S51*d3+S52*d4,g2=S52*c3-S51*c4,h2=S52*d3-S51*d4;C[o]=a0+c1+c2;D[o]=b0+d1+d2;C[o+m]=e1-h1;D[o+m]=f1+g1;C[o+m4]=e1+h1;D[o+m4]=f1-g1;C[o+m2]=e2-h2;D[o+m2]=f2+g2;C[o+m3]=e2+h2;D[o+m3]=f2-g2}
let t=A;A=C;C=t;t=B;B=D;D=t;
}
return[A,B]
},
F6=mkF(600,[2,2,2,3,5,5]),F9=mkF(900,[2,2,3,3,5,5]),
PS=G(13,601),RAW=G3(4),SMO=G3(4),R01=[RAW[0],RAW[1]],S01=[SMO[0],SMO[1]],[PB,UB,UR]=G3(3),[S6,YSM,PSM]=G(3,600),[S5,SPD]=G(2,598),S1=F(139),[PH,SUP,SC,PN]=G(4,181);
export const mapToWebappMode=m=>m===F4||m==="legacy_3roi"?"normal_3roi":m===UF?"forehead_fallback":"abstain";
const dR=(a,b,c,d)=>{let v=a&&b&&c&&d&&[a.x,a.y,b.x,b.y,c.x,c.y,d.x,d.y],w=v&&hypot(v[4]-v[6],v[5]-v[7]);return w>1e-9&&v.every(isF)?hypot(v[0]-v[2],v[1]-v[3])/w:NaN};
export const normalizeJawDistance=dR,computeMouthAspectRatio=dR;
const rms=a=>a.length?sqrt(sSq(a)/a.length):0,
qs=(a,k)=>{let l=0,r=a.length-1;while(l<r){let p=a[(l+r)>>1],i=l,j=r;while(i<=j){while(a[i]<p)i++;while(a[j]>p)j--;if(i<=j){let t=a[i];a[i]=a[j];a[j]=t;i++;j--}}if(j<k)l=i;if(k<i)r=j}return a[k]},
pB=(b,q)=>{let n=b.length;if(n<=1)return n?b[0]:0;let x=q*.01*(n-1),l=floor(x),h=min(n-1,l+1),v=qs(b,l);if(h===l)return v;let w=b[h];for(let i=h+1;i<n;i++)if(b[i]<w)w=b[i];return v*(1-(x-l))+w*(x-l)},
pct=(v,q)=>{let n=v.length,b=n===600?S6:n===598?S5:F(n);for(let i=0;i<n;i++)b[i]=v[i];return pB(b,q)},
aP=(v,o,q)=>{for(let i=0;i<600;i++)S6[i]=abs(v[i]-o);return pB(S6,q)},
det=s=>{let n=s.length,o=F(n);if(n<=1)return o;let x=.5*(n-1),y=0,v=0;for(let i=0;i<n;i++)y+=s[i];y/=n;for(let i=0;i<n;i++)v+=(i-x)*(s[i]-y);let l=v/(n*(n*n-1)/12),c=y-l*x;for(let i=0;i<n;i++)o[i]=s[i]-(c+l*i);return o},
b5=(s,o)=>{let n=s.length,e=n-1;if(n<3){for(let i=0;i<n;i++)o[i]=s[i];return}o[0]=(s[0]+2*(s[1]+s[2]))*.2;o[1]=(s[0]+2*s[1]+s[2]+s[3])*.2;for(let i=2;i<e-1;i++)o[i]=(s[i-2]+s[i-1]+s[i]+s[i+1]+s[i+2])*.2;o[e-1]=(s[e-3]+s[e-2]+2*s[e-1]+s[e])*.2;o[e]=(s[e]+2*(s[e-1]+s[e-2]))*.2},
wz=s=>{let n=s.length,o=F(n),b=n===600?S6:F(n);for(let i=0;i<n;i++)b[i]=abs(s[i]);let m=5*pB(b,50)+1e-8;for(let i=0;i<n;i++)o[i]=s[i]>m?m:s[i]<-m?-m:s[i];return o},
pF=(R,Q,B,w)=>{
let n=R.length,o=F(n);if(n<w)return o;
let[p0,p1,p2,p3,p4,p5,p6,p7,p8,c1,c2,c3,c4]=n<=600?PS:G(13,n+1),a=0,b=0,c=0,d=0,e=0,f=0,g=0,h=0,q=0,W=n-w+1,v=1/w,ag=0,ab=0,ar=0,a0=0;
for(let i=0;i<n;i++){let r=R[i],x=Q[i],y=B[i],k=i+1;p0[k]=a+=r;p1[k]=b+=x;p2[k]=c+=y;p3[k]=d+=r*r;p4[k]=e+=x*x;p5[k]=f+=y*y;p6[k]=g+=r*x;p7[k]=h+=r*y;p8[k]=q+=x*y}
for(let t=0;t<W;t++){
let u=t+w,mr=(p0[u]-p0[t])*v,mg=(p1[u]-p1[t])*v,mb=(p2[u]-p2[t])*v,ir=1/max(1,mr),ig=1/max(1,mg),ib=1/max(1,mb),
rr=(p3[u]-p3[t])*ir*ir,gg=(p4[u]-p4[t])*ig*ig,bb=(p5[u]-p5[t])*ib*ib,rg=(p6[u]-p6[t])*ir*ig,rb=(p7[u]-p7[t])*ir*ib,gb=(p8[u]-p8[t])*ig*ib,
ms=mg*ig-mb*ib,md=mg*ig+mb*ib-2*mr*ir,vs=(gg+bb-2*gb)*v-ms*ms,vd=(gg+bb+4*rr+2*gb-4*rg-4*rb)*v-md*md,al=(vs>0?sqrt(vs):0)/(vd>1e-18?sqrt(vd):1e-9),z=t+1;
c1[z]=ag+=(1+al)*ig;c2[z]=ab+=(al-1)*ib;c3[z]=ar+=-2*al*ir;c4[z]=a0-=ms+al*md;
}
for(let i=0;i<n;i++){let l=max(0,i-w+1),hi=min(W,i+1);o[i]=((c1[hi]-c1[l])*Q[i]+(c2[hi]-c2[l])*B[i]+(c3[hi]-c3[l])*R[i]+c4[hi]-c4[l])*v}
return o
},
wPos=c=>wz(pF(c[0],c[1],c[2],48)),
pool=(L,d)=>{let m=L.length,im=1/m;for(let i=0;i<600;i++){let r=0,g=0,b=0;for(let j=0;j<m;j++){r+=L[j][0][i];g+=L[j][1][i];b+=L[j][2][i]}d[0][i]=r*im;d[1][i]=g*im;d[2][i]=b*im}},
cM=L=>{let m=L.length,im=1/m,mu=F(m),best=0;for(let c=0;c<3;c++){for(let r=0;r<m;r++){let s=0,a=L[r][c];for(let i=0;i<600;i++)s+=a[i];mu[r]=s/600}let tot=0,msq=0;for(let i=0;i<600;i++){let sc=0;for(let r=0;r<m;r++){let v=L[r][c][i]-mu[r];tot+=v*v;sc+=v}msq+=(sc*im)**2}best=max(best,msq/600/max(1e-12,tot/(600*m)))}return best},
pr3=(s,o,l,h,d)=>{let mu=0,w=0;for(let i=0;i<l;i++)mu+=s[o+i];mu/=l;for(let j=0;j<l/3;j++){let k=o+j*3,v=((s[k]+s[k+1]+s[k+2])/3-mu)*h[j];d[j]=v;w+=v*v}d.fill(0,l/3);return w},
unp=(pl,ig,a,b,B,c,d,E)=>{
let[zr,zi]=rFft(pl),N=pl.N,mk=(lo,hi,y)=>{let A=F(hi+1),I=F(hi+1),P=F(hi+1);for(let k=lo;k<=hi;k++){let q=N-k,g=ig[k],r=(y?.5*(zi[k]+zi[q]):B?.5*(zr[k]+zr[q]):zr[k])*g,m=(y?.5*(zr[q]-zr[k]):B?.5*(zi[k]-zi[q]):zi[k])*g;A[k]=r;I[k]=m;P[k]=r*r+m*m}return{real:A,imag:I,power:P,totalE:y?0:E}};
return[mk(a,b,0),B?mk(c,d,1):null]
},
f6=(a,b,c=42,d=180,e=c,g=d)=>{let w=pr3(a,0,600,H2,F6.ar);if(b)pr3(b,0,600,H2,F6.ai);else F6.ai.fill(0);return unp(F6,IG3,c,d,!!b,e,g,300*w)},
nC=p=>{let d=0;for(let b=42;b<=180;b++)d+=p[b];let iv=1/max(1e-15,d),o=F(181);for(let b=42;b<=180;b++)o[b]=p[b]*iv;return o},
h6=t=>{pr3(t,0,300,H1,F6.ar);pr3(t,300,300,H1,F6.ai);let[a,b]=unp(F6,IG3,42,180,1,42,180,0);return[nC(a.power),nC(b.power)]},
f9=(a,b)=>{for(let j=0;j<300;j++){let i=j*2;F9.ar[j]=(a[i]+a[i+1])*.5*H3[j];F9.ai[j]=(b[i]+b[i+1])*.5*H3[j]}F9.ar.fill(0,300);F9.ai.fill(0,300);let[A,B]=unp(F9,IG2,38,184,1,38,184,0);return[A.power,B.power]},
pSt=(p,b,E,m)=>{let l=0,s=0;for(let k=max(38,b-4);k<=min(184,b+4);k++)l+=p[k];for(let k=max(42,b-2);k<=min(180,b+2);k++)s+=p[k];return[l/E,s*.2/m]},
kS=(d,p,P)=>{
let w=0,cE=0;for(let i=0;i<600;i++)w+=(d[i]*H6[i])**2;
let E=max(1e-15,P*(w/H6E));for(let b=42;b<=180;b++){cE+=p[b];S1[b-42]=p[b]}
let m=max(1e-15,pB(S1,50)),f=(lo,hi,rq)=>{let bb=-1,bv=-1;for(let b=lo;b<=hi;b++)if((!rq||(p[b]>=p[b-1]&&p[b]>=p[b+1]))&&p[b]>bv){bv=p[b];bb=b}return bb<0?[lo,0,0]:[bb,...pSt(p,bb,E,m)]};
return[rms(d),cE>0?sqrt(cE/P):0,...f(51,138,1),...f(42,180,0),p,E,m]
},
aH=(p,E,m,b,c,q)=>{let h=b>>1,hf=(b&1)===0?h:(h&1)===0?h:h+1;for(let t of[b,hf,2*b]){if(t<42||t>180)continue;let L=max(42,t-9),hi=min(180,t+9),v=-1;for(let j=L;j<=hi;j++)if(p[j]>v){v=p[j];L=j}let[x,y]=pSt(p,L,E,m);if(x>=c&&y>=q)return true}return false},
sG=(R,D,H,P,W)=>{
let am=rms(P),cm=cM(R),c=0,a=0,s=30,sv=-1;
for(let b=30;b<=210;b++){let v=W[b];a+=v;if(b>=42&&b<=180)c+=v;if(v>sv){sv=v;s=b}}
c=max(1e-15,c);a=max(1e-15,a);
let ob=(s<42||s>180)&&W[s]/a>=.28,m=D.length,im=1/m,rn=D.map(d=>nC(d.power)),b0=42,pk=-1,cp=0,pp=0,su=0,ms=0;
for(let b=42;b<=180;b++){
PN[b]=W[b]/c;let cr=0,ci=0,ps=0,ns=0,us=0;
for(let r=0;r<m;r++){let d=D[r];cr+=d.real[b];ci+=d.imag[b];ps+=d.power[b];ns+=rn[r][b];us+=min(H[r][0][b],H[r][1][b])}
let mr=cr*im,mi=ci*im,ph=(mr*mr+mi*mi)/max(1e-15,ps*im);
PH[b]=ph;SUP[b]=us*im;SC[b]=.5*PN[b]+.5*(ns*im)*(.4+.6*ph);if(SC[b]>pk){pk=SC[b];b0=b}
}
for(let b=42;b<=180;b++)if(abs(b-b0)>=8&&SC[b]>cp)cp=SC[b];
for(let b=max(42,b0-2);b<=min(180,b0+2);b++){pp=max(pp,PH[b]);su+=SUP[b]}
for(let b=max(42,b0-3);b<=min(180,b0+3);b++)ms+=PN[b];
return{bpm_cand:b0,amp:am,common:cm,peak_phase:pp,support:su,mass:ms,margin:pk-cp,outside_band:ob,peak_score:pk}
},
cQ=(s,u)=>{let x=u?"_upper":"";return s.amp<1e-4?"flat":s.outside_band?"outside_band":s.bpm_cand<55||s.bpm_cand>165?"edge":!u&&(s.common<.35||s.common>.96)?"spatial_correlation":s.peak_phase<(u?.45:.4)||s.support<(u?.018:.015)?"unstable"+x:s.mass<(u?.15:.14)?"weak_peak"+x:s.margin<(u?.03:.025)?"competing_peak"+x:null},
cP0=(k,b)=>{
let rs=[],ah=(p,c)=>aH(k[p+"_pwr"],k[p+"_total_e"],k[p+"_med_cardiac"],b,c,6),cr=p=>k[p+"_cardiac_rms"],ck=(p,r)=>cr(p)>=r&&k[p+"_chew_conc"]>=.25&&k[p+"_chew_prom"]>=6,hb=cr("pose")>=1&&k.pose_peak_conc>=.28&&k.pose_peak_prom>=6;
if(ck("jaw",.015)||ck("mar",.02))rs.push("active_chewing");if(hb)rs.push(HB);
if(b!==null){if((cr("jaw")>=.014&&ah("jaw",.16))||(cr("mar")>=.02&&ah("mar",.16)))rs.push("jaw_motion_aliasing");if(!hb&&cr("pose")>=.85&&(ah("pitch",.18)||ah("yaw",.18)))rs.push(HB)}
return rs
},
defm=k=>k.jaw_rms>=.018||k.mar_rms>=.025||k.lip_strain_rms>=.022||k.lip_strain_mean_abs>=.045||k.cheek_vs_forehead_ratio>=2.3||k.cheek_skin_p10<.7,
gV=k=>{if(k.yaw_p90_abs>28||k.pitch_p90_abs>25)return[HT];let g=cP0(k,null);return g.length?g:k.ang_vel_p90>22?[HT]:null},
rnd=(x,d)=>{let f=10**d,y=x*f,r=round(y);return(abs(y-(r-.5))<1e-12?(r%2===0?r:r-1):r)/f},
DS=sp("peak_phase common mass margin support"),DK=sp("jaw_rms jaw_cardiac_rms jaw_chew_conc pose_cardiac_rms pose_peak_conc brow_rms"),
diag=(s,k)=>{let o={};for(let x of DS)o[x]=rnd(s[x],4);for(let x of DK)o[x]=rnd(k[x],4);o.yaw_p90_abs=rnd(k.yaw_p90_abs,2);o.forehead_skin_p10=rnd(k.forehead_skin_p10,3);return o};
export const posTrace=(rgb,w=POS_WIN)=>{let n=rgb.length,R=F(n),Q=F(n),B=F(n);for(let i=0;i<n;i++){R[i]=rgb[i][0];Q[i]=rgb[i][1];B[i]=rgb[i][2]}return pF(R,Q,B,w)},
dft1Bpm600=(s,a=30,b=210,d=false)=>f6(d?det(s):s,0,a,b)[0],
power1Bpm300=s=>{pr3(s,0,300,H1,F6.ar);F6.ai.fill(0);return unp(F6,IG3,42,180,0,0,0,0)[0].power};
export function precomputeWindow(R,K,O={}){
if(!R||!K)return INV;
for(let r=0;r<4;r++){let s=R[ROI_NAMES[r]];if(s?.length!==600)return INV;let[a,b,c]=RAW[r];for(let i=0;i<600;i++){let p=s[i];if(!p||p.length<3||!isF(p[0])||!isF(p[1])||!isF(p[2]))return INV;a[i]=p[0];b[i]=p[1];c[i]=p[2]}b5(a,SMO[r][0]);b5(b,SMO[r][1]);b5(c,SMO[r][2])}
for(let k of KK){let s=K[k];if(s?.length!==600)return INV;for(let i=0;i<600;i++)if(!isF(s[i]))return INV}
let[p0,p1,p2,p3]=SMO.map(wPos),kn=KK.map(k=>K[k]),[jD,mD,lD,bD,yD,pD]=kn.slice(0,6).map(det),
[jP,mP]=f9(jD,mD),jS=kS(jD,jP,P3),mS=kS(mD,mP,P3),[pF0,yF]=f6(pD,yD,38,184),[bF]=f6(bD,0,38,184),
bS=kS(bD,bF.power,P2),pS=kS(pD,pF0.power,P2),yS=kS(yD,yF.power,P2),dom=pS[1]>=yS[1]?pS:yS,lA=0,ls=kn[2],bh=kn[3],yw=kn[4],pt=kn[5];
for(let i=0;i<600;i++)lA+=abs(ls[i]);b5(yw,YSM);b5(pt,PSM);
for(let i=1;i<599;i++){let dy=(YSM[i+1]-YSM[i-1])*15,dp=(PSM[i+1]-PSM[i-1])*15;SPD[i-1]=sqrt(dy*dy+dp*dp)}
let ko={lip_strain_rms:rms(lD),lip_strain_mean_abs:lA/600,brow_rms:bS[0],brow_cardiac_rms:bS[1],
brow_p95_dev:aP(bh,pct(bh,50),95),yaw_p90_abs:aP(yw,0,90),pitch_p90_abs:aP(pt,0,90),ang_vel_p90:pct(SPD,90),
forehead_skin_p10:pct(kn[6],10),cheek_skin_p10:pct(kn[7],10),cheek_vs_forehead_ratio:(rms(p2)+rms(p3))/max(2e-6,rms(p0)+rms(p1))};
for(let i=0;i<11;i++){let t=KS[i];ko["jaw_"+t]=jS[i];ko["mar_"+t]=mS[i];if(i>7){ko["pitch_"+t]=pS[i];ko["yaw_"+t]=yS[i]}}
for(let i of[1,5,6,7])ko["pose_"+KS[i]]=dom[i];
let iL=O.includeLegacy??true,q1=!!O.p01Only,uU=q1&&!gV(ko)&&defm(ko),nF=!q1||!uU,nU=!q1||uU||iL,
[d0,d1]=f6(p0,p1),h0=h6(p0),h1=h6(p1),d2,d3,h2,h3,l3=null,f4=l3,u2=l3,fp,up;
if(nF||iL){[d2,d3]=f6(p2,p3);h2=h6(p2);h3=h6(p3)}
if(nF){pool(SMO,PB);fp=wPos(PB)}
if(nU){pool(S01,UB);up=wPos(UB)}
let[fP,uP]=nF?f6(fp,nU?up:0,30,210):[0,f6(up,0,30,210)[0]];
if(nF)f4=sG(RAW,[d0,d1,d2,d3],[h0,h1,h2,h3],fp,fP.power);
if(nU)u2=sG(R01,[d0,d1],[h0,h1],up,uP.power);
if(iL){pool(R01,UR);pool([UB,SMO[2],SMO[3]],PB);let lp=wPos(PB),[fhD,lP]=f6(up,lp,42,180,30,210);l3=sG([UR,RAW[2],RAW[3]],[fhD,d2,d3],[h6(up),h2,h3],lp,lP.power)}
return{valid:true,legacy_3roi:l3,full_4roi:f4,upper_2roi:u2,kin:ko}
}
export function evaluatePrecomputed(X,P="p0_p1_guarded"){
let pi=POLICIES.indexOf(P);if(pi<0)throw new RangeError(`Unknown policy: ${P}`);
let{valid:V,kin:k,full_4roi:f,upper_2roi:u,legacy_3roi:l}=X||{},
O=(a,b,m,r,s)=>({policy:P,accepted:a,bpm:b,mode:m,webappMode:mapToWebappMode(m),reasons:r,diagnostics:s?diag(s,k):{}});
if(!V||!k||(!f&&!u)||(!pi&&!l))return O(false,null,VT,["invalid_input"]);
let v=(r,s)=>O(false,null,VT,r,s),Q=(s,t,m)=>{let q=cQ(s,t);return q?v([q],s):O(true,s.bpm_cand,m,[],s)},Z=(s,t,m)=>{let p=cP0(k,s.bpm_cand);return p.length?v(p,s):Q(s,t,m)};
if(pi<2)return Q(pi?u:l,pi,pi?UF:"legacy_3roi");
if(pi===2)return Z(f,0,F4);
if(pi===3){let d=defm(k);return Q(d?u:f,d,d?UF:F4)}
let gv=gV(k);if(gv)return v(gv,f);
let{forehead_skin_p10:fs,brow_rms:br,brow_cardiac_rms:bc}=k;
if(defm(k)){let gr=[];if(fs<.8)gr.push(FO);if(br>.015||bc>.01||k.brow_p95_dev>.04)gr.push(BF);if(k.yaw_p90_abs>25||k.pitch_p90_abs>20||k.ang_vel_p90>18)gr.push(HT);return gr.length?v(gr,u):Z(u,1,UF)}
if(fs<.7)return v([FO],f);if(br>.02||bc>.014)return v([BF],f);
return Z(f,0,F4)
}
export const evaluatePolicy=(R,K,P="p0_p1_guarded")=>evaluatePrecomputed(precomputeWindow(R,K,{includeLegacy:P==="legacy_3roi_pos",p01Only:P==="p0_p1_guarded"}),P);
