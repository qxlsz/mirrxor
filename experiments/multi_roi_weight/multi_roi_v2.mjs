/**
 * Browser-pure Multi-ROI Quality Weighting v2.1 (exact port of estimators_v2.py).
 * Zero dependencies, zero node:* imports, pure ES2022 built-ins only.
 */
export const TILE_NAMES = Object.freeze(["fh_left","fh_center","fh_right","lc_upper","lc_lower","rc_upper","rc_lower"]);
export const V2_CONSTANTS = Object.freeze({
 FS:30,N_FRAMES:600,POS_WIN:48,N_FFT_FULL:1024,N_FFT_HALF:512,BPM_MIN:42,BPM_MAX:180,
 BPM_EDGE_LO:45,BPM_EDGE_HI:175,SNR_DB_GATE:-2.5,HALF_AGREE_GATE:0.12,MAX_TILE_WEIGHT:0.35,
 LOO_SNR_DB_GATE:-4.5,LOO_TILE_MASS_MIN:0.14,LOO_MIN_SUPPORT_TILES:2,RMS_MAX:0.01,
 VOTE_FRAC:0.3,VOTE_YES_NOISE_MULT:1.3,VOTE_MAX_NOISE_FRAC:0.55,SPILLOVER_RATIO:2.5,
 SPILLOVER_SIG_FRAC:0.3,SPILLOVER_SNR_DB:0,HALF_AMP_RATIO_MIN:0.25,RIVAL_RATIO_MIN:1.8,
 LOCAL_ANNULUS_RATIO_MIN:12.5,STEADY_AUTOCORR_LONG_MIN:0.32,STEADY_HALF_BPM_TOL:6,
 STEADY_HALF_RIVAL_MIN:1.25,STEADY_HALF_RIVAL_GEOM_MIN:1.5,RAMP_HALF_DIFF_MAX:24,
 RAMP_MEAN_TOL:5.5,RAMP_MID_TOL:6,RAMP_HALF_RIVAL_MIN:2.2,RAMP_HALF_SNR_DB_MIN:1.5,
 BVP_CHR_PURITY_MIN:0.65,BVP_ANTI_POL_THRESH:-0.25,BVP_ANTI_LUM_NOISE_MULT:3,BVP_ANTI_LUM_CHR_RATIO:1.5,
 TILE_ANTI_POL_THRESH:-0.3,TILE_ANTI_LUM_AMP_MIN:0.003,TILE_ANTI_LUM_CHR_RATIO:2,
 TILE_ANTI_SNR_DB_MIN:-1,TILE_ANTI_WEIGHT_FACTOR:0.05,BG_POS_SNR_DB_MIN:-1,BG_POS_MASS_MIN:0.22,
 BG_POS_AMP_FRAC:0.35,BG_LUM_SNR_DB_MIN:2,BG_LUM_MASS_MIN:0.28,BG_LUM_AMP_FRAC:0.35,
 JAW_RMS_MIN:0.004,JAW_SNR_DB_MIN:-1,JAW_MASS_MIN:0.22,
});

const { abs, ceil, cos, exp, floor, hypot, log, log10, max, min, PI, sin, sqrt, SQRT2, tan } = Math;
const F64 = Float64Array, f64 = (n) => new F64(n), isFin = Number.isFinite;
const B_R = -0.6841068112202634, B_G = 0.7282427345247965, B_B = -0.0441359233045331;
const O_R = 0.44042159930482515, O_G = 0.3652272393026249, O_B = -0.8056488386074501;
const F_BB = (30/1024)*60, F_K0 = max(1, ceil(42/F_BB)), F_K1 = min(510, floor(180/F_BB));
const H_BB = (30/512)*60, H_K0 = max(1, ceil(42/H_BB)), H_K1 = min(255, floor(180/H_BB));
const H_INV2 = f64(H_K1+1);
for (let k=0; k<=H_K1; k++) { const c = cos((PI*k)/512); H_INV2[k] = 1/max(0.25, c*c); }

const HANN = new Map(), FFT_T = new Map();
const clamp = (v, lo, hi) => (v<lo ? lo : v>hi ? hi : v);
const isSeq = (x) => Array.isArray(x) || ArrayBuffer.isView(x);
const roundEven = (x) => { const f=floor(x), d=x-f; return d>0.5 ? f+1 : d<0.5 ? f : (f&1) ? f+1 : f; };
const sumOf = (a, len=a.length) => { let s=0; for (let i=0; i<len; i++) s+=a[i]; return s; };
const invMean = (a, lo=1) => 1/max(lo, sumOf(a)/a.length);
const getRgb = (t) => Array.isArray(t)
 ? (t.length===3 && isSeq(t[0]) && isSeq(t[1]) && isSeq(t[2]) ? t : null)
 : (t && typeof t==="object" && isSeq(t.r) && isSeq(t.g) && isSeq(t.b) ? [t.r, t.g, t.b] : null);

function hann(n) {
 let w = HANN.get(n);
 if (!w) { w = f64(n); for (let i=0, s=(2*PI)/max(1,n-1); i<n; i++) w[i]=0.5*(1-cos(s*i)); HANN.set(n, w); }
 return w;
}

function fftTbl(n) {
 let t = FFT_T.get(n);
 if (!t) {
  const bits=Math.round(Math.log2(n)), br=new Int32Array(n), h=n>>1, cs=f64(h), sn=f64(h), a=(-2*PI)/n;
  for (let i=0; i<n; i++) { let r=0, x=i; for (let b=0; b<bits; b++) { r=(r<<1)|(x&1); x>>=1; } br[i]=r; }
  for (let k=0; k<h; k++) { cs[k]=cos(a*k); sn[k]=sin(a*k); }
  FFT_T.set(n, t = { br, cs, sn });
 }
 return t;
}

function cfft(re, im) {
 const n=re.length, { br, cs, sn }=fftTbl(n);
 for (let i=0; i<n; i++) { const j=br[i]; if (j>i) { let t=re[i]; re[i]=re[j]; re[j]=t; t=im[i]; im[i]=im[j]; im[j]=t; } }
 for (let len=2; len<=n; len<<=1) {
  const h=len>>1, st=n/len;
  for (let i=0; i<n; i+=len) for (let j=0; j<h; j++) {
   const tw=j*st, wr=cs[tw], wi=sn[tw], q=i+j+h, u=i+j;
   const tr=wr*re[q]-wi*im[q], ti=wr*im[q]+wi*re[q], ur=re[u], ui=im[u];
   re[u]=ur+tr; im[u]=ui+ti; re[q]=ur-tr; im[q]=ui-ti;
  }
 }
}

function biquad(fc, fs, hp) {
 const k=tan((PI*fc)/fs), k2=k*k, nm=1/(1+SQRT2*k+k2), a1=2*(k2-1)*nm, a2=(1-SQRT2*k+k2)*nm;
 return hp ? [nm,-2*nm,nm,a1,a2] : [k2*nm,2*k2*nm,k2*nm,a1,a2];
}
const HP30 = biquad(0.65, 30, true), LP30 = biquad(3.2, 30, false);

export function bandpassCardiac(x, fs = 30) {
 const n = x.length;
 if (n < 12) return F64.from(x);
 const d30=abs(fs-30)<1e-9, [hb0,hb1,hb2,ha1,ha2]=d30?HP30:biquad(0.65,fs,true), [lb0,lb1,lb2,la1,la2]=d30?LP30:biquad(3.2,fs,false);
 const mx=sumOf(x)/n, pad=min(24,n-1), m=n+2*pad, buf=f64(m), out=f64(n), x0=x[0]-mx, xn=x[n-1]-mx;
 for (let i=0; i<pad; i++) { buf[i]=2*x0-(x[pad-i]-mx); buf[pad+n+i]=2*xn-(x[n-2-i]-mx); }
 for (let i=0; i<n; i++) buf[pad+i]=x[i]-mx;
 const pass = (dst, rev) => {
  let hx1=0, hx2=0, hy1=0, hy2=0, lx1=0, lx2=0, ly1=0, ly2=0;
  for (let s=0; s<m; s++) {
   const i=rev?m-1-s:s, v=buf[i], hy0=hb0*v+hb1*hx1+hb2*hx2-ha1*hy1-ha2*hy2;
   hx2=hx1; hx1=v; hy2=hy1; hy1=hy0;
   const ly0=lb0*hy0+lb1*lx1+lb2*lx2-la1*ly1-la2*ly2;
   lx2=lx1; lx1=hy0; ly2=ly1; ly1=ly0;
   if (!rev) dst[i]=ly0; else if (i>=pad && i<pad+n) dst[i-pad]=ly0;
  }
 };
 pass(buf, false); pass(out, true);
 return out;
}

export function posRgb(r, g, b, win = 48) {
 const n=r.length, out=f64(n);
 if (n < win) return out;
 const sr=f64(n+1), sg=f64(n+1), sb=f64(n+1), srr=f64(n+1), sgg=f64(n+1), sbb=f64(n+1), srg=f64(n+1), srb=f64(n+1), sgb=f64(n+1);
 let ge1 = true;
 for (let i=0; i<n; i++) {
  const ri=r[i], gi=g[i], bi=b[i];
  if (ri<1 || gi<1 || bi<1) ge1 = false;
  sr[i+1]=sr[i]+ri; sg[i+1]=sg[i]+gi; sb[i+1]=sb[i]+bi;
  srr[i+1]=srr[i]+ri*ri; sgg[i+1]=sgg[i]+gi*gi; sbb[i+1]=sbb[i]+bi*bi;
  srg[i+1]=srg[i]+ri*gi; srb[i+1]=srb[i]+ri*bi; sgb[i+1]=sgb[i]+gi*bi;
 }
 const invW=1/win, nW=n-win+1, cr=f64(nW+1), cg=f64(nW+1), cb=f64(nW+1), c0=ge1?null:f64(nW+1);
 for (let t=0; t<nW; t++) {
  const j=t+win, dr=sr[j]-sr[t], dg=sg[j]-sg[t], db=sb[j]-sb[t];
  let ir, ig, ib, ms=0, md=0;
  if (ge1) { ir=win/dr; ig=win/dg; ib=win/db; }
  else {
   const mr=dr*invW, mg=dg*invW, mb=db*invW;
   ir=1/max(1,mr); ig=1/max(1,mg); ib=1/max(1,mb);
   ms=mg*ig-mb*ib; md=mg*ig+mb*ib-2*mr*ir;
  }
  const egg=(sgg[j]-sgg[t])*invW*ig*ig, ebb=(sbb[j]-sbb[t])*invW*ib*ib, err=(srr[j]-srr[t])*invW*ir*ir;
  const egb=(sgb[j]-sgb[t])*invW*ig*ib, erg=(srg[j]-srg[t])*invW*ir*ig, erb=(srb[j]-srb[t])*invW*ir*ib;
  const vs=egg+ebb-2*egb-ms*ms, vd=egg+ebb+4*err+2*egb-4*erg-4*erb-md*md;
  const al=(vs>0?sqrt(vs):0)/(vd>1e-18?sqrt(vd):1e-9);
  cr[t+1]=cr[t]-2*al*ir; cg[t+1]=cg[t]+(1+al)*ig; cb[t+1]=cb[t]+(al-1)*ib;
  if (c0) c0[t+1]=c0[t]-(ms+al*md);
 }
 for (let i=0; i<n; i++) {
  const hi=i+1<nW?i+1:nW, lo=i-win+1>0?i-win+1:0;
  out[i]=(r[i]*(cr[hi]-cr[lo])+g[i]*(cg[hi]-cg[lo])+b[i]*(cb[hi]-cb[lo])+(c0?c0[hi]-c0[lo]:0))*invW;
 }
 return out;
}

export function standardize(x) {
 const n=x.length, trace=f64(n);
 if (!n) return { trace, rms: 0 };
 const m=sumOf(x)/n;
 let ss=0;
 for (let i=0; i<n; i++) { const d=x[i]-m; trace[i]=d; ss+=d*d; }
 const rms=sqrt(ss/n);
 if (rms<1e-12) { trace.fill(0); return { trace, rms: 0 }; }
 for (let i=0, inv=1/rms; i<n; i++) trace[i]*=inv;
 return { trace, rms };
}

function rfftPwr(x, fs, nFft=1024) {
 const h=nFft>>1, n=x.length, pwr=f64(h+1);
 if (!n) return pwr;
 const mx=sumOf(x)/n, w=hann(n), re=f64(h), im=f64(h), lim=min(n,nFft), ev=lim&~1;
 for (let i=0, p=0; i<ev; i+=2, p++) { re[p]=(x[i]-mx)*w[i]; im[p]=(x[i+1]-mx)*w[i+1]; }
 if (lim&1) re[ev>>1]=(x[lim-1]-mx)*w[lim-1];
 cfft(re, im);
 const { cs, sn }=fftTbl(nFft), bb=(fs/nFft)*60;
 for (let k=max(1,ceil(42/bb)-2), k1=min(h-1,floor(180/bb)+2); k<=k1; k++) {
  const nk=h-k, er=0.5*(re[k]+re[nk]), ei=0.5*(im[k]-im[nk]), orr=0.5*(im[k]+im[nk]), oi=0.5*(re[nk]-re[k]);
  const xr=er+cs[k]*orr-sn[k]*oi, xi=ei+cs[k]*oi+sn[k]*orr;
  pwr[k]=xr*xr+xi*xi;
 }
 return pwr;
}

export function snrAtBpm(pwr, targetBpm, fs=30, nFft=1024) {
 const bb=(fs/nFft)*60, def=fs===30&&nFft===1024;
 const kLo=def?F_K0:max(1,ceil(42/bb)), kHi=def?F_K1:min(pwr.length-1,floor(180/bb));
 let sig=0, noi=0, tot=0, harm=2*targetBpm;
 for (let k=kLo; k<=kHi; k++) {
  const pk=pwr[k], fb=k*bb, d1=abs(fb-targetBpm);
  tot+=pk; if (d1<=3.5) sig+=pk; else if (d1>6 && abs(fb-harm)>5) noi+=pk;
 }
 const snrLin=sig/max(noi,1e-18);
 return { snrLin, snrDb:10*log10(max(snrLin,1e-12)), sigFrac:sig/max(tot,1e-18) };
}

function peakOf(pwr, kLo, kHi, bb, guardLo) {
 let bk=kLo, bp=-1, d=0;
 for (let k=kLo; k<=kHi; k++) if (pwr[k]>bp) { bp=pwr[k]; bk=k; }
 if (!guardLo || (bk>kLo && bk<pwr.length-1)) {
  const pL=log(pwr[bk-1]+1e-18), pC=log(pwr[bk]+1e-18), pR=log(pwr[bk+1]+1e-18), den=pL-2*pC+pR;
  if (abs(den)>1e-12) d=clamp((0.5*(pL-pR))/den, -0.5, 0.5);
 }
 return [bk, bp, (bk+d)*bb];
}

function specMetrics(tr, fs, nFft=1024) {
 const pwr=rfftPwr(tr,fs,nFft), bb=(fs/nFft)*60;
 const [bestK,,bpmHat]=peakOf(pwr, max(1,ceil(42/bb)), min(pwr.length-2,floor(180/bb)), bb, false);
 const { snrLin, snrDb }=snrAtBpm(pwr, bpmHat, fs, nFft), hN=tr.length>>1;
 const x1=tr.subarray(0,hN), x2=tr.subarray(hN,2*hN);
 let p1, p2;
 if (hN===300 && abs(fs-30)<1e-9) {
  const m1=sumOf(x1)/150, m2=sumOf(x2)/150, w=hann(150), re=f64(256), im=f64(256);
  for (let i=0; i<150; i++) { re[i]=(x1[2*i]+x1[2*i+1]-m1)*w[i]; im[i]=(x2[2*i]+x2[2*i+1]-m2)*w[i]; }
  cfft(re, im);
  p1=f64(H_K1+1); p2=f64(H_K1+1);
  for (let k=H_K0; k<=H_K1; k++) {
   const nk=256-k, g=H_INV2[k], xr=0.5*(re[k]+re[nk]), xi=0.5*(im[k]-im[nk]), yr=0.5*(im[k]+im[nk]), yi=-0.5*(re[k]-re[nk]);
   p1[k]=(xr*xr+xi*xi)*g; p2[k]=(yr*yr+yi*yi)*g;
  }
 } else { p1=rfftPwr(x1,fs,512); p2=rfftPwr(x2,fs,512); }
 const hBb=(fs/512)*60, hkLo=max(1,ceil(42/hBb)), hkHi=min(p1.length-1,floor(180/hBb));
 let s1=0, s2=0, halfAgree=0, halfBhatt=0;
 for (let k=hkLo; k<=hkHi; k++) { s1+=p1[k]; s2+=p2[k]; }
 const sc=sqrt((1/(s1+1e-18))*(1/(s2+1e-18)));
 for (let k=hkLo; k<=hkHi; k++) { const g=sqrt(p1[k]*p2[k])*sc; halfBhatt+=g; if (abs(k*hBb-bpmHat)<=4.5) halfAgree+=g; }
 return { m:{ bpmHat, bestK, snrLin, snrDb, halfAgree, halfBhatt }, pwr, p1, p2 };
}

function chromS12(r, g, b, pU, fs) {
 const n=r.length, hN=n>>1;
 if (hN<16 || hN>512) return [0, 0];
 const n2=hN<<1, imr=1/max(2,sumOf(r,n2)/hN), img=1/max(2,sumOf(g,n2)/hN), imb=1/max(2,sumOf(b,n2)/hN), w=hann(hN);
 const z1r=f64(512), z1i=f64(512), z2r=f64(512), z2i=f64(512);
 for (let i=0; i<hN; i++) {
  const j=i<<1, wi=w[i];
  z1r[i]=((r[j]+r[j+1])*imr-1)*wi; z1i[i]=((g[j]+g[j+1])*img-1)*wi;
  z2r[i]=((b[j]+b[j+1])*imb-1)*wi; z2i[i]=(pU[j]+pU[j+1])*wi;
 }
 cfft(z1r, z1i); cfft(z2r, z2i);
 const def=n===600&&abs(fs-30)<1e-9, df=(0.5*fs)/512;
 const kLo=def?22:max(1,roundEven(0.65/df)), kHi=def?109:min(255,roundEven(3.2/df)), buf=f64(max(0,kHi-kLo+1)*6);
 let s1E=0, s2E=0, s12D=0, xaE=0, xdE=0;
 for (let k=kLo, o=0; k<=kHi; k++, o+=6) {
  const nk=512-k, rr=0.5*(z1r[k]+z1r[nk]), ri=0.5*(z1i[k]-z1i[nk]), gr=0.5*(z1i[k]+z1i[nk]), gi=-0.5*(z1r[k]-z1r[nk]);
  const br=0.5*(z2r[k]+z2r[nk]), bi=0.5*(z2i[k]-z2i[nk]), s1r=gr-br, s1i=gi-bi, s2r=gr+br-2*rr, s2i=gi+bi-2*ri;
  s1E+=s1r*s1r+s1i*s1i; s2E+=s2r*s2r+s2i*s2i; s12D+=s1r*s2r+s1i*s2i;
  const xar=3*rr-2*gr, xai=3*ri-2*gi, xdr=1.5*rr+gr-1.5*br, xdi=1.5*ri+gi-1.5*bi;
  xaE+=xar*xar+xai*xai; xdE+=xdr*xdr+xdi*xdi;
  buf[o]=xar; buf[o+1]=xai; buf[o+2]=xdr; buf[o+3]=xdi; buf[o+4]=0.5*(z2i[k]+z2i[nk]); buf[o+5]=-0.5*(z2r[k]-z2r[nk]);
 }
 const s12Den=sqrt(s1E*s2E), s12=clamp(s12Den>1e-18?s12D/s12Den:0,-1,1), al=sqrt(xaE)/max(sqrt(xdE),1e-12);
 let pcD=0, chE=0, poE=0;
 for (let o=0; o<buf.length; o+=6) {
  const cr=buf[o]-al*buf[o+2], ci=buf[o+1]-al*buf[o+3], pr=buf[o+4], pi=buf[o+5];
  pcD+=cr*pr+ci*pi; chE+=cr*cr+ci*ci; poE+=pr*pr+pi*pi;
 }
 const pcDen=sqrt(chE*poE);
 return [pcDen>1e-18?min(1,abs(pcD)/pcDen):0, s12];
}

function halfStats(pH, fs) {
 const bb=(fs/512)*60, kLo=max(1,ceil(42/bb)), kHi=min(pH.length-1,floor(180/bb)), [,bp,bpm]=peakOf(pH,kLo,kHi,bb,true);
 let riv=0, sig=0, noi=0, harm=2*bpm;
 for (let k=kLo; k<=kHi; k++) {
  const pk=pH[k], fb=k*bb, d1=abs(fb-bpm);
  if (d1>14 && pk>riv) riv=pk;
  if (d1<=5) sig+=pk; else if (d1>8 && abs(fb-harm)>6) noi+=pk;
 }
 return [bpm, bp/max(riv,1e-18), 10*log10(max(sig/max(noi,1e-18),1e-12))];
}

function dftBasis(n, bpm, fs) {
 const w=hann(n), st=(2*PI*(bpm/60))/fs, cw=cos(st), sw=sin(st), cH=f64(n), sH=f64(n);
 for (let i=0, c=1, s=0; i<n; i++) { cH[i]=w[i]*c; sH[i]=w[i]*s; const nc=c*cw-s*sw; s=s*cw+c*sw; c=nc; }
 return [cH, sH];
}

function dftDot(x, cH, sH) {
 let re=0, im=0;
 for (let i=0; i<x.length; i++) { re+=x[i]*cH[i]; im-=x[i]*sH[i]; }
 return [re, im];
}

function autocorrLong(tr, bpm, fs) {
 const n=tr.length;
 if (n<30 || bpm<=1) return 0;
 const m=sumOf(tr)/n, c=f64(n);
 let ss=0, acc=0, cnt=0;
 for (let i=0; i<n; i++) { const d=tr[i]-m; c[i]=d; ss+=d*d; }
 if (ss/n<1e-18) return 0;
 const invV=n/ss, per=(fs*60)/bpm;
 for (let mul=max(2,ceil((2.2*fs)/per)), k1=max(mul,floor((4.5*fs)/per)); mul<=k1; mul++) {
  const lf=mul*per, lo=floor(lf), hi=lo+1;
  if (hi>=n-10) continue;
  const f=lf-lo, len=n-hi;
  let sL=0, sH=0;
  for (let i=0; i<len; i++) { sL+=c[i]*c[lo+i]; sH+=c[i]*c[hi+i]; }
  acc+=((1-f)*(sL/len)+f*(sH/len))*invV; cnt++;
 }
 return cnt ? acc/cnt : 0;
}

const pctS = (a, q) => { if (!a.length) return 0; const p=q*(a.length-1), lo=floor(p), hi=min(a.length-1,lo+1), f=p-lo; return a[lo]*(1-f)+a[hi]*f; };

function capNorm(raw, wMax) {
 const k=raw.length;
 if (!k) return [];
 const tot=sumOf(raw);
 if (tot<=1e-18) return new Array(k).fill(1/k);
 const w=raw.map((v)=>max(0,v)/tot), cap=new Uint8Array(k);
 for (let it=0; it<k; it++) {
  let ov=false, fix=0, free=0;
  for (let i=0; i<k; i++) { if (cap[i]) fix+=w[i]; else if (w[i]>wMax) { w[i]=wMax; cap[i]=1; fix+=wMax; ov=true; } else free+=w[i]; }
  if (!ov) break;
  const rem=max(0,1-fix);
  if (free>1e-18) { for (let i=0, s=rem/free; i<k; i++) if (!cap[i]) w[i]*=s; }
  else { let nf=0; for (let i=0; i<k; i++) if (!cap[i]) nf++; if (nf) for (let i=0; i<k; i++) if (!cap[i]) w[i]=rem/nf; break; }
 }
 const s=sumOf(w);
 if (s>1e-18) for (let i=0; i<k; i++) w[i]/=s;
 return w;
}

function validTile(rgb, n) {
 if (!rgb) return false;
 const [r,g,b]=rgb;
 if (r.length!==n || g.length!==n || b.length!==n) return false;
 let sr=0, sg=0, sb=0;
 for (let i=0; i<n; i++) { const ri=r[i], gi=g[i], bi=b[i]; if (!isFin(ri)||!isFin(gi)||!isFin(bi)) return false; sr+=ri; sg+=gi; sb+=bi; }
 return sr/n>=1 && sg/n>=1 && sb/n>=1;
}

function satStab(r, g, b, halfBhatt, clipF=0) {
 const n=r.length, lum=f64(n);
 let hi=0, lo=0, sy=0, jmp=0;
 for (let i=0; i<n; i++) { const ri=r[i], gi=g[i], bi=b[i], y=0.299*ri+0.587*gi+0.114*bi; if (ri>=246||gi>=246||bi>=246) hi++; lum[i]=y; sy+=y; if (y<=12) lo++; }
 const invY=1/max(1,sy/n), st=f64(max(0,n-1));
 for (let i=0; i<n-1; i++) { const d=abs(lum[i+1]-lum[i])*invY; st[i]=d; if (d>0.05) jmp++; }
 st.sort();
 const fc=isFin(clipF)?clamp(clipF,0,1):0, r99=pctS(st,0.99)/0.045, rm=(pctS(st,0.5)+0.5*pctS(st,0.9))/0.025;
 return [exp(-12*(hi/n)-8*(lo/n)-25*(jmp/max(1,n-1))-8*fc)/(1+r99*r99), (1/(1+rm*rm))*clamp(halfBhatt,0.15,1)];
}

function bvpProj(zrR, zrI, zgR, zgI, zbR, zbI) {
 const zLR=(zrR+zgR+zbR)/3, zLI=(zrI+zgI+zbI)/3, zBR=B_R*zrR+B_G*zgR+B_B*zbR, zBI=B_R*zrI+B_G*zgI+B_B*zbI;
 const zOR=O_R*zrR+O_G*zgR+O_B*zbR, zOI=O_R*zrI+O_G*zgI+O_B*zbI;
 return [hypot(zLR,zLI), hypot(zBR,zBI), hypot(zOR,zOI), zBR*zLR+zBI*zLI];
}

function tileAntiBvp(r, g, b, bpm, snrDb, fs) {
 if (snrDb<=-1 || bpm<45 || bpm>175) return 1;
 const n=r.length, imr=invMean(r), img=invMean(g), imb=invMean(b), [cH,sH]=dftBasis(n,bpm,fs);
 let zrR=0, zrI=0, zgR=0, zgI=0, zbR=0, zbI=0;
 for (let i=0; i<n; i++) {
  const ch=cH[i], sh=sH[i], rv=r[i]*imr-1, gv=g[i]*img-1, bv=b[i]*imb-1;
  zrR+=rv*ch; zrI-=rv*sh; zgR+=gv*ch; zgI-=gv*sh; zbR+=bv*ch; zbI-=bv*sh;
 }
 const [mL, mB, , dot]=bvpProj(zrR,zrI,zgR,zgI,zbR,zbI);
 return mL>=1e-12 && mB>=1e-12 && dot/(mB*mL)<-0.3 && mL/max(0.5*sumOf(hann(n)),1)>0.003 && mL>2*mB ? 0.05 : 1;
}

function checkBg(bgRgb, n, fs, bpm, pWin, cH, sH, fTot, fLum) {
 const rgb=getRgb(bgRgb);
 if (!validTile(rgb, n)) return false;
 const [br,bg,bb]=rgb;
 const hit = (raw, sMin, mMin, aMin) => {
  const { trace:u, rms }=standardize(raw);
  if (rms<1e-6) return false;
  const { snrDb, sigFrac }=snrAtBpm(rfftPwr(u,fs,1024),bpm,fs,1024), [zr,zi]=dftDot(raw,cH,sH);
  return snrDb>=sMin && sigFrac>=mMin && hypot(zr,zi)>=aMin;
 };
 if (hit(bandpassCardiac(posRgb(br,bg,bb,pWin),fs), -1, 0.22, 0.35*fTot)) return true;
 const imr=invMean(br), img=invMean(bg), imb=invMean(bb), lIn=f64(n);
 for (let i=0; i<n; i++) lIn[i]=(br[i]*imr+bg[i]*img+bb[i]*imb)/3-1;
 return hit(bandpassCardiac(lIn,fs), 2, 0.28, 0.35*max(fLum,1e-12));
}

const farMean = (pwr, far) => { let s=0; for (let i=0; i<far.length; i++) s+=pwr[far[i]]; return s/max(1,far.length); };
const wSum = (trs, w, n) => { const o=f64(n); for (let k=0; k<w.length; k++) if (w[k]>0) for (let i=0, wk=w[k], t=trs[k]; i<n; i++) o[i]+=wk*t[i]; return o; };
const mkRes = (o) => Object.freeze({
 bpm:null, candidateBpm:0, snrDb:-120, halfAgree:0, reason:null, weights:[], looSnrDb:null, supportTiles:null,
 votesFor:0, votesAgainst:0, votesAbstain:0, peakRivalRatio:0, localAnnulusRatio:0, autocorrLong:0,
 bvpChrPurity:0, bvpLumPolarity:0, halfAmpRatio:0, bgVetoTriggered:false, jawVetoTriggered:false, ...o,
});
const refusal = (reason, K) => mkRes({ reason, weights:new Array(max(0,K)).fill(0) });
export const bpmBucket = (bpm) => (bpm===null || bpm===undefined || !isFin(bpm) ? null : Math.round(bpm));

export function estimateSoftQuality7TileV2(tilesRgb, options = {}) {
 const { fs=30, bgRgb=null, jawTrace=null, tileClipFracs:clips=null, ablation:ab={} } = options || {};
 const { unscaled_voting:uVote=true, size_ceiling:uCeil=true, spillover_veto:uSpill=true,
  fair_3rd_xroi:uFair=true, spectral_persistence:uPers=true, bvp_chrom_polarity:uPol=true } = ab || {};
 const K = tilesRgb && typeof tilesRgb.length==="number" ? tilesRgb.length : 0;
 if (!(isFin(fs) && fs>=15 && fs<=120)) return refusal("invalid_fs", K);
 if (K < 4) return refusal("insufficient_tiles", K);
 const parsed=new Array(K);
 let n=0;
 for (let k=0; k<K; k++) { parsed[k]=getRgb(tilesRgb[k]); if (!n && parsed[k] && parsed[k][0].length>0) n=parsed[k][0].length; }
 if (n<12 || n/fs<18 || n/fs>22) return refusal("bad_window_length", K);
 const pWin = abs(fs-30)<1e-9 ? 48 : max(16, roundEven(1.6*fs));

 // Steps 0-2: Validate tiles, extract POS, apply amplitude ceiling.
 const val=new Uint8Array(K), us=new Uint8Array(K), uTr=new Array(K), rms=f64(K), tM=new Array(K), tP=new Array(K), uIdx=[];
 let nVal=0;
 for (let k=0; k<K; k++) {
  const rgb=parsed[k];
  if (!validTile(rgb, n)) continue;
  const { trace, rms:rk }=standardize(bandpassCardiac(posRgb(rgb[0],rgb[1],rgb[2],pWin),fs));
  if (rk<1e-6 || !isFin(rk)) continue;
  const { m, pwr }=specMetrics(trace, fs, 1024);
  val[k]=1; nVal++; uTr[k]=trace; rms[k]=rk; tM[k]=m; tP[k]=pwr;
  if (!uCeil || rk<=0.01) { us[k]=1; uIdx.push(k); }
 }
 if (nVal<2) return refusal("invalid_input", K);
 const nU=uIdx.length;
 if (nU<2) return refusal("excessive_amplitude", K);

 let jaw=null;
 if (jawTrace!=null && isSeq(jawTrace) && jawTrace.length===n) {
  let ok=true; for (let i=0; i<n; i++) if (!isFin(jawTrace[i])) { ok=false; break; }
  if (ok) {
   const { trace, rms:jr }=standardize(bandpassCardiac(jawTrace, fs));
   if (jr<1e-9) jaw={ rms:0, pwr:f64(513), snrDb:-120 };
   else { const { m, pwr }=specMetrics(trace, fs, 1024); jaw={ rms:jr, pwr, snrDb:m.snrDb }; }
  }
 }
 const jawAct = jaw!==null && jaw.rms>=0.004 && jaw.snrDb>=-1;

 // Step 3: Dark-skin-fair quality weighting.
 const cm=Array.from({ length:K }, ()=>f64(K)), invN=1/n;
 for (let a=0; a<nU; a++) for (let b=a+1, i=uIdx[a], ui=uTr[i]; b<nU; b++) {
  let j=uIdx[b], uj=uTr[j], d=0;
  for (let t=0; t<n; t++) d+=ui[t]*uj[t];
  cm[i][j]=cm[j][i]=clamp(d*invN,-1,1);
 }
 const rawU = uIdx.map((k) => {
  const [r,g,b]=parsed[k], m=tM[k], [qS,qSt]=satStab(r,g,b,m.halfBhatt,clips!=null&&k<clips.length?clips[k]:0);
  const [pc,s12]=chromS12(r,g,b,uTr[k],fs);
  const qC=max(0.08,pc)*clamp(0.6+0.8*s12,0.1,1)*(uPol?tileAntiBvp(r,g,b,m.bpmHat,m.snrDb,fs):1);
  const nb=uIdx.filter((j)=>j!==k).map((j)=>cm[k][j]).sort((x,y)=>y-x);
  const qX=uFair ? 0.15+0.85*max(0,nb.length>=3?nb[2]:(nb.length?nb[nb.length-1]:0))
   : (max(0,nb.length>=3?nb[1]:sumOf(nb.slice(0,3))/max(1,min(3,nb.length)))+0.04)**2;
  let wr=qS*qSt*qC*qX*log(1+clamp(m.snrLin,0.05,6));
  if (jawAct && K===7) wr*=(k===4||k===6)?0.05:(k===3||k===5)?0.25:1;
  return wr;
 });
 const wSub=capNorm(rawU,max(0.35,1/nU)), w=new Array(K).fill(0);
 for (let i=0; i<nU; i++) w[uIdx[i]]=wSub[i];

 // Steps 4-5: Fusion, candidate gate & unscaled-size voting.
 const fused=wSum(uTr,w,n), { m:fm, pwr:fPwr, p1:pH1, p2:pH2 }=specMetrics(fused,fs,1024);
 const bpm=fm.bpmHat, bestK=fm.bestK, [cH,sH]=dftBasis(n,bpm,fs), bb=(fs/1024)*60;
 let reason=bpm<45||bpm>175?"edge_bpm":fm.snrDb<-2.5?"low_snr":fm.halfAgree<0.12?"unstable_half":null;
 const kLo=max(1,ceil(42/bb)), kHi=min(fPwr.length-2,floor(180/bb)), harm=2*bpm, far=[];
 for (let i=kLo; i<=kHi; i++) if (abs(i*bb-bpm)>6 && abs(i*bb-harm)>5) far.push(i);
 const sRe=f64(K), sIm=f64(K), inl=f64(K);
 for (let k=0; k<K; k++) if (val[k]) { const [dr,di]=dftDot(uTr[k],cH,sH); sRe[k]=rms[k]*dr; sIm[k]=rms[k]*di; }
 let tRe=0, tIm=0, vFor=0, vAgn=0, vAbs=0;
 for (let i=0; i<nU; i++) { const k=uIdx[i]; tRe+=w[k]*sRe[k]; tIm+=w[k]*sIm[k]; }
 const totM=hypot(tRe,tIm);
 if (totM<1e-12) { if (!reason) reason="zero_unscaled_signal"; }
 else {
  const uR=tRe/totM, uI=tIm/totM, lst=0.3*totM, nCap=0.55*totM;
  for (let k=0; k<K; k++) if (val[k]) {
   const iv=inl[k]=sRe[k]*uR+sIm[k]*uI, nk=rms[k]*sqrt(0.5*farMean(tP[k],far));
   if (nk<=nCap) { if (iv>=lst&&iv>=1.3*nk) vFor++; else if (iv<lst) vAgn++; else vAbs++; } else vAbs++;
  }
  if (!reason && uVote && (vFor<2||vFor<=2*vAgn)) reason="unscaled_vote_veto";
 }

 // Steps 6-7: Spillover & LOO vetoes.
 const tFr=f64(K), tSn=f64(K).fill(-120), tCo=f64(K);
 for (let k=0; k<K; k++) if (val[k]) { const { snrDb, sigFrac }=snrAtBpm(tP[k],bpm,fs,1024); tFr[k]=sigFrac; tSn[k]=snrDb; tCo[k]=w[k]*sigFrac; }
 if (!reason && uSpill && totM>=1e-12) for (let k=0; k<K; k++) if (val[k]&&!us[k]&&inl[k]>2.5*totM&&tFr[k]>=0.3&&tSn[k]>=0) { reason="spillover_veto"; break; }
 let dropK=uIdx[0], bestC=tCo[dropK], remW=0, supT=0;
 for (let i=1; i<nU; i++) if (tCo[uIdx[i]]>bestC) { bestC=tCo[uIdx[i]]; dropK=uIdx[i]; }
 for (let i=0; i<nU; i++) if (uIdx[i]!==dropK) remW+=w[uIdx[i]];
 let looTr=f64(n);
 if (remW>1e-12) { const lw=new Array(K).fill(0); for (let i=0; i<nU; i++) if (uIdx[i]!==dropK) lw[uIdx[i]]=w[uIdx[i]]/remW; looTr=wSum(uTr,lw,n); }
 const { snrDb:looSnr }=snrAtBpm(rfftPwr(looTr,fs,1024),bpm,fs,1024);
 for (let k=0; k<K; k++) if (val[k] && tFr[k]>=0.14) supT++;
 if (!reason) { if (looSnr<-4.5) reason="loo_decoy_veto"; else if (supT<2) reason="single_tile_only"; }

 // Step 8: Spectral persistence & half-window balance.
 const hBb=(fs/512)*60, hkLo=max(1,ceil(42/hBb)), hkHi=min(pH1.length-1,floor(180/hBb));
 let e1m=0, e2m=0, pRv=0, aSum=0, aCnt=0, aLong=0;
 for (let k=hkLo; k<=hkHi; k++) if (abs(k*hBb-bpm)<=14) { if (pH1[k]>e1m) e1m=pH1[k]; if (pH2[k]>e2m) e2m=pH2[k]; }
 const e1=sqrt(e1m), e2=sqrt(e2m), hAmp=min(e1,e2)/max(e1,e2,1e-18), pPk=fPwr[bestK];
 for (let k=kLo; k<=kHi; k++) {
  const fb=k*bb, d1=abs(fb-bpm), pk=fPwr[k];
  if (d1>10 && pk>pRv) pRv=pk;
  if (d1>6 && d1<=24 && abs(fb-harm)>5) { aSum+=pk; aCnt++; }
 }
 const rivR=pPk/max(pRv,1e-18), annR=pPk/max(aSum/max(1,aCnt),1e-18);
 if (!reason && uPers) {
  if (hAmp<0.25) reason="half_amp_imbalance";
  else if (rivR<1.8) reason="weak_peak_rival";
  else {
   const [b1,r1,s1]=halfStats(pH1,fs), [b2,r2,s2]=halfStats(pH2,fs);
   let sOk=false;
   if (abs(b1-bpm)<=6 && abs(b2-bpm)<=6 && min(r1,r2)>=1.25 && sqrt(r1*r2)>=1.5 && annR>=12.5) {
    aLong=autocorrLong(fused,bpm,fs); sOk=aLong>=0.32;
   }
   if (!sOk) {
    let rOk=false;
    if (abs(b1-b2)<=24 && abs(0.5*(b1+b2)-bpm)<=5.5 && min(r1,r2)>=2.2 && min(s1,s2)>=1.5) {
     const [bm]=halfStats(rfftPwr(fused.subarray(n>>2,(n>>2)+(n>>1)),fs,512),fs);
     if (abs(bm-bpm)<=6) rOk=true;
    }
    if (!rOk) reason="spectral_persistence_veto";
   }
  }
 }

 // Steps 9-10: Post-fusion BVP chrominance/polarity & optional hooks.
 let bPur=0, bPol=0, fLum=0, bgV=false, jawV=false;
 if (!reason || bgRgb!=null) {
  const rM=f64(n), gM=f64(n), bM=f64(n);
  for (let idx=0; idx<nU; idx++) {
   const k=uIdx[idx], wk=w[k];
   if (wk<=0) continue;
   const [rk,gk,bk]=parsed[k], imr=wk*invMean(rk), img=wk*invMean(gk), imb=wk*invMean(bk);
   for (let i=0; i<n; i++) { rM[i]+=rk[i]*imr-wk; gM[i]+=gk[i]*img-wk; bM[i]+=bk[i]*imb-wk; }
  }
  const rA=bandpassCardiac(rM,fs), gA=bandpassCardiac(gM,fs), bA=bandpassCardiac(bM,fs);
  const [zrR,zrI]=dftDot(rA,cH,sH), [zgR,zgI]=dftDot(gA,cH,sH), [zbR,zbI]=dftDot(bA,cH,sH);
  const [mL,mB,mO,dot]=bvpProj(zrR,zrI,zgR,zgI,zbR,zbI);
  fLum=mL; bPur=mB/sqrt(mB*mB+mO*mO+1e-24); bPol=dot/(mB*mL+1e-24);
  if (!reason && uPol) {
   if (bPur<0.65) reason="non_bvp_chrominance";
   else if (bPol<-0.25 && mL>1.5*mB) {
    const lA=f64(n); for (let i=0; i<n; i++) lA[i]=(rA[i]+gA[i]+bA[i])/3;
    if (mL>3*sqrt(0.5*farMean(rfftPwr(lA,fs,1024),far))) reason="anti_bvp_polarity";
   }
  }
 }
 if (bgRgb!=null) { bgV=checkBg(bgRgb,n,fs,bpm,pWin,cH,sH,totM,fLum); if (!reason && bgV) reason="bg_light_veto"; }
 if (jaw!==null && jaw.rms>=0.004) {
  const { snrDb, sigFrac }=snrAtBpm(jaw.pwr,bpm,fs,1024);
  if (snrDb>=-1 && sigFrac>=0.22) { jawV=true; if (!reason) reason="jaw_kinematics_veto"; }
 }

 return mkRes({
  bpm:reason?null:bpm, candidateBpm:bpm, snrDb:fm.snrDb, halfAgree:fm.halfAgree, reason, weights:w,
  looSnrDb:looSnr, supportTiles:supT, votesFor:vFor, votesAgainst:vAgn, votesAbstain:vAbs,
  peakRivalRatio:rivR, localAnnulusRatio:annR, autocorrLong:aLong, bvpChrPurity:bPur,
  bvpLumPolarity:bPol, halfAmpRatio:hAmp, bgVetoTriggered:bgV, jawVetoTriggered:jawV,
 });
}
export default estimateSoftQuality7TileV2;
