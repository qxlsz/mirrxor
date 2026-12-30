// Pure-JS browser-ready sustained-vowel (/a:/) vocal-load 6-scalar contract,
// fail-closed decoy gate, byte-grammar validator, and within-person normalizer.
// Zero dependencies, zero Node built-in imports, offline waveforms only.
const {abs,ceil,cos,exp,floor,log2,log10,max,min,PI,pow,round,sin,sqrt}=Math;
const F=Object.freeze,F64=Float64Array,K=Object.keys,E=Object.entries,hasOwn=Object.prototype.hasOwnProperty;

export const SCHEMA="mirrxor-voice-vowel/1",SOURCE="synthetic";
export const RATE=8000,WINDOW_S=4,N_SAMPLES=32000,MIN_COOLDOWN_S=60;
export const DESCRIPTORS=F({
  f0_median_hz:F([70,350,2,0]),cpps_db:F([2,26,0.5,1]),hnr_db:F([0,30,0.5,1]),
  jitter_local_pct:F([0,5,0.1,1]),shimmer_local_pct:F([0,15,0.2,1]),spectral_tilt_db_oct:F([-24,0,0.5,1]),
});
const DKEYS=F(K(DESCRIPTORS));
export const TASKS=F({sustained_vowel_a:DESCRIPTORS}),CLEARED=F(["sustained_vowel_a"]);
export const REJECTED=F([
  "window_length","clipped","silence","no_voicing","non_stationary",
  "pitch_unstable","not_vowel_spectrum","low_snr_or_reverb","out_of_range",
]);
export const CODES=F(["not_bytes","not_in_grammar","unknown_task","task_not_allowed","nulls_do_not_match_reasons","rate_limited"]);
export const QUALITY_FEATURES=F(["cpps_db","hnr_db","jitter_local_pct","shimmer_local_pct","spectral_tilt_db_oct"]);
export const CONSUMER_CORE_FEATURES=F(["cpps_db","hnr_db","spectral_tilt_db_oct"]);
export const POLARITY=F({cpps_db:-1,hnr_db:-1,jitter_local_pct:1,shimmer_local_pct:1,spectral_tilt_db_oct:-1});
export const SIGMA_FLOOR=F({cpps_db:0.7,hnr_db:0.9,jitter_local_pct:0.15,shimmer_local_pct:0.4,spectral_tilt_db_oct:0.7,f0_median_hz:3});
export const WITHIN_THRESHOLD=1.5;

export class ContractError extends Error {
  constructor(code) {
    if (!CODES.includes(code)) throw new Error("invalid_contract_error_code");
    super(code); this.name="ContractError"; this.code=code;
  }
}

const err=(c)=>{throw new ContractError(c);};
const isObj=(v)=>typeof v==="object"&&v!==null&&!Array.isArray(v)&&!ArrayBuffer.isView(v);
const fin=(v)=>(typeof v==="number"&&Number.isFinite(v)?v:null);
const esc=(s)=>s.replace(/[.*+?^${}()|[\]\\]/g,"\\$&");
const fmt=(v,d)=>(abs(v)<1e-12?0:v).toFixed(d);
const toks=([lo,hi,st,d])=>Array.from({length:round((hi-lo)/st)+1},(_,k)=>fmt(lo+k*st,d));
const render=(t,v,r)=>`{"schema":"${SCHEMA}","source":"${SOURCE}","task":"${t}","window_s":${WINDOW_S},"descriptors":{${K(TASKS[t]).map((n)=>`"${n}":${v[n]}`).join(",")}},"reasons":${r}}`;
const toAscii=(s)=>Uint8Array.from(s,(c)=>c.charCodeAt(0));
const lon=(a)=>a.reduce((x,y)=>(y.length>x.length?y:x));

function okSet(a) {
  if (a==null||typeof a==="string"||ArrayBuffer.isView(a)||typeof a[Symbol.iterator]!=="function") err("unknown_task");
  const s=new Set();
  for (const t of a) { if (typeof t!=="string"||!hasOwn.call(TASKS,t)) err("unknown_task"); s.add(t); }
  return s;
}

const GRAMMAR=(()=>{
  const any=(o)=>`(?:${o.map(esc).join("|")})`,forms=[];
  for (const [t,f] of E(TASKS)) {
    const ph={},nu={}; for (const n of K(f)) { ph[n]=`<${n}>`; nu[n]="null"; }
    let a=esc(render(t,ph,"[]"));
    for (const [n,sp] of E(f)) a=a.replace(esc(`<${n}>`),any(toks(sp)));
    forms.push(a,esc(render(t,nu,"<r>")).replace(esc("<r>"),any(REJECTED.map((r)=>`["${r}"]`))));
  }
  return new RegExp(`^(?:${forms.map((f)=>`(?:${f})`).join("|")})$`);
})();

export const MAX_BYTES=max(...E(TASKS).map(([t,f])=>render(t,Object.fromEntries(E(f).map(([n,sp])=>[n,lon(["null",...toks(sp)])])),lon(["[]",...REJECTED.map((r)=>`["${r}"]`)])).length));

export function exactValidPayloadCount(task="sustained_vowel_a") {
  if (typeof task!=="string"||!hasOwn.call(TASKS,task)) err("unknown_task");
  let n=1; for (const sp of Object.values(TASKS[task])) n*=toks(sp).length;
  return n+REJECTED.length;
}
export const capacityBits=(task="sustained_vowel_a")=>log2(exactValidPayloadCount(task));

export function checkPayload(data,allowed=CLEARED) {
  if (!(data instanceof Uint8Array)) err("not_bytes");
  const ok=okSet(allowed);
  if (data.length>MAX_BYTES) err("not_in_grammar");
  for (let i=0;i<data.length;i++) if (data[i]>=0x80) err("not_in_grammar");
  const text=String.fromCharCode(...data);
  if (!GRAMMAR.test(text)) err("not_in_grammar");
  const p=JSON.parse(text);
  if (!ok.has(p.task)) err("task_not_allowed");
  let nu=0; for (const k of DKEYS) if (p.descriptors[k]===null) nu++;
  const r=p.reasons;
  if (r.length===0?nu>0:r.length!==1||!REJECTED.includes(r[0])||nu!==DKEYS.length) err("nulls_do_not_match_reasons");
  return p;
}
export const check=checkPayload;

export class WindowGate {
  constructor({allowed=CLEARED,minIntervalS=MIN_COOLDOWN_S}={}) {
    this._ok=okSet(allowed); const iv=fin(minIntervalS);
    if (iv===null||iv<WINDOW_S) err("rate_limited");
    this._iv=iv; this._last=null;
  }
  get maxBitsPerSecond() { return capacityBits("sustained_vowel_a")/this._iv; }
  check(data,nowS) {
    const now=fin(nowS);
    if (now===null||(this._last!==null&&now-this._last<this._iv)) err("rate_limited");
    const p=checkPayload(data,this._ok); this._last=now; return p;
  }
}

export function exportPayload(described,task="sustained_vowel_a",allowed=CLEARED) {
  const ok=okSet(allowed);
  if (typeof task!=="string"||!hasOwn.call(TASKS,task)) err("unknown_task");
  if (!ok.has(task)) err("task_not_allowed");
  if (!Array.isArray(described)||described.length!==2) err("not_in_grammar");
  const [raw,rs]=described;
  if (!isObj(raw)||!Array.isArray(rs)||rs.some((r)=>typeof r!=="string")) err("not_in_grammar");
  const f=TASKS[task];
  for (const k of K(raw)) if (!hasOwn.call(f,k)) err("not_in_grammar");
  const nu=Object.fromEntries(K(f).map((n)=>[n,"null"]));
  if (rs.length>0) {
    if (rs.length!==1||!REJECTED.includes(rs[0])) err("not_in_grammar");
    const b=toAscii(render(task,nu,`["${rs[0]}"]`)); checkPayload(b,ok); return b;
  }
  const vals={}; let oor=false;
  for (const [n,[lo,hi,st,d]] of E(f)) {
    const v=fin(hasOwn.call(raw,n)?raw[n]:undefined),nSt=round((hi-lo)/st);
    const ix=v!==null&&v>=lo-0.5*st&&v<=hi+0.5*st?floor((v-lo)/st+0.5):-1;
    if (ix>=0&&ix<=nSt) vals[n]=fmt(lo+ix*st,d); else { oor=true; break; }
  }
  const b=toAscii(render(task,oor?nu:vals,oor?'["out_of_range"]':"[]"));
  checkPayload(b,ok); return b;
}

// --- Acoustic 6-scalar extractor & fail-closed decoy gate ---
const NFFT=512,HALF=256,FLEN=384,NFR=18,LMIN=22,LMAX=116,QN=95,QM=69,QV=71440;
const pyR=(x)=>{const f=floor(x),d=x-f;return d>0.5?f+1:d<0.5?f:abs(f%2)<0.5?f:f+1;};
const BITREV=new Int32Array(NFFT),TWC=[],TWS=[];
for (let i=0;i<NFFT;i++) { let r=0,x=i; for (let b=0;b<9;b++) { r=(r<<1)|(x&1); x>>=1; } BITREV[i]=r; }
for (let sz=2;sz<=NFFT;sz<<=1) {
  const h=sz>>1,st=(-2*PI)/sz,c=new F64(h),s=new F64(h);
  for (let k=0;k<h;k++) { c[k]=cos(st*k); s[k]=sin(st*k); }
  TWC.push(c); TWS.push(s);
}
const HANN=F64.from({length:FLEN},(_,i)=>0.5-0.5*cos((2*PI*(i+0.5))/FLEN));
const BBINS=[],BLOGF=new F64(12),_ed=F64.from({length:13},(_,i)=>150*pow(3500/150,i/12));
for (let i=0;i<12;i++) {
  const lo=max(1,floor((_ed[i]*NFFT)/RATE));
  BBINS.push([lo,max(lo+1,min(HALF,ceil((_ed[i+1]*NFFT)/RATE)))]);
  BLOGF[i]=log2(sqrt(_ed[i]*_ed[i+1]));
}
const TXM=BLOGF.reduce((a,b)=>a+b,0)/12,TXV=BLOGF.reduce((a,x)=>a+(x-TXM)**2,0);

function fftSplit(iR,iI) {
  const re=new F64(NFFT),im=new F64(NFFT);
  for (let i=0;i<NFFT;i++) { re[i]=iR[BITREV[i]]; im[i]=iI[BITREV[i]]; }
  for (let sz=2,st=0;sz<=NFFT;sz<<=1,st++) {
    const h=sz>>1,cT=TWC[st],sT=TWS[st];
    for (let s=0;s<NFFT;s+=sz) for (let k=0;k<h;k++) {
      const i1=s+k,i2=i1+h,wr=cT[k],wi=sT[k],vr=re[i2]*wr-im[i2]*wi,vi=re[i2]*wi+im[i2]*wr,r1=re[i1],m1=im[i1];
      re[i1]=r1+vr; im[i1]=m1+vi; re[i2]=r1-vr; im[i2]=m1-vi;
    }
  }
  return [re,im];
}

function twoRealFft(x,y) {
  const [re,im]=fftSplit(x,y),n=HALF+1,xr=new F64(n),xi=new F64(n),yr=new F64(n),yi=new F64(n);
  xr[0]=re[0]; yr[0]=im[0]; xr[HALF]=re[HALF]; yr[HALF]=im[HALF];
  for (let k=1;k<HALF;k++) {
    const rk=re[k],ik=im[k],rn=re[NFFT-k],in_=im[NFFT-k];
    xr[k]=0.5*(rk+rn); xi[k]=0.5*(ik-in_); yr[k]=0.5*(ik+in_); yi[k]=0.5*(rn-rk);
  }
  return [xr,xi,yr,yi];
}

const med=(v)=>{const s=F64.from(v).sort(),m=s.length>>1;return s.length&1?s[m]:0.5*(s[m-1]+s[m]);};
const pct=(v,q)=>{const s=F64.from(v).sort(),p=(s.length-1)*q,l=floor(p);return s[l]+(p-l)*(s[min(l+1,s.length-1)]-s[l]);};

function envMod(rms) {
  const n=rms.length; let m=0,mx=0;
  for (let i=0;i<n;i++) m+=rms[i];
  if ((m/=n)<=1e-9) return 1;
  for (let st=4;st<=16;st++) {
    const c=2*cos((PI*st)/50); let s1=0,s2=0;
    for (let i=0;i<n;i++) { const s0=rms[i]-m+c*s1-s2; s2=s1; s1=s0; }
    mx=max(mx,s1*s1+s2*s2-c*s1*s2);
  }
  return sqrt(mx/((m*n)**2))*2;
}

function jitShim(hp,f0) {
  const t0=RATE/f0,wL=max(16,pyR(t0)),loL=max(10,floor(0.88*t0)),hiL=max(loL+2,ceil(1.12*t0));
  if (26800-wL-hiL-2<=5200+4*wL) return [null,null];
  const seg=hp.subarray(5200,26800),nS=21600,pr=new F64(nS+1);
  for (let i=0,a=0;i<nS;i++) pr[i+1]=a+=seg[i]*seg[i];
  const mc=max(4,wL>>3),qL=min(wL,nS-mc-1);
  let bQ=0,minE=1e30,cS=0;
  for (let i=0;i<qL;i++) { const e=pr[i+mc]-pr[i]; if (e<minE) { minE=e; bQ=i; } }
  let posF=bQ;
  const lim=nS-wL-hiL-2,pers=[],amps=[],cSq=new F64(wL),rM=new F64(hiL-loL+1);
  for (let j=0;j<wL;j++) { const w=0.5-0.5*cos((2*PI*(j+0.5))/wL); cSq[j]=w*w; cS+=w*w; }
  while (pyR(posF)<lim&&pers.length<32) {
    const pos=pyR(posF),e1=pr[pos+wL]-pr[pos];
    if (e1<=1e-10) { posF+=t0; continue; }
    let bR=-2,bL=wL;
    for (let lag=loL;lag<=hiL;lag++) {
      const p2=pos+lag,e2=pr[p2+wL]-pr[p2]; let r=0;
      if (e2>1e-10) { let dot=0; for (let j=0;j<wL;j++) dot+=seg[pos+j]*seg[p2+j]; r=dot/sqrt(e1*e2); }
      rM[lag-loL]=r; if (r>bR) { bR=r; bL=lag; }
    }
    if (bR>=0.45) {
      let d=0,wE=0;
      if (bL>loL&&bL<hiL) {
        const y0=rM[bL-1-loL],y1=rM[bL-loL],y2=rM[bL+1-loL],dn=y0-2*y1+y2;
        if (abs(dn)>1e-12) d=max(-0.5,min(0.5,(0.5*(y0-y2))/dn));
      }
      pers.push(bL+d);
      for (let j=0;j<wL;j++) wE+=cSq[j]*seg[pos+j]*seg[pos+j];
      amps.push(sqrt(wE/cS)); posF+=bL+d;
    } else posF+=t0;
  }
  const n=pers.length; if (n<15) return [null,null];
  let mT=0,mA=0,dT=0,dA=0;
  for (let i=0;i<n;i++) { mT+=pers[i]; mA+=amps[i]; }
  if ((mT/=n)<=0||(mA/=n)<=1e-9) return [null,null];
  for (let i=0;i<n-1;i++) { dT+=abs(pers[i+1]-pers[i]); dA+=abs(amps[i+1]-amps[i]); }
  return [(100*(dT/(n-1)))/mT,(100*(dA/(n-1)))/mA];
}

export function describeVowel(samples,rate=RATE) {
  if (rate!==RATE||samples==null||typeof samples==="string"||typeof samples.length!=="number"||samples.length!==N_SAMPLES) return [{},["window_length"]];
  const kp=exp((-2*PI*40)/RATE),hp=new F64(N_SAMPLES);
  let pk=0,cl=0,px=0,py=0,totE=0;
  for (let i=0;i<N_SAMPLES;i++) {
    const v=samples[i];
    if (typeof v!=="number"||!Number.isFinite(v)) return [{},["out_of_range"]];
    const av=v>=0?v:-v; if (av>pk) pk=av; if (av>=0.985) cl++;
    const y=v-px+kp*py; px=v; py=y; hp[i]=y; totE+=y*y;
  }
  if (pk>=0.99||cl>160) return [{},["clipped"]];
  if (sqrt(totE/N_SAMPLES)<0.004) return [{},["silence"]];

  const env=[];
  for (let s=2000;s<=29840;s+=160) { let e=0; for (let i=s;i<s+160;i++) e+=hp[i]*hp[i]; env.push(sqrt(e/160)); }
  const p90=pct(env,0.9),mR0=med(env);
  if (p90<0.004||mR0<=1e-6) return [{},["silence"]];
  const aTh=max(0.2*p90,0.003); let aN=0,mR=0,mxR=0,vR=0;
  for (const r of env) { if (r>=aTh) aN++; mR+=r; if (r>mxR) mxR=r; }
  mR/=env.length; for (const r of env) vR+=(r-mR)**2;
  if (aN/env.length<0.85||sqrt(vR/env.length)/mR>0.28||mxR/mR0>2.6||envMod(env)>0.14) return [{},["non_stationary"]];

  const hop=27616/17,invN=1/NFFT;
  const fF0=[],fHnr=[],fV=new Uint8Array(NFR),fC=new Array(NFR),fPr=[],fTl=[];
  const avgP=new F64(HALF+1),xI=new F64(NFFT),yI=new F64(NFFT),pL=new F64(NFFT),lP=new F64(NFFT);
  const pW=new F64(HALF+1),prE=new F64(FLEN+1),rV=new F64(97); let nV=0;

  for (let fi=0;fi<NFR;fi++) {
    const pos=2000+pyR(fi*hop); let mS=0,acc=0;
    for (let i=0;i<FLEN;i++) mS+=hp[pos+i];
    mS/=FLEN;
    for (let i=0;i<FLEN;i++) { const c=hp[pos+i]-mS; xI[i]=c; yI[i]=c*HANN[i]; prE[i+1]=acc+=c*c; }
    if (acc<=1e-10) { fC[fi]=new F64(HALF); continue; }
    xI.fill(0,FLEN); yI.fill(0,FLEN);
    const [xr,xi,yr,yi]=twoRealFft(xI,yI);
    for (let k=0;k<=HALF;k++) {
      const pl=xr[k]*xr[k]+xi[k]*xi[k],pw=yr[k]*yr[k]+yi[k]*yi[k],lp=10*log10(pw+1e-12);
      pW[k]=pw; pL[k]=pl; lP[k]=lp;
      if (k>0&&k<HALF) { pL[NFFT-k]=pl; lP[NFFT-k]=lp; }
    }
    const [acfR,cIm]=fftSplit(pL,lP),cp=new F64(HALF);
    for (let q=0;q<HALF;q++) cp[q]=abs(cIm[q])*invN*8.2;
    fC[fi]=cp;
    for (let i=0;i<97;i++) { const lg=21+i,dn=sqrt(prE[FLEN-lg]*(acc-prE[lg])); rV[i]=dn>1e-12?(acfR[lg]*invN)/dn:0; }
    let cM=0,cX=-Infinity;
    for (let q=LMIN;q<=LMAX;q++) { cM+=cp[q]; if (cp[q]>cX) cX=cp[q]; }
    const cTh=cM/QN+0.45*max(1,cX-cM/QN),pks=[];
    for (let i=1;i<96;i++) if (rV[i]>=rV[i-1]&&rV[i]>=rV[i+1]) {
      const lp=21+i; if (lp>=LMIN&&lp<=LMAX) pks.push([rV[i],max(cp[lp-1],cp[lp],cp[lp+1]),lp,i]);
    }
    let bLag=null,bR=0;
    if (pks.length) {
      let topR=-Infinity; for (const p of pks) if (p[0]>topR) topR=p[0];
      if (topR>=0.45) {
        const ch=pks.find((p)=>p[0]>=0.82*topR&&p[1]>=cTh)||pks.find((p)=>p[0]>=0.9*topR);
        const ic=ch[3],y0=rV[ic-1],y1=rV[ic],y2=rV[ic+1],dn=y0-2*y1+y2;
        let d=0,ri=y1;
        if (abs(dn)>1e-12) { d=max(-0.5,min(0.5,(0.5*(y0-y2))/dn)); ri=y1-0.25*(y0-y2)*d; }
        bLag=ch[2]+d; bR=min(max(ri,0),0.9999);
      }
    }
    const f0=bLag?RATE/bLag:0,ok=Boolean(bLag&&bR>=0.45&&f0>=70&&f0<=350);
    fV[fi]=ok?1:0;
    const bDb=new F64(12); let mB=0;
    for (let b=0;b<12;b++) { const [lo,hi]=BBINS[b]; let sP=0; for (let k=lo;k<hi;k++) sP+=pW[k]; bDb[b]=10*log10(sP/(hi-lo)+1e-12); mB+=bDb[b]; }
    mB/=12; const pr=F64.from(bDb,(v)=>v-mB); fPr.push(pr);
    if (ok) {
      nV++; fF0.push(f0); fHnr.push(10*log10(bR/(1-bR)));
      let cov=0; for (let b=0;b<12;b++) cov+=(BLOGF[b]-TXM)*pr[b];
      fTl.push(cov/TXV); for (let k=0;k<=HALF;k++) avgP[k]+=pW[k];
    }
  }

  if (nV/NFR<0.75||nV<13) return [{},["no_voicing"]];
  const f0Med=med(fF0),f0St=fF0.map((f)=>12*log2(f/f0Med));
  if (pct(f0St,0.9)-pct(f0St,0.1)>2.5) return [{},["pitch_unstable"]];
  const flux=[];
  for (let i=0;i<fPr.length-1;i++) { let s=0; for (let b=0;b<12;b++) s+=(fPr[i][b]-fPr[i+1][b])**2; flux.push(sqrt(s/12)); }
  if (med(flux)>2.6) return [{},["non_stationary"]];
  for (let k=0;k<=HALF;k++) avgP[k]/=nV;

  const bHz=15.625,sR=(a,b)=>{let s=0;for(let k=a;k<=b;k++)s+=avgP[k];return s;};
  const f12E=sR(33,104),valE=sR(109,150)+1e-12;
  const f12F=f12E/(sR(6,243)+1e-12),f12V=10*log10((f12E/72+1e-12)/(valE/42+1e-12));
  const hB=new Uint8Array(HALF+1),hP=[],maxH=min(10,Math.trunc(2000/f0Med));
  for (let h=1;h<=maxH;h++) {
    const c=pyR((h*f0Med)/bHz);
    if (c>=1&&c<HALF) {
      let lp=0; for (let b=max(0,c-1);b<min(HALF+1,c+2);b++) if (avgP[b]>lp) lp=avgP[b];
      hP.push(lp); for (let b=max(0,c-2);b<min(HALF+1,c+3);b++) hB[b]=1;
    }
  }
  const sFl=pct(avgP.subarray(6,141),0.3)+1e-12;
  let stH=0,mxH=1e-12,hBE=0,iBE=0,mxI=0;
  for (const v of hP) { if (v>=4*sFl) stH++; if (v>mxH) mxH=v; }
  for (let b=max(4,pyR((0.75*f0Med)/bHz)),hi=min(HALF-1,pyR(min(1800,7*f0Med)/bHz));b<=hi;b++) {
    if (hB[b]) hBE+=avgP[b]; else { iBE+=avgP[b]; if (avgP[b]>mxI) mxI=avgP[b]; }
  }
  const tiltMed=med(fTl);
  if (f12F<0.04||f12V<3||stH<3||iBE/(hBE+iBE+1e-12)>0.35||mxI/(mxH+1e-12)>0.25||tiltMed>-2.5) return [{},["not_vowel_spectrum"]];

  const cpV=[],f0Q=RATE/f0Med,qLo=max(22,floor(0.75*f0Q)),qHi=min(116,ceil(1.25*f0Q)),smQ=new F64(QN);
  for (let fi=0;fi<NFR;fi++) {
    if (!fV[fi]) continue;
    const t0=max(0,fi-2),t1=min(NFR,fi+3),nT=t1-t0; let mC=0,cov=0,pm=-Infinity;
    for (let qi=0;qi<QN;qi++) {
      let a=0; for (let tf=t0,q=22+qi;tf<t1;tf++) a+=(fC[tf][q-1]+fC[tf][q]+fC[tf][q+1])/3;
      smQ[qi]=a/nT; mC+=smQ[qi];
    }
    mC/=QN; for (let qi=0;qi<QN;qi++) cov+=(22+qi-QM)*(smQ[qi]-mC);
    const sl=cov/QV,ic=mC-sl*QM;
    for (let q=qLo;q<=qHi;q++) pm=max(pm,smQ[q-22]-(ic+sl*q));
    cpV.push(pm);
  }
  const cppsDb=med(cpV),hnrDb=med(fHnr);
  if (hnrDb<4||cppsDb<4.5) return [{},["low_snr_or_reverb"]];
  const [jit,shim]=jitShim(hp,f0Med);
  if (jit===null||shim===null) return [{},["no_voicing"]];
  return [{f0_median_hz:f0Med,cpps_db:cppsDb,hnr_db:hnrDb,jitter_local_pct:jit,shimmer_local_pct:shim,spectral_tilt_db_oct:tiltMed},[]];
}
export const extractPayload=(samples,rate=RATE)=>exportPayload(describeVowel(samples,rate),"sustained_vowel_a");

// --- Within-person baseline-normalized vocal-load scorer ---
function normPayload(it) {
  if (it instanceof Uint8Array) return checkPayload(it);
  if (!isObj(it)||it.schema!==SCHEMA||it.source!==SOURCE||it.task!=="sustained_vowel_a"||it.window_s!==WINDOW_S||!isObj(it.descriptors)||!Array.isArray(it.reasons)) err("not_in_grammar");
  const ch=checkPayload(exportPayload([it.descriptors,it.reasons],it.task));
  for (const k of DKEYS) if (it.reasons.length===0?it.descriptors[k]!==ch.descriptors[k]:it.descriptors[k]!==null) err(it.reasons.length===0?"not_in_grammar":"nulls_do_not_match_reasons");
  return ch;
}

export function fitPersonalBaseline(validatedPayloads) {
  if (!Array.isArray(validatedPayloads)) err("not_in_grammar");
  const rows=[];
  for (const it of validatedPayloads) { const p=normPayload(it); if (p.reasons.length===0) rows.push(p.descriptors); }
  if (!rows.length) err("not_in_grammar");
  const stats={};
  for (const f of DKEYS) {
    const m=rows.reduce((a,r)=>a+r[f],0)/rows.length;
    const v=rows.length>1?rows.reduce((a,r)=>a+(r[f]-m)**2,0)/(rows.length-1):0;
    stats[f]=F({mean:m,sd:sqrt(v+SIGMA_FLOOR[f]**2)});
  }
  return F({nCal:rows.length,stats:F(stats)});
}

export function scoreVocalLoad(payloadOrBytes,baseline) {
  if (!isObj(baseline)||fin(baseline.nCal)===null||baseline.nCal<1||!isObj(baseline.stats)) err("not_in_grammar");
  for (const f of QUALITY_FEATURES) {
    const st=baseline.stats[f];
    if (!isObj(st)||fin(st.mean)===null||fin(st.sd)===null||st.sd<=0) err("not_in_grammar");
  }
  const p=normPayload(payloadOrBytes);
  if (p.reasons.length>0) return {accepted:false,reasons:p.reasons.slice(),zFull:null,zConsumerCore:null,loadedFull:null,loadedConsumerCore:null,zByFeature:null};
  const zByFeature={}; let sFull=0,sCore=0;
  for (const f of QUALITY_FEATURES) { const z=POLARITY[f]*((p.descriptors[f]-baseline.stats[f].mean)/baseline.stats[f].sd); zByFeature[f]=z; sFull+=z; }
  for (const f of CONSUMER_CORE_FEATURES) sCore+=zByFeature[f];
  const zFull=sFull/QUALITY_FEATURES.length,zConsumerCore=sCore/CONSUMER_CORE_FEATURES.length;
  return {accepted:true,reasons:[],zFull,zConsumerCore,loadedFull:zFull>=WITHIN_THRESHOLD,loadedConsumerCore:zConsumerCore>=WITHIN_THRESHOLD,zByFeature};
}
