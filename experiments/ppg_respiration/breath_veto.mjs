// Browser-pure ESM port of MirrXor rPPG respiration & BG/multi-ROI veto.
const {abs,cos,sin,tan,sqrt,hypot,atan2,floor,ceil,log10,PI,SQRT1_2}=Math,
F64=Float64Array,f64=n=>new F64(n),O=Object.freeze,isFin=Number.isFinite,TPI=2*PI,R2D=180/PI,T=true,F=false,N=null,
ROIS=O(["forehead","left_cheek","right_cheek"]),CUES=["riiv","riav","rsa"],RB={resp_min_bpm:6,resp_max_bpm:30},MP="multi_roi_",IS="insufficient_",FV="fusion_",
R_CFG=O({...RB,bpm_step:0.25,cardiac_min_hz:0.6,cardiac_max_hz:3.2,pos_window_s:1.6,min_pulse_snr_db:3,min_cardiac_concentration:0.22,min_valid_beats:28,max_ibi_outlier_frac:0.15,min_riiv_rms:0.0004,min_riav_cv:0.015,min_rsa_rms_ms:5,resample_hz:4,min_resp_concentration:0.22,rppg_consensus_tol_bpm:2,max_gap_s:0.25,min_duration_s:55}),
F_CFG=O({disagreement_veto_tol_bpm:2,motion_weight:0.5,rppg_weight:0.5,beat_nyquist_safety_ratio:0.48}),
B_CFG=O({...RB,bpm_step:0.25,decimate_factor:6,candidate_match_tol_bpm:1.5,noise_exclude_tol_bpm:2.5,min_bg_mean_rgb:8,max_bg_mean_rgb:250,max_frozen_frac:0.8,veto_min_snr_db:8.5,veto_min_abs_corr:0.35,standalone_veto_min_snr_db:12,standalone_veto_min_conc:0.35}),
M_CFG=O({...RB,min_roi_mean_rgb:8,max_roi_mean_rgb:250,max_frozen_frac:0.8,max_spatial_phase_spread_deg:35,min_pairwise_corr:0.55,max_spatial_gradient_ratio:0.85,max_chromatic_dispersion:0.28}),
mn=(a,b)=>b<a?b:a,mx=(a,b)=>b>a?b:a,mn3=(a,b,c)=>mn(mn(a,b),c),mx3=(a,b,c)=>mx(mx(a,b),c),mrg=(d,c)=>c?{...d,...c}:d,
mk=(bpm,quality,reasons,diagnostics={})=>({bpm,quality,reasons,diagnostics}),
evR=(usable,veto,reasons,diagnostics={})=>({usable,veto,reasons,diagnostics}),
bnd=c=>[c.resp_min_bpm/60,c.resp_max_bpm/60],
ri=x=>{if(!isFin(x))return x;const f=floor(x),d=x-f;return d>0.5?f+1:d<0.5?f:f%2?f+1:f;},
rd=(x,nd)=>{if(!isFin(x))return x;const sg=x<0?-1:1,ax=abs(x),p=10**nd,s=ax*p,f=floor(s),d=s-f;let k;if(abs(d-0.5)>1e-9)k=d>0.5?f+1:f;else{const st=ax.toFixed(nd+18),ix=st.indexOf(".")+nd+1,ch=st[ix];k=ch<"5"?f:ch>"5"?f+1:/[1-9]/.test(st.slice(ix+1))?f+1:f%2?f+1:f;}const r=sg*k/p;return r?r:0;},
r2=x=>rd(x,2),r3=x=>rd(x,3),sum=a=>{let s=0;for(let i=0;i<a.length;i++)s+=a[i];return s;},
med=a=>{const s=[...a].sort((x,y)=>x-y),n=s.length,m=n>>1;return n&1?s[m]:0.5*(s[m-1]+s[m]);},
frz=g=>{let c=0,n=g.length;for(let i=1;i<n;i++){const a=g[i-1],b=g[i];if(abs(b[0]-a[0])<1e-7&&abs(b[1]-a[1])<1e-7&&abs(b[2]-a[2])<1e-7)c++;}return c/mx(1,n-1);},
rgbM=g=>{let r=0,v=0,b=0,n=g.length;for(let i=0;i<n;i++){r+=g[i][0];v+=g[i][1];b+=g[i][2];}return[r/n,v/n,b/n];},
mean=v=>v.length?sum(v)/v.length:0,std=v=>{const n=v.length;if(n<2)return 0;const m=mean(v);let s=0;for(let i=0;i<n;i++){const d=v[i]-m;s+=d*d;}return sqrt(s/n);},
bq=(fc,fs,hp)=>{const k=tan(PI*mx(1e-4,mn(0.49*fs,fc))/fs),k2=k*k,nr=1/(1+k/SQRT1_2+k2),b0=hp?nr:k2*nr;return[b0,hp?-2*nr:2*b0,b0,2*(k2-1)*nr,(1-k/SQRT1_2+k2)*nr];},
ff=(s,[b0,b1,b2,a1,a2],pl)=>{
const n=s.length;if(n<4)return F64.from(s);
const p=mx(1,mn(pl,n-1)),m=n+2*p,pd=f64(m),fw=f64(m),o=f64(n),x0=s[0],xn=s[n-1];
for(let i=0;i<p;i++){pd[i]=2*x0-s[p-i];pd[p+n+i]=2*xn-s[n-2-i];}pd.set(s,p);
let z1=0,z2=0,i=0;for(;i<m;i++){const x=pd[i],y=b0*x+z1;z1=b1*x-a1*y+z2;z2=b2*x-a2*y;fw[i]=y;}
for(z1=z2=0,i=m-1;i>=0;i--){const x=fw[i],y=b0*x+z1;z1=b1*x-a1*y+z2;z2=b2*x-a2*y;if(i>=p&&i<p+n)o[i-p]=y;}
return o;
},
bpF=(s,fs,lo,hi)=>{const n=s.length;if(n<12||fs<=0)return f64(n);const m=mean(s),c=f64(n);for(let i=0;i<n;i++)c[i]=s[i]-m;const p=mn(n-1,mx(12,ri(3*fs))),h=ff(c,bq(lo,fs,1),p);return hi<0.48*fs?ff(h,bq(hi,fs,0),p):h;},
bpArr=(s,fs,lo,hi)=>[...bpF(s,fs,lo,hi)],
resamp=(t,v,g)=>{
const n=t.length,gl=g.length;if(!n||!gl)return Array(gl).fill(0);
const o=Array(gl),tF=t[0],tL=t[n-1];let j=0;
for(let i=0;i<gl;i++){const x=g[i];while(j+1<n&&t[j+1]<x)j++;o[i]=x<=tF?v[0]:j+1>=n||x>=tL?v[n-1]:t[j+1]-t[j]<=1e-12?v[j]:v[j]+(x-t[j])/(t[j+1]-t[j])*(v[j+1]-v[j]);}
return o;
},
goertzel=(s,fs,lo,hi,st)=>{
const n=s.length;if(n<8||fs<=0||st<=0)return[[],[]];
const m=mean(s),dn=n-1,w=f64(n),fr=[],ws=TPI/fs;
for(let i=0;i<n;i++)w[i]=(s[i]-m)*0.5*(1-cos(TPI*i/dn));
for(let k=0;;k++){const f=lo+k*st;if(!(f<=hi+1e-12))break;fr.push(f);}
const nf=fr.length,pw=Array(nf);let k=0;
for(;k+3<nf;k+=4){
const c0=2*cos(ws*fr[k]),c1=2*cos(ws*fr[k+1]),c2=2*cos(ws*fr[k+2]),c3=2*cos(ws*fr[k+3]);
let a1=0,a2=0,b1=0,b2=0,d1=0,d2=0,e1=0,e2=0;
for(let i=0;i<n;i++){const x=w[i],sa=x+c0*a1-a2,sb=x+c1*b1-b2,sd=x+c2*d1-d2,se=x+c3*e1-e2;a2=a1;a1=sa;b2=b1;b1=sb;d2=d1;d1=sd;e2=e1;e1=se;}
pw[k]=mx(0,a1*a1+a2*a2-c0*a1*a2);pw[k+1]=mx(0,b1*b1+b2*b2-c1*b1*b2);pw[k+2]=mx(0,d1*d1+d2*d2-c2*d1*d2);pw[k+3]=mx(0,e1*e1+e2*e2-c3*e1*e2);
}
for(;k<nf;k++){const c=2*cos(ws*fr[k]);let s1=0,s2=0;for(let i=0;i<n;i++){const v=w[i]+c*s1-s2;s2=s1;s1=v;}pw[k]=mx(0,s1*s1+s2*s2-c*s1*s2);}
return[fr,pw];
},
sConc=(pw,pi,hb=4)=>{const t=sum(pw);if(t<=1e-15)return 0;let b=0;for(let i=mx(0,pi-hb),hi=mn(pw.length,pi+hb+1);i<hi;i++)b+=pw[i];return b/t;},
hrSnr=(p,fs,lo=0.6,hi=3.2,st=0.01)=>{
const[fr,pw]=goertzel(p,fs,lo,hi,st),t=sum(pw);if(!pw.length||t<=1e-15)return[0,-40,0];
let pi=-1,pv=-Infinity,sp=0,np=0;
for(let i=0;i<fr.length;i++)if(fr[i]<=2.5+1e-9&&(pi<0||pw[i]>pv)){pi=i;pv=pw[i];}
if(pi<0){pi=0;for(let i=1;i<pw.length;i++)if(pw[i]>pw[pi])pi=i;}
const fH=fr[pi];for(let i=0;i<fr.length;i++)if(abs(fr[i]-fH)<=0.12||abs(fr[i]-2*fH)<=0.18)sp+=pw[i];else np+=pw[i];
return[fH*60,10*log10(mx(sp/mx(np,1e-15),1e-6)),sp/t];
},
peaks=(ts,p,fs,hr)=>{
const n=p.length;if(n<10||fs<=0)return[[],[],[]];
const ss=std(p);if(ss<1e-9)return[[],[],[]];
const et=60/mx(36,mn(180,hr>0?hr:72)),ms=mx(3,ri(fs*mx(0.3,0.58*et))),lk=mx(2,ri(fs*0.1)),mh=0.25*ss,cd=[],sel=[],pt=[],pv=[],tv=[],tr=mx(3,ri(fs*mn(0.55*et,0.65))),
pa=(a,b,c)=>{const d=a-2*b+c;if(abs(d)<=1e-12)return[0,b];const dl=mx(-0.5,mn(0.5,0.5*(a-c)/d));return[dl,b-0.25*(a-c)*dl];};
for(let i=lk;i<n-lk;i++){const v=p[i];if(v<mh)continue;let ok=1;for(let j=i-lk;j<=i+lk;j++)if(p[j]>v){ok=0;break;}if(ok)cd.push([i,v]);}
cd.sort((a,b)=>b[1]>a[1]?1:b[1]<a[1]?-1:0);
for(const[ix]of cd)if(sel.every(s=>abs(ix-s)>=ms))sel.push(ix);sel.sort((a,b)=>a-b);
for(const ix of sel){const[dl,yi]=pa(p[ix-1],p[ix],p[ix+1]);let ti=mx(0,ix-tr);for(let k=ti+1;k<=ix;k++)if(p[k]<p[ti])ti=k;pt.push(ts[ix]+dl/fs);pv.push(yi);tv.push(ti>0&&ti<n-1?pa(p[ti-1],p[ti],p[ti+1])[1]:p[ti]);}
return[pt,pv,tv];
},
ibis=pt=>{
const n=pt.length;if(n<4)return[[],[],1];
const m=n-1,md=Array(m),ib=Array(m),vt=[],vi=[];let out=0;
for(let i=1;i<n;i++){md[i-1]=0.5*(pt[i]+pt[i-1]);ib[i-1]=pt[i]-pt[i-1];}
for(let i=0;i<m;i++){const v=ib[i],lm=med(ib.slice(mx(0,i-2),mn(m,i+3)));if(v<0.3||v>1.85||abs(v-lm)>0.25*mx(lm,0.3))out++;else{vt.push(md[i]);vi.push(v);}}
return[vt,vi,out/mx(1,m)];
},
chkTs=(ts,g,minD,maxG,maxF,pfx)=>{
const n=ts.length,p=s=>pfx?`${pfx}_${s}`:s,rs=[];
if(n!==g.length||n<60)return[[p(IS+"frames")],0];
let nm=0,md=ts[1]-ts[0];
for(let i=1;i<n;i++){const d=ts[i]-ts[i-1];if(d<=0){nm=1;if(pfx)return[[p("nonmonotonic_timestamps")],0];}if(d>md)md=d;}
if(nm)rs.push("nonmonotonic_timestamps");if(maxG&&md>maxG)rs.push("timestamp_gap");
const dur=ts[n-1]-ts[0],fps=dur>0?(n-1)/dur:0;
if(dur<minD){if(pfx)return[[p("short_window")],0];rs.push("short_window");}
if(fps<12){if(pfx)return[[p("low_fps")],fps];rs.push("low_fps");}
if(!rs.length&&frz(g)>maxF)rs.push(p(pfx?"frozen":"frozen_video"));
return[rs,fps];
},
pos=(ts,g,cf=R_CFG)=>{
const c=mrg(R_CFG,cf),[rs,fps]=chkTs(ts,g,c.min_duration_s,c.max_gap_s,0.8,""),
mkC=(v,r,hr=0,snr=-40,cc=0,ps=[],pt=[],pa=[],vt=[],vi=[],of=1)=>({valid:v,reasons:r,fps,hr_bpm:hr,pulse_snr_db:snr,cardiac_concentration:cc,pulse_signal:ps,peak_times_s:pt,peak_amplitudes:pa,valid_ibi_times_s:vt,valid_ibis_s:vi,ibi_outlier_frac:of});
if(rs.length)return mkC(F,rs);
const n=g.length;if(mn3(...rgbM(g))<=1)return mkC(F,["dark_or_empty_roi"]);
const w=mx(12,ri(c.pos_window_s*fps)),st=mx(1,floor(w/4)),h=f64(n),cn=f64(n),s1=f64(w),s2=f64(w),sg=f64(w);
for(let a=0;a<n;a+=st){
const b=mn(n,a+w),l=b-a;if(l<8)break;
let mr=0,mg=0,mb=0;for(let i=a;i<b;i++){mr+=g[i][0];mg+=g[i][1];mb+=g[i][2];}
mr/=l;mg/=l;mb/=l;if(mr<=1e-6||mg<=1e-6||mb<=1e-6)continue;
for(let k=0;k<l;k++){const p=g[a+k],rn=p[0]/mr-1,gn=p[1]/mg-1,bn=p[2]/mb-1;s1[k]=gn-bn;s2[k]=gn+bn-2*rn;}
const d2=std(s2.subarray(0,l)),al=d2>1e-12?std(s1.subarray(0,l))/d2:0;let sm=0;
for(let k=0;k<l;k++){const v=s1[k]+al*s2[k];sg[k]=v;sm+=v;}sm/=l;
for(let k=0;k<l;k++){h[a+k]+=sg[k]-sm;cn[a+k]+=1;}
}
const raw=f64(n),c0=c.cardiac_min_hz,c1=c.cardiac_max_hz;for(let i=0;i<n;i++)raw[i]=cn[i]>0?h[i]/cn[i]:0;
const pls=bpF(raw,fps,c0,c1),[hr,snr,cc]=hrSnr(pls,fps,c0,c1),qc=[];
if(snr<c.min_pulse_snr_db)qc.push("low_pulse_snr");if(cc<c.min_cardiac_concentration)qc.push("low_cardiac_concentration");
const[pt,pv,tv]=peaks(ts,pls,fps,hr),[vit,vis,of]=ibis(pt);
if(vis.length<c.min_valid_beats)qc.push(IS+"valid_beats");if(of>c.max_ibi_outlier_frac)qc.push("high_ibi_outlier_rate");
return mkC(!qc.length,qc,r2(hr),r2(snr),r3(cc),[...pls],pt,pv.map((v,i)=>v-tv[i]),vit,vis,r3(of));
},
pkResp=(s,fs,c)=>{
const[lo,hi]=bnd(c),[fr,pw]=goertzel(s,fs,lo,hi,c.bpm_step/60);
if(!pw.length||sum(pw)<=1e-18)return[N,0,["flat_resp_spectrum"]];
let pi=0;for(let i=1;i<pw.length;i++)if(pw[i]>pw[pi])pi=i;
const cc=sConc(pw,pi,4);return cc<c.min_resp_concentration?[N,cc,["low_resp_spectral_concentration"]]:[r2(fr[pi]*60),r3(cc),[]];
},
riiv=(ts,g,cf=R_CFG)=>{
const c=mrg(R_CFG,cf),[rs,fps]=chkTs(ts,g,c.min_duration_s,c.max_gap_s,0.8,"");if(rs.length)return mk(N,0,rs);
const n=g.length;let sg=0;for(let i=0;i<n;i++)sg+=g[i][1];const mg=sg/n;if(mg<=1)return mk(N,0,["dark_or_empty_roi"]);
const gn=f64(n);for(let i=0;i<n;i++)gn[i]=-(g[i][1]/mg-1);
const[lo,hi]=bnd(c),bp=bpF(gn,fps,lo,hi),rms=std(bp);
if(rms<c.min_riiv_rms)return mk(N,0,[IS+"riiv_modulation"],{riiv_rms:rd(rms,6)});
const[bpm,cc,sr]=pkResp(bp,fps,c);return mk(bpm,bpm!==N?cc:0,sr,{riiv_rms:rd(rms,6),spectral_concentration:r3(cc)});
},
beatCue=(ts,g,cf,cd,R)=>{
const c=mrg(R_CFG,cf),x=cd??pos(ts,g,c),ta=R?x.valid_ibi_times_s:x.peak_times_s,va=R?x.valid_ibis_s:x.peak_amplitudes,rz=c.resample_hz,
dg={hr_bpm:x.hr_bpm,pulse_snr_db:x.pulse_snr_db,valid_beats:x.valid_ibis_s.length,...(R?{ibi_outlier_frac:x.ibi_outlier_frac}:{}),beat_nyquist_bpm:r2(0.5*x.hr_bpm)};
if(!x.valid||ta.length<c.min_valid_beats)return mk(N,0,x.reasons.length?[...x.reasons]:[IS+"valid_beats"],dg);
if(!R){const am=mean(va),cv=std(va)/mx(am,1e-12);dg.riav_cv=rd(cv,4);if(am<=1e-9||cv<c.min_riav_cv)return mk(N,0,[IS+"riav_modulation"],dg);}
const t0=ta[0],t1=ta[ta.length-1];if(t1-t0<20)return mk(N,0,["short_beat_span"],dg);
const m=ri((t1-t0)*rz)+1,gr=Array(m);for(let i=0;i<m;i++)gr[i]=t0+i/rz;
const[lo,hi]=bnd(c),bp=bpF(resamp(ta,va,gr),rz,lo,hi);
if(R){const ms=std(bp)*1000;dg.rsa_rms_ms=r2(ms);if(ms<c.min_rsa_rms_ms)return mk(N,0,["suppressed_rsa_amplitude"],dg);}
const[bpm,cc,sr]=pkResp(bp,rz,c);dg.spectral_concentration=r3(cc);return mk(bpm,bpm!==N?cc:0,sr,dg);
},
riav=(ts,g,cf=R_CFG,cd=N)=>beatCue(ts,g,cf,cd,0),rsa=(ts,g,cf=R_CFG,cd=N)=>beatCue(ts,g,cf,cd,1),
combCons=(a,b,d,cf=R_CFG,hr=N)=>{
const c=mrg(R_CFG,cf),cs=[],cb={},ar=[a,b,d];
for(let i=0;i<3;i++)if(ar[i].bpm!=N){cs.push([CUES[i],+ar[i].bpm,+ar[i].quality]);cb[CUES[i]]=+ar[i].bpm;}
const dg={valid_cues:cs.map(x=>x[0]),cue_bpms:cb,hr_bpm:hr};
if(cs.length<2){const rs=[IS+"rppg_cues"];if(!cs.length)for(const r of["low_pulse_snr","frozen_video","timestamp_gap"])if((b.reasons||[]).includes(r)||(a.reasons||[]).includes(r))rs.push(r);return mk(N,0,rs,dg);}
const tol=c.rppg_consensus_tol_bpm,bs=cs.map(x=>x[1]);
if(cs.length===3){const sp=mx3(...bs)-mn3(...bs);if(sp<=tol){dg.agreeing_cues=[...CUES];dg.spread_bpm=r2(sp);return mk(r2(mean(bs)),r3(mean(cs.map(x=>x[2]))),[],dg);}}
let best=N;for(let i=0;i<cs.length;i++)for(let j=i+1;j<cs.length;j++){const df=abs(bs[i]-bs[j]);if(df<=tol&&(!best||df<best[2]))best=[cs[i],cs[j],df];}
if(!best){dg.spread_bpm=r2(bs.reduce(mx)-bs.reduce(mn));return mk(N,0,["rppg_inter_cue_disagreement"],dg);}
dg.agreeing_cues=[best[0][0],best[1][0]];dg.spread_bpm=r2(best[2]);return mk(r2(0.5*(best[0][1]+best[1][1])),r3(0.5*(best[0][2]+best[1][2])),[],dg);
},
cons=(ts,g,cf=R_CFG)=>{const x=pos(ts,g,cf);return combCons(riiv(ts,g,cf),riav(ts,g,cf,x),rsa(ts,g,cf,x),cf,x.hr_bpm);},
fuseV=(m,r,fc=F_CFG,fb=F)=>{
const c=mrg(F_CFG,fc),mb=m?.bpm??N,rb=r?.bpm??N,hr=r?.diagnostics?.hr_bpm??N,q=x=>+(x.quality||0),
dg={motion_bpm:mb,rppg_bpm:rb,hr_bpm:hr,mode:fb?"fallback_veto":"strict_veto"};
if(mb!==N&&rb!==N){
const df=abs(+mb-+rb);dg.cross_cue_diff_bpm=r2(df);
if(hr&&+hr>0)dg.beat_nyquist_risk=Boolean(+rb>c.beat_nyquist_safety_ratio*+hr||+hr<52);
if(df>c.disagreement_veto_tol_bpm)return mk(N,0,["cross_cue_disagreement_veto"],dg);
const wm=c.motion_weight,wr=c.rppg_weight;return mk(r2((wm*+mb+wr*+rb)/(wm+wr)),r3(0.5*(q(m)+q(r))),[],dg);
}
if(fb){
if(mb!==N){dg.fallback_source="optical_motion";return mk(r2(+mb),r3(q(m)),[],dg);}
if(rb!==N){dg.fallback_source="rppg_consensus";return mk(r2(+rb),r3(q(r)),[],dg);}
}
const rs=[];if(mb===N)rs.push("motion_abstained");if(rb===N)rs.push("rppg_abstained");return mk(N,0,rs,dg);
},
pCorr=(x,y)=>{
const n=mn(x.length,y.length);if(n<4)return 0;
let sx=0,sy=0,xx=0,yy=0,xy=0;for(let i=0;i<n;i++){sx+=x[i];sy+=y[i];}
const mv=sx/n,ny=sy/n;for(let i=0;i<n;i++){const dx=x[i]-mv,dy=y[i]-ny;xx+=dx*dx;yy+=dy*dy;xy+=dx*dy;}
const d=sqrt(xx*yy);return d<=1e-18?0:mx(-1,mn(1,xy/d));
},
phasor=(s,fs,f)=>{const n=s.length;if(n<8||fs<=0)return[0,0];const m=mean(s),dn=n-1,ws=TPI*f/fs;let re=0,im=0;for(let i=0;i<n;i++){const x=(s[i]-m)*0.5*(1-cos(TPI*i/dn)),a=ws*i;re+=x*cos(a);im-=x*sin(a);}return[2*re/n,2*im/n];},
angDeg=(a,b)=>abs(((((a-b+PI)%TPI)+TPI)%TPI-PI)*R2D),
roiOk=(ts,g,loM,hiM,mf,pfx)=>{const[rs,fps]=chkTs(ts,g,55,0,mf,pfx);if(rs.length)return[rs,fps,[0,0,0]];const m=rgbM(g);if(mx3(...m)<loM||mn3(...m)<=1)return[[`${pfx}_dark`],fps,m];return mn3(...m)>hiM?[[`${pfx}_saturated`],fps,m]:[[],fps,m];},
dc=(a,d)=>{if(d<=1)return a;const o=f64(ceil(a.length/d));for(let i=0,j=0;i<a.length;i+=d,j++)o[j]=a[i];return o;},
normBpDec=(g,[mr,mg,mb],fps,lo,hi,dec,neg=0)=>{
const n=g.length,sg=neg?-1:1,r=f64(n),v=f64(n),b=f64(n);
for(let i=0;i<n;i++){const p=g[i];r[i]=sg*(p[0]/mr-1);v[i]=sg*(p[1]/mg-1);b[i]=sg*(p[2]/mb-1);}
return[r,v,b].map(x=>dc(bpF(x,fps,lo,hi),dec));
},
subF=(a,b)=>{const o=f64(a.length);for(let i=0;i<a.length;i++)o[i]=a[i]-b[i];return o;},ch5=([r,g,b])=>[r,g,b,subF(g,b),subF(g,r)],
evalBg=(ts,b,f,cb,cf=B_CFG)=>{
const c=mrg(B_CFG,cf),[brs,fps,bM]=roiOk(ts,b,c.min_bg_mean_rgb,c.max_bg_mean_rgb,c.max_frozen_frac,"bg_roi");
if(brs.length)return evR(F,F,brs,{bg_mean_rgb:bM.map(r2)});
const[frs,,fM]=roiOk(ts,f,2,254,0.95,"face_roi");if(frs.length)return evR(F,F,frs);
const[lo,hi]=bnd(c),dec=c.decimate_factor>1&&fps/c.decimate_factor>=4?c.decimate_factor:1,fsD=fps/dec,
bC=ch5(normBpDec(b,bM,fps,lo,hi,dec)),fC=ch5(normBpDec(f,fM,fps,lo,hi,dec)),cN=["r","g","b","gb","gr"],chM={};
let bc="g",bs=-40,br=0,bn=0,bp=cb,v=F,tm="none";
for(let ci=0;ci<5;ci++){
const ch=cN[ci],[f2,pw]=goertzel(bC[ci],fsD,lo,hi,c.bpm_step/60);if(!pw.length)continue;
const bpms=f2.map(x=>x*60),cI=[],nI=[];
for(let i=0;i<bpms.length;i++){const d=abs(bpms[i]-cb);if(d<=c.candidate_match_tol_bpm)cI.push(i);if(d>c.noise_exclude_tol_bpm)nI.push(i);}
if(!cI.length||!nI.length)continue;
let pi=cI[0],ns=0;for(let k=1;k<cI.length;k++)if(pw[cI[k]]>pw[pi])pi=cI[k];for(const k of nI)ns+=pw[k];
const snr=10*log10(mx(pw[pi],1e-18)/mx(ns/nI.length,1e-18)),cc=sConc(pw,pi,4),ac=abs(pCorr(bC[ci],fC[ci])),
dl=snr>=c.veto_min_snr_db&&ac>=c.veto_min_abs_corr,so=snr>=c.standalone_veto_min_snr_db&&cc>=c.standalone_veto_min_conc;
chM[ch]={snr_db:r2(snr),abs_corr:r3(ac),conc:r3(cc),peak_bpm:r2(bpms[pi])};
if(snr>bs){bs=snr;bc=ch;br=ac;bn=cc;bp=bpms[pi];}
if(dl||so){v=T;tm=dl?"dual_snr_corr":"standalone_bg_snr";}
}
return evR(T,v,v?["bg_ambient_spill_veto"]:[],{bg_mean_rgb:bM.map(r2),best_channel:bc,best_snr_db:r2(bs),best_abs_corr:r3(br),best_conc:r3(bn),best_peak_bpm:r2(bp),trigger_mode:tm,channels:chM});
},
evalMr=(ts,rm,cb,cf=M_CFG)=>{
const c=mrg(M_CFG,cf);
for(const nm of ROIS)if(!rm||!Object.hasOwn(rm,nm))return evR(F,T,[`missing_facial_roi_${nm}`]);
const[lo,hi]=bnd(c),cHz=cb/60,gD=[],zG=[],cU=[],mdg={};
for(let k=0;k<3;k++){
const nm=ROIS[k],[rs,fps,m]=roiOk(ts,rm[nm],c.min_roi_mean_rgb,c.max_roi_mean_rgb,c.max_frozen_frac,MP+nm);
if(rs.length)return evR(F,T,rs,{failed_roi:nm});
mdg[nm]=m.map(r2);
const dec=fps/6>=4?6:1,fsD=fps/dec,[r1,g1,b1]=normBpDec(rm[nm],m,fps,lo,hi,dec,1),[zr,zg,zb]=[r1,g1,b1].map(x=>phasor(x,fsD,cHz));
gD.push(g1);zG.push(zg);
const tg=atan2(zg[1],zg[0]),cr=cos(-tg),sr=sin(-tg),ur=zr[0]*cr-zr[1]*sr,ug=zg[0]*cr-zg[1]*sr,ub=zb[0]*cr-zb[1]*sr,nu=sqrt(ur*ur+ug*ug+ub*ub);
cU.push(nu<=1e-15?[0,1,0]:[ur/nu,ug/nu,ub/nu]);
}
const zm=hypot((zG[0][0]+zG[1][0]+zG[2][0])/3,(zG[0][1]+zG[1][1]+zG[2][1])/3);
let mp=0,mc=1,mg=0,md=0;
for(let i=0;i<3;i++)for(let j=i+1;j<3;j++){
const zi=zG[i],zj=zG[j],ui=cU[i],uj=cU[j],pd=angDeg(atan2(zi[1],zi[0]),atan2(zj[1],zj[0])),co=pCorr(gD[i],gD[j]),gd=hypot(zi[0]-zj[0],zi[1]-zj[1]),cd=sqrt((ui[0]-uj[0])**2+(ui[1]-uj[1])**2+(ui[2]-uj[2])**2);
if(pd>mp)mp=pd;if(co<mc)mc=co;if(gd>mg)mg=gd;if(cd>md)md=cd;
}
const gr=mg/mx(zm,1e-12),vr=[],mags={};
if(mp>c.max_spatial_phase_spread_deg)vr.push(MP+"phase_divergence");
if(mc<c.min_pairwise_corr)vr.push(MP+"low_spatial_corr");
if(gr>c.max_spatial_gradient_ratio)vr.push(MP+"specular_gradient_excess");
if(md>c.max_chromatic_dispersion)vr.push(MP+"chromatic_dispersion");
for(let k=0;k<3;k++)mags[ROIS[k]]=rd(hypot(zG[k][0],zG[k][1]),6);
return evR(T,vr.length>0,vr,{max_spatial_phase_spread_deg:r2(mp),min_pairwise_corr:r3(mc),spatial_gradient_ratio:r3(gr),max_chromatic_dispersion:r3(md),roi_green_phasor_mags:mags,roi_mean_rgb:mdg});
},
fuseL=(s,mode,bA,mA)=>{
const b=s.diagnostics||{},hB=!!bA,hM=!!mA;
if(s.bpm==N)return mk(N,0,[...(s.reasons||[])],{...b,mode,...(hB?{bg_veto_evaluated:F}:{}),...(hM?{multi_roi_evaluated:F}:{})});
const cand=+s.bpm,dg={...b,mode},rs=[];
if(hB){const[ts,bg,fc,bc]=bA,ev=evalBg(ts,bg,fc,cand,bc);dg.bg_veto_evaluated=T;dg.bg_veto=ev.diagnostics;if(ev.veto)rs.push(...ev.reasons);}
if(hM){const[ts,rm,mc]=mA,ev=evalMr(ts,rm,cand,mc);dg.multi_roi_evaluated=T;dg.multi_roi=ev.diagnostics;if(!ev.usable||ev.veto)rs.push(...ev.reasons);}
return rs.length?mk(N,0,rs,dg):mk(s.bpm,s.quality,[],dg);
},
fuseBg=(s,ts,bg,fc,bc=B_CFG)=>fuseL(s,FV+"bg_ref_veto",[ts,bg,fc,bc],N),
fuseMr=(s,ts,rm,mc=M_CFG)=>fuseL(s,FV+"multi_roi_veto",N,[ts,rm,mc]),
fuseBoth=(s,ts,bg,fc,rm,bc=B_CFG,mc=M_CFG)=>fuseL(s,FV+"bg_multi_roi_strict_veto",[ts,bg,fc,bc],[ts,rm,mc]),
evalWin=({timestampsS:t,faceRgb:f,bgRgb:b=N,roiRgbMap:r=N,motionRes:m=N,rppgConfig:rc=R_CFG,fusionConfig:fc=F_CFG,bgConfig:bc=B_CFG,multiRoiConfig:mc=M_CFG})=>{
const a=[t,f,rc],r1=riiv(...a),c=pos(...a),r2v=riav(...a,c),r3v=rsa(...a,c),cn=combCons(r1,r2v,r3v,rc,c.hr_bpm),o={rppg_riiv:r1,pos_cardiac:c,rppg_riav:r2v,rppg_rsa:r3v,rppg_consensus:cn};
if(m){const s=fuseV(m,cn,fc,F);o.fusion_strict_veto=s;o.fusion_fallback_veto=fuseV(m,cn,fc,T);if(b)o.fusion_bg_ref_veto=fuseBg(s,t,b,f,bc);if(r)o.fusion_multi_roi_veto=fuseMr(s,t,r,mc);if(b&&r)o.fusion_bg_multi_roi_strict_veto=fuseBoth(s,t,b,f,r,bc,mc);}
return o;
};
export{ROIS as FACIAL_ROI_NAMES,R_CFG as DEFAULT_RPPG_CONFIG,F_CFG as DEFAULT_FUSION_CONFIG,B_CFG as DEFAULT_BG_VETO_CONFIG,M_CFG as DEFAULT_MULTI_ROI_CONFIG,mean as meanVal,std as stdVal,bpArr as zeroPhaseBandpass,resamp as resampleLinear,goertzel as goertzelHannSpectrum,sConc as spectralConcentration,hrSnr as estimateCardiacHrAndSnr,peaks as detectSystolicPeaksAndTroughs,ibis as filterValidIbis,pos as extractPosCardiac,riiv as estimateRppgRiiv,riav as estimateRppgRiav,rsa as estimateRppgRsa,combCons as combineRppgConsensus,cons as estimateRppgConsensus,fuseV as fuseWithDisagreementVeto,evalBg as evaluateBackgroundReferenceVeto,evalMr as evaluateMultiRoiCoherence,fuseBg as fuseWithBgRefVeto,fuseMr as fuseWithMultiRoiVeto,fuseBoth as fuseWithBgMultiRoiStrictVeto,evalWin as evaluateBreathWindow};
