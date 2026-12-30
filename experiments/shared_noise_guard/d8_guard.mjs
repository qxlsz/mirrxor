/**
 * Browser-pure, zero-dependency ESM port of D8_multi_axis_guard (commit b140bf8).
 * Pure IEEE-754 Float64 DSP; zero node:* imports; zero DOM/Node globals.
 */
const frz = Object.freeze;
export const D8_VERSION = "d8-js-parity-b140bf8";
export const D8_CONSTANTS = frz({ FS: 30, N_FRAMES: 600, N_ROIS: 3, N_CHANNELS: 3, MIN_FS: 15, MAX_FS: 120, MIN_BPM: 55, MAX_BPM: 165 });
export const D8_THRESHOLDS = frz({
  snr: 12, lsnr: 6, subAgree: 4, subSnr2nd: 3.5, plv8: 0.78, ecoh8: 0.68, aNb: 0.48, maxQCrest: 2.98, h34: 0.14, h34SnrMin: 35,
  rhoChromMin: 0.04, illumFlickerRhoMax: 0.13, illumFlickerSnrMin: 55, angleBadLo: 142, angleBadHi: 178, rivalSnrMin: 25,
  rivalMainSnrMin: 150, lumaDomRatio: 1.05, lumaDomSnrMin: 1500, lumaDomANormMin: 0.007, antiLumaRhoMin: 0.62, antiLumaZpMin: 0.004,
  zpNormMax: 0.0056, aNormMax: 0.012, bgZpNormMax: 0.015, bgANormMax: 0.025, bgSnrMin: 14, bgCohPostMin: 0.72, bgCohRawMin: 0.7,
  bgEtaMax: 0.35, cPairMin: 0.82, minPairSnrMin: 4.5, minChromCosMin: 0.58, minRgbCosMin: 0.45, minRgbIllumSnrMin: 12,
  bgRetimeJointSnrMin: 42, bgPeakSnrHigh: 14, bgPeakSnrLow: 8, bgSameWallTolBpm: 8, bgOctaveWallTolBpm: 3, bgResidualEtaMax: 0.8,
  roundnessMax: 0.7, sub55RatioMax: 1.0, rivalTwinRatioMin: 0.25, dechirpSlopeMin: 0.35, dechirpEcoh8Min: 0.92,
  twoRoiThirdAmpMax: 0.35, twoRoiPlv8Min: 0.9, twoRoiEcoh8Min: 0.8, twoRoiANbMin: 0.75,
});

const { abs, atan2, ceil, clz32, cos, floor, hypot, log, max, min, PI, sin, sqrt, trunc, SQRT1_2 } = Math;
const F = Float64Array, FS = 30, N = 600, S = 1024, TAU = 2*PI, ISQ3 = 1/sqrt(3), ISQ6 = 1/sqrt(6);
const isFin = (v) => typeof v === "number" && Number.isFinite(v);
const isSeq = (x) => Array.isArray(x) || (ArrayBuffer.isView(x) && typeof x.length === "number" && !(x instanceof DataView));
const rEven = (x) => { const f = floor(x), d = x-f; return d>.5 ? f+1 : d<.5 ? f : f%2 ? f+1 : f; };
const mk = (n, fn) => { const o = new F(n); for (let i=0; i<n; i++) o[i] = fn(i); return o; };
const sum = (x) => { let s = 0; for (let i=0; i<x.length; i++) s += x[i]; return s; };
const dot = (a, b) => { let s = 0; for (let i=0; i<a.length; i++) s += a[i]*b[i]; return s; };
const med = (v) => { const s = F.from(v).sort(), m = s.length>>1; return s.length&1 ? s[m] : .5*(s[m-1]+s[m]); };
const stdP = (x) => { const n = x.length; if (!n) return 0; const m = sum(x)/n; let s = 0; for (let i=0; i<n; i++) s += (x[i]-m)**2; return s>0 ? sqrt(s/n) : 0; };
const p2c = ([r, i]) => r*r+i*i;
const maxIn = (a, lo, hi) => { let m = a[lo]; for (let k=lo+1; k<=hi; k++) if (a[k]>m) m = a[k]; return m; };

const HC = new Map(), PC = new Map();
const hann = (n) => HC.get(n) || HC.set(n, n===1 ? F.of(1) : mk(n, (i) => .5-.5*cos((TAU*i)/(n-1)))).get(n);
const plan = (sz) => {
  let p = PC.get(sz); if (p) return p;
  const bits = 31-clz32(sz), rev = new Int32Array(sz), st = [];
  for (let i=0; i<sz; i++) { let r=0, x=i; for (let b=0; b<bits; b++) { r=(r<<1)|(x&1); x>>>=1; } rev[i]=r; }
  for (let h=1; h<sz; h<<=1) { const step=h<<1, a=-TAU/step; st.push({ h, step, wr: mk(h, (k)=>cos(a*k)), wi: mk(h, (k)=>sin(a*k)) }); }
  return PC.set(sz, (p={ rev, st })), p;
};

function fftC(inR, inI, sz) {
  const p = plan(sz), re = new F(sz), im = new F(sz), n = min(inR.length, sz);
  for (let i=0; i<n; i++) { const b=p.rev[i]; re[b]=inR[i]; if (inI) im[b]=inI[i]; }
  for (const { h, step, wr, wi } of p.st) for (let k=0; k<h; k++) {
    const c=wr[k], s=wi[k];
    for (let i=k; i<sz; i+=step) {
      const j=i+h, vr=re[j]*c-im[j]*s, vi=re[j]*s+im[j]*c;
      re[j]=re[i]-vr; im[j]=im[i]-vi; re[i]+=vr; im[i]+=vi;
    }
  }
  return { re, im };
}

function rfftPair(x, y, sz, mB = sz>>1) {
  const z = fftC(x, y, sz), lim = min(mB, sz>>1), xr = new F(lim+1), xi = new F(lim+1), yr = new F(lim+1), yi = new F(lim+1);
  xr[0]=z.re[0]; yr[0]=z.im[0];
  for (let k=1; k<=lim; k++) {
    const zr=z.re[k], zi=z.im[k], mr=z.re[sz-k], mi=-z.im[sz-k];
    xr[k]=.5*(zr+mr); xi[k]=.5*(zi+mi); yr[k]=.5*(zi-mi); yi[k]=-.5*(zr-mr);
  }
  return [{ re: xr, im: xi }, { re: yr, im: yi }];
}

const rfft = (x, sz, mB = sz>>1) => { const z=fftC(x, null, sz), e=min(mB, sz>>1)+1; return { re: z.re.subarray(0, e), im: z.im.subarray(0, e) }; };
const pw = (a, b) => mk(a.re.length, (i) => a.re[i]**2+a.im[i]**2+(b ? b.re[i]**2+b.im[i]**2 : 0));
const winC = (x) => { const n=x.length, m=sum(x)/n, w=hann(n); return mk(n, (i) => (x[i]-m)*w[i]); };
const linC = (u1, a, u2, b) => mk(a.length, (i) => u1*a[i]+u2*b[i]);
const pwHann3 = (cs, mB) => { const [s0, s1] = rfftPair(winC(cs[0]), winC(cs[1]), S, mB); return [pw(s0), pw(s1), pw(rfft(winC(cs[2]), S, mB))]; };

function mMean(x, w) {
  const n = x.length; if (w<=1) return F.from(x);
  const pad = w>>1, cs = new F(n+2*pad+1); let a=0, p=0;
  for (let i=0; i<pad; i++) cs[++p]=(a+=x[pad-i<n ? pad-i : n-1]);
  for (let i=0; i<n; i++) cs[++p]=(a+=x[i]);
  for (let i=0; i<pad; i++) cs[++p]=(a+=x[n-2-i>=0 ? n-2-i : 0]);
  return mk(n, (i) => (cs[i+w]-cs[i])/w);
}

function shiftLin(x, lagS, fs = FS) {
  const n = x.length; if (!n || abs(lagS)<=1e-12) return F.from(x);
  const sh = lagS*fs, last = n-1;
  return mk(n, (i) => { const p=i+sh; if (p<=0) return x[0]; if (p>=last) return x[last]; const lo=floor(p), f=p-lo; return x[lo]*(1-f)+x[lo+1]*f; });
}

function resamp(x, sFs) {
  const nS = x.length; if (nS===N && abs(sFs-FS)<=1e-6) return F.from(x);
  const r = sFs/FS, k = rEven(r);
  if (k>=2 && abs(r-k)<=1e-6 && nS===N*k) return mk(N, (i) => { let s=0; for (let j=0; j<k; j++) s+=x[i*k+j]; return s/k; });
  const src = r>1.05 ? mMean(F.from(x), max(3, rEven(r)|1)) : F.from(x), sc = (nS-1)/(N-1);
  return mk(N, (i) => { const p=i*sc, lo=floor(p), f=p-lo; return src[lo]*(1-f)+src[min(lo+1, nS-1)]*f; });
}

function pos4(r, g, b) {
  const n = r.length, out = new F(n), w = 48, sc = 4/w;
  for (let s=0; s<=n-w; s+=4) {
    let mr=0, mg=0, mb=0, ss=0, sd=0, s2=0, d2=0;
    for (let i=s; i<s+w; i++) { mr+=r[i]; mg+=g[i]; mb+=b[i]; }
    mr/=w; mg/=w; mb/=w; const ir=1/max(mr, 1), ig=1/max(mg, 1), ib=1/max(mb, 1);
    for (let i=s; i<s+w; i++) { const sv=g[i]*ig-b[i]*ib, dv=g[i]*ig+b[i]*ib-2*r[i]*ir; ss+=sv; sd+=dv; s2+=sv*sv; d2+=dv*dv; }
    const vs=s2/w-(ss/w)**2, vd=d2/w-(sd/w)**2, al=(vs>0?sqrt(vs):0)/max(vd>0?sqrt(vd):0, 1e-9);
    const ar=-2*al*ir*sc, ag=(1+al)*ig*sc, ab=(al-1)*ib*sc, ac=ar*mr+ag*mg+ab*mb;
    for (let i=s; i<s+w; i++) out[i]+=ar*r[i]+ag*g[i]+ab*b[i]-ac;
  }
  return out;
}

function cBas(n, fHz, sl = 0) {
  const w=hann(n), wc=new F(n), ws=new F(n), ch=abs(sl)>1e-12, hT=ch?(.5*n)/FS:0, wf=TAU*fHz, al=ch?PI*(sl/60):0;
  let swc=0, sws=0;
  for (let i=0; i<n; i++) { const tc=i/FS-hT, a=-(wf*tc+al*tc*tc); swc+=(wc[i]=w[i]*cos(a)); sws+=(ws[i]=w[i]*sin(a)); }
  return { wc, ws, swc, sws };
}

const dft = (x, b) => { const m=sum(x)/x.length; return [dot(x, b.wc)-m*b.swc, dot(x, b.ws)-m*b.sws]; };
const b2k = (bpm, sz) => ((bpm/60)*sz)/FS, k2b = (k, sz) => (k*FS*60)/sz;

function pkBpm(p, lo, hi, sz) {
  let bk=lo, bp=p[lo], d=0;
  for (let k=lo+1; k<=hi; k++) if (p[k]>bp) { bp=p[k]; bk=k; }
  if (lo<bk && bk<hi) {
    const pL=log(max(p[bk-1], 1e-30)), pC=log(max(p[bk], 1e-30)), pR=log(max(p[bk+1], 1e-30)), den=pL-2*pC+pR;
    if (den<-1e-12) d=max(-.5, min(.5, (.5*(pL-pR))/den));
  }
  return { bpm: k2b(bk+d, sz), power: bp };
}

function sSnr(p, bpm, sz, loB = 42, hiB = 180, pkR = 4, exR = 10) {
  const kBL=max(1, floor(b2k(loB, sz))), kBH=min(p.length-1, ceil(b2k(hiB, sz)));
  const kPL=max(kBL, floor(b2k(bpm-pkR, sz))), kPH=min(kBH, ceil(b2k(bpm+pkR, sz)));
  const kEL=floor(b2k(bpm-exR, sz)), kEH=ceil(b2k(bpm+exR, sz)), fl=[];
  for (let k=kBL; k<min(kEL, kBH+1); k++) fl.push(p[k]);
  for (let k=max(kEH+1, kBL); k<=kBH; k++) fl.push(p[k]);
  return fl.length ? maxIn(p, kPL, kPH)/max(med(fl), 1e-18) : 0;
}

function dch(x, sl, sz = S, mB = 215) {
  if (abs(sl)<=1e-12) { const sp=rfft(winC(x), sz, mB); return { sp, pw: pw(sp) }; }
  const n=x.length, w=hann(n), m=sum(x)/n, hT=(.5*n)/FS, al=PI*(sl/60), r=new F(n), im=new F(n);
  for (let i=0; i<n; i++) { const tc=i/FS-hT, a=-al*tc*tc, v=(x[i]-m)*w[i]; r[i]=v*cos(a); im[i]=v*sin(a); }
  const z=fftC(r, im, sz), sp={ re: z.re.subarray(0, mB+1), im: z.im.subarray(0, mB+1) };
  return { sp, pw: pw(sp) };
}

function nbAcf(x, bpm, sl = 0) {
  const n=x.length, m=sum(x)/n, sp=rfft(mk(n, (i)=>x[i]-m), S, 512);
  const kL=max(1, floor(b2k(max(42, bpm-65), S))), kH=min(511, ceil(b2k(min(210, bpm+65), S)));
  const kC=b2k(bpm, S), kHf=max(1, b2k(65, S)), bR=new F(S), bI=new F(S);
  for (let k=kL; k<=kH; k++) { const d=abs(k-kC)/kHf; if (d<1) { const t=.5*(1+cos(PI*d)); bR[k]=sp.re[k]*t; bI[k]=-sp.im[k]*t; } }
  const inv=fftC(bR, bI, S), ch=abs(sl)>1e-12, hT=(.5*n)/FS, al=PI*(sl/60);
  const sig=mk(n, (i) => { const tc=i/FS-hT, a=ch?-al*tc*tc:0; return (ch?inv.re[i]*cos(a)+inv.im[i]*sin(a):inv.re[i])/512; });
  const ps=new F(n+1), ps2=new F(n+1); for (let i=0; i<n; i++) { ps[i+1]=ps[i]+sig[i]; ps2[i+1]=ps2[i]+sig[i]*sig[i]; }
  const corr=(lg) => {
    const len=n-lg; if (len<=10) return 0;
    const s1=ps[len], s2=ps[n]-ps[lg], v1=ps2[len]-(s1*s1)/len, v2=ps2[n]-ps2[lg]-(s2*s2)/len;
    if (v1<=1e-18 || v2<=1e-18) return 0;
    let dp=0; for (let i=0; i<len; i++) dp+=sig[i]*sig[i+lg]; return (dp-(s1*s2)/len)/sqrt(v1*v2);
  };
  const per=1800/max(bpm, 30), sw=[];
  for (let k=1; ; k++) {
    const pc=k*per, tc=(k+.5)*per; if (tc>210) break;
    if (pc>=75) {
      const tol=max(1, min(2, rEven(.04*pc))); let bp=-Infinity, bt=Infinity;
      for (let l=max(1, rEven(pc)-tol); l<=min(n-10, rEven(pc)+tol); l++) bp=max(bp, corr(l));
      for (let l=max(1, rEven(tc)-tol); l<=min(n-10, rEven(tc)+tol); l++) bt=min(bt, corr(l));
      sw.push(.5*(bp-bt));
    }
  }
  return sw.length ? med(sw) : 0;
}

function qCr(x) {
  const qL=x.length>>2; if (qL<10) return 0;
  const cr=new F(4), df=new F(qL-1);
  for (let q=0; q<4; q++) {
    const s0=q*qL; let ss=0;
    for (let i=0; i<qL-1; i++) { const d=abs(x[s0+i+1]-x[s0+i]); df[i]=d; ss+=d*d; }
    const rms=sqrt(ss/(qL-1)); cr[q]=rms<=1e-12 ? 0 : (df.sort(), df[min(qL-2, trunc(.97*(qL-1)))]/rms);
  }
  return med(cr);
}

const chkCh = (ch, expN) => {
  if (!isSeq(ch) || ch.length!==expN) throw new RangeError("len");
  return mk(expN, (i) => { const v=ch[i]; if (!isFin(v)) throw new RangeError("nonfin"); return v; });
};

function prep(rgb, fs, bg) {
  if (!isFin(fs) || fs<15 || fs>120) throw new RangeError("fs");
  const expN=rEven(20*fs), needR=abs(fs-FS)>1e-6 || expN!==N;
  if (expN<=0 || !isSeq(rgb) || rgb.length!==3) throw new RangeError("rois");
  const cRgb=[0, 1, 2].map((r) => {
    if (!isSeq(rgb[r]) || rgb[r].length!==3) throw new RangeError("ch");
    return [0, 1, 2].map((c) => { const v=chkCh(rgb[r][c], expN); return needR ? resamp(v, fs) : v; });
  });
  if (bg===null || bg===undefined) return { cRgb, cBg: null };
  if (!isSeq(bg) || !bg.length) throw new RangeError("bg");
  const f0=bg[0], pts=bg.length===3 && isSeq(f0) && f0.length===expN && (!f0.length || !isSeq(f0[0])) ? [bg] : bg;
  const acc=[new F(expN), new F(expN), new F(expN)];
  for (const pt of pts) {
    if (!isSeq(pt) || pt.length!==3) throw new RangeError("bgch");
    for (let c=0; c<3; c++) { const v=chkCh(pt[c], expN); for (let i=0; i<expN; i++) acc[c][i]+=v[i]; }
  }
  return { cRgb, cBg: acc.map((a) => { for (let i=0; i<expN; i++) a[i]/=pts.length; return needR ? resamp(a, fs) : a; }) };
}

const ch2d = ([r, g, b]) => ({ e1: mk(N, (i)=>(g[i]-b[i])*SQRT1_2), e2: mk(N, (i)=>(-2*r[i]+g[i]+b[i])*ISQ6), luma: mk(N, (i)=>(r[i]+g[i]+b[i])*ISQ3) });

function vCos(u, v, absM = false) {
  let r=0, im=0, nu=0, nv=0;
  for (let i=0; i<u.length; i++) { const [ur, ui]=u[i], [vr, vi]=v[i]; r+=ur*vr+ui*vi; im+=ui*vr-ur*vi; nu+=ur*ur+ui*ui; nv+=vr*vr+vi*vi; }
  return (absM ? hypot(r, im) : r)/max(sqrt(nu)*sqrt(nv), 1e-30);
}

function subBg(rois, bN) {
  const kL=max(1, floor(b2k(42, S))), kF=min(511, ceil(b2k(210, S))), kH=min(511, ceil(b2k(360, S)));
  const spC=[], pwC=[], flC=[];
  for (let c=0; c<3; c++) {
    const b=bN[c], mb=sum(b)/N, sp=rfft(mk(N, (i)=>b[i]-mb), S, 512), p=pw(sp);
    spC.push(sp); pwC.push(p); flC.push(max(med(p.subarray(kL, kF+1)), 1e-30));
  }
  const keep=new Uint8Array(513); let anyK=false, bestC=0, bestPk=0;
  for (let k=kL; k<=kH; k++) {
    let mR=0;
    for (let c=0; c<3; c++) { const rc=pwC[c][k]/flC[c]; if (rc>mR) mR=rc; if (k<=kF && rc>bestPk) { bestPk=rc; bestC=c; } }
    if (mR>=10) { keep[k]=1; anyK=true; if (mR>=12) { if (k>kL) keep[k-1]=1; if (k<kH) keep[k+1]=1; } }
  }
  const refs=[], synth=(sp) => {
    const bR=new F(S), bI=new F(S); for (let k=kL; k<=kH; k++) if (keep[k]) { bR[k]=sp.re[k]; bI[k]=-sp.im[k]; }
    const inv=fftC(bR, bI, S); return mk(N, (i)=>inv.re[i]/512);
  };
  if (anyK) {
    const mw=synth(spC[bestC]); if (dot(mw, mw)/N>1e-11) refs.push(mw);
    for (let c=0; c<3; c++) if (c!==bestC) {
      let mx=0; for (let k=kL; k<=kF; k++) mx=max(mx, pwC[c][k]/flC[c]);
      if (mx>=14) { const wc=synth(spC[c]); if (dot(wc, wc)/N>1e-11) refs.push(wc); }
    }
  }
  const ortho=[];
  for (const ref of refs) {
    const cur=F.from(ref); for (const [p, pe] of ortho) { const pr=dot(cur, p)/pe; for (let i=0; i<N; i++) cur[i]-=pr*p[i]; }
    const ec=dot(cur, cur); if (ec/N>1e-11) ortho.push([cur, ec]);
  }
  return rois.map((roi) => roi.map((ch) => {
    const x=F.from(ch); for (const [rf, re] of ortho) { const bt=max(-6, min(6, dot(x, rf)/re)); for (let i=0; i<N; i++) x[i]-=bt*rf[i]; } return x;
  }));
}

const REQ = [
  "bpm", "amp",
  ..."bpm slope_bpm_s chrom_amp snr lsnr sub_agree sub_snr_2nd plv8 ecoh8 a_nb h34 max_q_crest rho_chrom illum_snr a_norm zp_norm angle_deg c_pair min_pair_snr third_roi_snr third_amp_ratio third_cos min_chrom_cos min_rgb_cos bg_snr bg_coh_raw bg_coh_post bg_eta rival_snr".split(" ").map((k)=>"d7_"+k),
  ..."roundness sub55_ratio rival_twin_ratio bg_peak_snr bg_peak_bpm bg_lag_s".split(" ").map((k)=>"d8_"+k),
];

export function extractD8Evidence(rgb, options = {}) {
  const { fs = FS, bgRgb = null, allowDechirp: dc = true, allowBgRetime = true } = options || {};
  const { cRgb, cBg } = prep(rgb, fs, bgRgb);
  const avg3 = (rs) => [0, 1, 2].map((c) => mk(N, (t) => (rs[0][c][t]+rs[1][c][t]+rs[2][c][t])/3));
  const relN = (s) => { const b=mMean(s, 45); return mk(N, (t)=>s[t]/max(b[t], 1)-1); };
  const mRgb=avg3(cRgb), amp=stdP(pos4(mRgb[0], mRgb[1], mRgb[2])), rR=cRgb.map((r)=>r.map(relN)), rM=mRgb.map(relN), bgP=cBg!==null;

  let bN=null, d8Lag=0, d8PkSnr=0, d8PkBpm=0;
  if (bgP) {
    const bNR=cBg.map(relN); let pwBg=pwHann3(bNR, 215); bN=bNR;
    if (allowBgRetime) {
      const kWL=ceil(b2k(55, S)), kWH=floor(b2k(165, S)), fl=pwBg.map((p)=>max(med(p.subarray(24, 120)), 1e-18));
      let bestJS=0, bestJK=kWL;
      for (let k=kWL; k<=kWH; k++) { const js=pwBg[0][k]/fl[0]+pwBg[1][k]/fl[1]+pwBg[2][k]/fl[2]; if (js>bestJS) { bestJS=js; bestJK=k; } }
      if (bestJS>=42) {
        const wBpm=k2b(bestJK, S), basW=cBas(N, wBpm/60); let tR=0, tI=0;
        for (let c=0; c<3; c++) { const [fr, fi]=dft(rM[c], basW), [wr, wi]=dft(bNR[c], basW); tR+=fr*wr+fi*wi; tI+=fi*wr-fr*wi; }
        if (hypot(tR, tI)>1e-30) { d8Lag=atan2(tI, tR)/((TAU*wBpm)/60); bN=cBg.map((ch)=>relN(shiftLin(ch, d8Lag, FS))); pwBg=pwHann3(bN, 215); }
      }
    }
    const kLL=ceil(b2k(42, S)), kLH=floor(b2k(180, S));
    for (let c=0; c<3; c++) {
      const pC=pwBg[c], flC=max(med(pC.subarray(24, 104)), 1e-18); let pkK=kLL, pkV=pC[kLL];
      for (let k=kLL+1; k<=kLH; k++) if (pC[k]>pkV) { pkV=pC[k]; pkK=k; }
      const snrC=pkV/flC; if (snrC>d8PkSnr) { d8PkSnr=snrC; d8PkBpm=k2b(pkK, S); }
    }
  }

  const cR=bN?subBg(rR, bN):rR, cM=bN?avg3(cR):rM, { e1: e1M, e2: e2M, luma: lM }=ch2d(cM), cAmp=hypot(stdP(e1M), stdP(e2M));
  if (amp<1e-4 && cAmp<1e-5) {
    const z={}; for (const k of REQ) z[k]=0;
    return frz({ ...z, amp, d7_third_cos: 1, d7_bg_eta: 1, d7_bg_present: bgP, d8_bg_peak_snr: d8PkSnr, d8_bg_peak_bpm: d8PkBpm, d8_bg_lag_s: d8Lag });
  }

  const k42=floor(b2k(42, S)), k55=ceil(b2k(55, S)), k165=floor(b2k(165, S)), k180=ceil(b2k(180, S));
  const k50=floor(b2k(50, 512)), k170=ceil(b2k(170, 512)), subC=[5, 7.5, 10, 12.5, 15], subB=new F(5), s1A=[], s2A=[];
  for (let i=0; i<5; i++) {
    const s=i*75, [s1, s2]=rfftPair(winC(e1M.subarray(s, s+300)), winC(e2M.subarray(s, s+300)), 512, 54);
    s1A.push(s1); s2A.push(s2); subB[i]=pkBpm(pw(s1, s2), k50, k170, 512).bpm;
  }

  let rEst=0;
  if (dc) {
    const sls=[];
    for (let i=0; i<5; i++) for (let j=i+1; j<5; j++) { const sl=(subB[j]-subB[i])/(2.5*(j-i)); if (abs(sl)<=1.5) sls.push(sl); }
    if (sls.length) {
      const rC=max(-1.2, min(1.2, med(sls))), ic=med(subC.map((tc, i)=>subB[i]-rC*(tc-10)));
      if (subC.filter((tc, i)=>abs(subB[i]-(ic+rC*(tc-10)))<=8).length>=3) rEst=rC;
    }
  }

  const [se10, se20]=rfftPair(winC(e1M), winC(e2M), S, 215), pw0=pw(se10, se20), pk0=pkBpm(pw0, k55, k165, S);
  let rB=0, bpm=pk0.bpm, pwB=pw0;
  if (dc && abs(rEst)>=.15) {
    const pwR=pw(dch(e1M, rEst).sp, dch(e2M, rEst).sp), pkr=pkBpm(pwR, k55, k165, S);
    if (pkr.power>pk0.power*1.02) { rB=rEst; bpm=pkr.bpm; pwB=pwR; }
  }
  const snr1k=(p, b=bpm)=>sSnr(p, b, S);
  if (bpm>=110 && .5*bpm>=55) {
    const hb=.5*bpm, kHL=max(k55, floor(b2k(hb-3, S))), kHH=min(k165, ceil(b2k(hb+3, S)));
    const kFL=max(k55, floor(b2k(bpm-3, S))), kFH=min(k165, ceil(b2k(bpm+3, S)));
    if (snr1k(pwB, hb)>=12 && maxIn(pwB, kHL, kHH)>=.35*maxIn(pwB, kFL, kFH)) bpm=pkBpm(pwB, kHL, kHH, S).bpm;
  }

  const fHz=bpm/60, invW2=2/sum(hann(N)), bas=cBas(N, fHz, rB), z1=dft(e1M, bas), z2=dft(e2M, bas);
  const d8Round=(2*abs(z1[1]*z2[0]-z1[0]*z2[1]))/max(p2c(z1)+p2c(z2), 1e-30);
  let d8Sub55=0; const sub55H=.5*bpm;
  if (sub55H<55) {
    const kShL=max(1, ceil(b2k(sub55H-3, S))), kShH=min(215, floor(b2k(sub55H+3, S)));
    const kSrL=max(1, ceil(b2k(bpm-3, S))), kSrH=min(215, floor(b2k(bpm+3, S)));
    if (kShL<=kShH && kSrL<=kSrH) d8Sub55=maxIn(pwB, kShL, kShH)/max(maxIn(pwB, kSrL, kSrH), 1e-30);
  }

  const a1=hypot(...z1), a2=hypot(...z2), rAbs=max(a1, a2);
  let u1=1, u2=0, ang=0;
  if (rAbs>1e-15) {
    const rz=a1>=a2?z1:z2, pR=rz[0]/rAbs, pI=rz[1]/rAbs, r1=z1[0]*pR+z1[1]*pI, r2=z2[0]*pR+z2[1]*pI, rn=hypot(r1, r2)||1;
    u1=r1/rn; u2=r2/rn; let d=(atan2(u2, u1)*(180/PI))%180; if (d<0) d+=180; ang=d>=180?0:d;
  }

  const sigM=linC(u1, e1M, u2, e2M);
  const pwSig=rB===0 ? mk(216, (k)=>(u1*se10.re[k]+u2*se20.re[k])**2+(u1*se10.im[k]+u2*se20.im[k])**2) : dch(sigM, rB).pw;
  const snr=snr1k(pwSig), lsnr=sSnr(pwSig, bpm, S, max(42, bpm-28), min(180, bpm+28), 4, 8);

  let rK=-1, rP=-1, riv=0, d8Twin=0;
  for (let k=k55; k<=k165; k++) { const bk=k2b(k, S); if (abs(bk-bpm)>12 && abs(bk-2*bpm)>12 && abs(bk-.5*bpm)>12 && pwB[k]>rP) { rP=pwB[k]; rK=k; } }
  if (rK>=0) {
    const rb=k2b(rK, S), fb=[];
    for (let k=k42; k<=k180; k++) { const bk=k2b(k, S); if (abs(bk-bpm)>10 && abs(bk-rb)>10 && abs(bk-2*bpm)>10) fb.push(pwB[k]); }
    riv=pwB[rK]/max(fb.length?med(fb):1e-18, 1e-18);
    const twinB=2*bpm-rb;
    if (twinB>=30 && twinB<=360) { const kTL=max(1, ceil(b2k(twinB-3, S))), kTH=min(215, floor(b2k(twinB+3, S))); if (kTL<=kTH) d8Twin=maxIn(pwB, kTL, kTH)/max(pwB[rK], 1e-30); }
  }

  let sAg=0; const subS=new F(5), pw1d=new F(55);
  for (let i=0; i<5; i++) {
    const fE=bpm+rB*(subC[i]-10), s1=s1A[i], s2=s2A[i];
    for (let k=0; k<55; k++) pw1d[k]=(u1*s1.re[k]+u2*s2.re[k])**2+(u1*s1.im[k]+u2*s2.im[k])**2;
    if (abs(pkBpm(pw1d, k50, k170, 512).bpm-fE)<=6.5) sAg++;
    subS[i]=sSnr(pw1d, fE, 512, 42, 180, 5.5, 12);
  }
  const s2=subS.sort()[1], wSeg=hann(75), alCh=PI*(rB/60), zsR=new F(8), zsI=new F(8), mg8=new F(8);
  let plvR=0, plvI=0, sCR=0, sCI=0, sCE=0;
  for (let k=0; k<8; k++) {
    const s0=k*75, ms=sum(sigM.subarray(s0, s0+75))/75; let ar=0, ai=0;
    for (let j=0; j<75; j++) { const tc=(s0+j)/FS-10, a=-(TAU*fHz*tc+alCh*tc*tc), v=(sigM[s0+j]-ms)*wSeg[j]; ar+=v*cos(a); ai+=v*sin(a); }
    zsR[k]=ar; zsI[k]=ai; mg8[k]=hypot(ar, ai); const im=1/max(mg8[k], 1e-15); plvR+=ar*im; plvI+=ai*im;
  }
  const plv8=hypot(plvR, plvI)/8, cap=max(2*med(mg8), 1e-15);
  for (let k=0; k<8; k++) { const sc=mg8[k]>cap?cap/mg8[k]:1, cr=zsR[k]*sc, ci=zsI[k]*sc; sCR+=cr; sCI+=ci; sCE+=cr*cr+ci*ci; }
  const ecoh8=(sCR*sCR+sCI*sCI)/max(8*sCE, 1e-30), aNb=snr>=10 && sAg>=3 ? nbAcf(sigM, bpm, rB) : 0;
  const h34=rB===0 && 3*fHz<14.5 ? (p2c(dft(sigM, cBas(N, 3*fHz)))+(4*fHz<14.5?p2c(dft(sigM, cBas(N, 4*fHz))):0))/max(p2c(dft(sigM, bas)), 1e-30) : 0;
  const mCr=max(qCr(cM[0]), qCr(cM[1]), qCr(cM[2]), qCr(e1M), qCr(e2M));

  const rgbV=(cs)=>cs.map((c)=>dft(c, bas).map((v)=>v*invW2));
  const perpV=(zv)=>{ const ir=(zv[0][0]+zv[1][0]+zv[2][0])*ISQ3, ii=(zv[0][1]+zv[1][1]+zv[2][1])*ISQ3; return zv.map(([r, i])=>[r-ir*ISQ3, i-ii*ISQ3]); };
  const n2=(zv)=>zv.reduce((a, z)=>a+p2c(z), 0), zM=rgbV(cM), aN2=n2(zM), zpN2=n2(perpV(zM)), aN=sqrt(aN2), zpN=sqrt(zpN2), rho=zpN2/max(aN2, 1e-30);
  const zR=cR.map(rgbV), zpR=zR.map(perpV), sR=cR.map((nr)=>{ const { e1, e2 }=ch2d(nr); return linC(u1, e1, u2, e2); }), pr=sR.map((sr)=>dft(sr, bas));

  let pwRois, pwIll;
  if (rB===0) {
    const [sp0, sp1]=rfftPair(winC(sR[0]), winC(sR[1]), S, 105), [sp2, spi]=rfftPair(winC(sR[2]), winC(lM), S, 105);
    pwRois=[pw(sp0), pw(sp1), pw(sp2)]; pwIll=pw(spi);
  } else { pwRois=sR.map((sr)=>dch(sr, rB, S, 105).pw); pwIll=dch(lM, rB, S, 105).pw; }
  const iSnr=snr1k(pwIll), rSnrs=pwRois.map((p)=>snr1k(p));

  let bestSc=-Infinity, bi=0, bj=1, bk=2, cP=0, mpS=0;
  for (const [i, j, k] of [[0, 1, 2], [0, 2, 1], [1, 2, 0]]) {
    const sr=pr[i][0]+pr[j][0], si=pr[i][1]+pr[j][1], cij=(sr*sr+si*si)/max(2*(p2c(pr[i])+p2c(pr[j])), 1e-30), ms=min(rSnrs[i], rSnrs[j]), sc=cij*min(1, ms/6);
    if (sc>bestSc) { bestSc=sc; bi=i; bj=j; bk=k; cP=cij; mpS=ms; }
  }
  const absP=pr.map(([r, i])=>hypot(r, i)), pSR=pr[bi][0]+pr[bj][0], pSI=pr[bi][1]+pr[bj][1];
  const tC=(pr[bk][0]*pSR+pr[bk][1]*pSI)/max(absP[bk]*hypot(pSR, pSI), 1e-30);
  let strong=[0, 1, 2].filter((r)=>rSnrs[r]>=6 && absP[r]>=.35*max(absP[bi], absP[bj]));
  if (strong.length<2) strong=[bi, bj];
  let mRC=Infinity, mCC=Infinity;
  for (let a=0; a<strong.length; a++) for (let b=a+1; b<strong.length; b++) { mRC=min(mRC, vCos(zR[strong[a]], zR[strong[b]])); mCC=min(mCC, vCos(zpR[strong[a]], zpR[strong[b]])); }

  let bS=0, bCR=0, bCP=0, bE=1;
  if (bN) {
    const { e1: b1, e2: b2, luma: bl }=ch2d(bN);
    const bPws=rB===0 ? pwHann3([b1, b2, bl], 105) : [b1, b2, bl].map((s)=>dch(s, rB, S, 105).pw);
    bS=max(snr1k(bPws[0]), snr1k(bPws[1]), snr1k(bPws[2]));
    const zBg=rgbV(bN), zRaw=rgbV(rM); bCR=vCos(zRaw, zBg, true); bCP=vCos(zM, zBg, true); bE=aN/max(sqrt(n2(zRaw)), 1e-15);
  }

  const vals=[bpm, amp, bpm, rB, cAmp, snr, lsnr, sAg, s2, plv8, ecoh8, aNb, h34, mCr, rho, iSnr, aN, zpN, ang, cP, mpS, rSnrs[bk], absP[bk]/max(.5*(absP[bi]+absP[bj]), 1e-15), tC, mCC, mRC, bS, bCR, bCP, bE, riv, d8Round, d8Sub55, d8Twin, d8PkSnr, d8PkBpm, d8Lag];
  const out={ d7_bg_present: bgP }; REQ.forEach((k, i)=>(out[k]=vals[i])); return frz(out);
}

const VETO50 = new Set("bvp:illum_flicker bvp:turning_hue bvp:dual_oscillator_spoof bvp:luma_dominant_source bvp:anti_luma_screen bvp:amp_nonphys bvp:nonphys_angle spec:sub55_fundamental temp:codec_sawtooth temp:dechirp_unsteady temp:two_roi_unsteady roi:third_antiphase roi:rgb_antiphase".split(" "));
const failInt = (r) => frz({ accepted: false, bpm: null, score: 0, reason: r, failReasons: frz([r]), axes: frz({ integrity: false, bg: false, spec: false, temp: false, bvp: false, roi: false }) });

export function evaluateD8(ev, options = {}) {
  if (!ev || typeof ev !== "object") return failInt("nonfinite");
  for (const k of REQ) if (!isFin(ev[k])) return failInt("nonfinite");
  for (const [k, v] of Object.entries(ev)) if (k==="d7_bg_present" ? typeof v!=="boolean" : !isFin(v)) return failInt("nonfinite");
  if (!(ev.d7_chrom_amp>=1e-5 || ev.amp>=1e-4)) return failInt("flat");
  if (!(ev.d7_bpm>=55 && ev.d7_bpm<=165)) return failInt("out_of_band");

  const off=new Set(options?.disable||[]), on=(k)=>!off.has(k);
  const bgP=Boolean(ev.d7_bg_present), se=on("screen_envelope"), tc=on("temporal_coherence"), rc=on("roi_rgb_consistency"), pr=on("pair_roi_2of3");
  const [bpm, slope, , snr, lsnr, sa, s2, plv, ec, anb, h34, cr, rho, isnr, an, zp, ang, cp, mps, , thirdAmp, , mcc, mrc, bgs, bgr, bgp, bge, riv, round, sub55, twin, bgPkS, bgPkB] = REQ.slice(2).map((k)=>ev[k]);

  const bgVet=bgP && on("bg_veto") && ((bgs>=14 && bgp>=.72) || (bgs>=14 && bgr>=.7 && bge<.35));
  const sameW=abs(bpm-bgPkB)<=8, octW=min(abs(bpm-.5*bgPkB), abs(bpm-2*bgPkB))<=3;
  const bgRes=bgP && on("bg_residual_veto") && ((bgPkS>=14 && (sameW||octW)) || (bgPkS>=8 && sameW && bge<.8));

  const terms=[snr/12, lsnr/6, sa/4, s2/3.5, rho/.04];
  if (tc) terms.push(plv/.78, ec/.68, max(0, anb)/.48);
  if (pr) terms.push(cp/.82, mps/4.5); else terms.push((ev.c_roi||0)/.7, (ev.roi_med_snr||0)/6);
  if (rc) terms.push(max(0, mcc)/.58);
  if (on("codec_sawtooth")) terms.push(2.98/max(cr, 1e-6));

  const coreOn=on("unconditional_limits")||!bgP, rivEx=on("rsa_twin_exempt") && twin>=.25;
  const fails=[], chk=(c, r)=>c&&fails.push(r);
  chk(bgVet, "bg:ambient_coherent"); chk(bgRes, "bg:wall_residual_or_harmonic");
  chk(!(snr>=12), "spec:low_snr"); chk(!(lsnr>=6), "spec:broad_sidelobes"); chk(on("sub55_harmonic") && sub55>1, "spec:sub55_fundamental");
  chk(!(sa>=4), "temp:subwindow_disagree"); chk(!(s2>=3.5), "temp:subwindow_weak");
  chk(tc && (!(plv>=.78)||!(ec>=.68)), "temp:phase_incoherent"); chk(tc && !(anb>=.48), "temp:short_coherence");
  chk(on("thin_dechirp") && abs(slope)>=.35 && ec<.92, "temp:dechirp_unsteady");
  chk(on("thin_two_roi") && thirdAmp<.35 && !(plv>=.9 && ec>=.8 && anb>=.75), "temp:two_roi_unsteady");
  chk(on("codec_sawtooth") && (cr>2.98||(h34>.14 && snr>=35)), "temp:codec_sawtooth");
  chk(!(rho>=.04), "bvp:illumination_axis"); chk(on("illum_flicker") && rho<.13 && isnr>=55, "bvp:illum_flicker");
  chk(on("turning_hue") && round>.7, "bvp:turning_hue"); chk(!on("legacy_cos_bvp2") && !(ev.cos_bvp2>=.82), "bvp:legacy_cos_bvp2");
  chk(on("angle_cone") && ang>142 && ang<178, "bvp:nonphys_angle");
  chk(coreOn && se && riv>=25 && snr>=150 && !rivEx, "bvp:dual_oscillator_spoof");
  chk(coreOn && se && isnr>1.05*snr && isnr>=1500 && an>=.007, "bvp:luma_dominant_source");
  chk(coreOn && se && rho>.62 && zp>=.004, "bvp:anti_luma_screen");
  chk(coreOn && se && (zp>.0056||an>.012), "bvp:amp_nonphys");
  chk(!coreOn && se && (zp>.015||an>.025), "bvp:amp_extreme");
  chk(pr && (!(cp>=.82)||!(mps>=4.5)), "roi:pair_incoherent"); chk(!pr && (!(ev.c_roi>=.7)||!(ev.roi_med_snr>=6)), "roi:legacy_c_roi");
  chk(rc && !(mcc>=.58), "roi:chrom_inconsistent"); chk(rc && mrc<.45 && isnr>=12, "roi:rgb_antiphase");

  const ok=!fails.length, reason=ok?"ok":fails[0], raw=terms.length?min(...terms):0;
  let score=ok ? max(raw, 1) : (bgVet||bgRes||/^(bvp:|temp:(codec|dechirp|two_roi)|spec:sub55|roi:(third|rgb))/.test(reason) ? min(raw, .999) : raw);
  if (!ok) { if (bgVet||bgRes) score=min(score, .1); else if (VETO50.has(reason)) score=min(score, .5); }
  const ax=(p)=>!fails.some((r)=>r.startsWith(p));
  return frz({ accepted: ok, bpm: ok?bpm:null, score, reason, failReasons: frz(fails), axes: frz({ integrity: true, bg: ax("bg:"), spec: ax("spec:"), temp: ax("temp:"), bvp: ax("bvp:"), roi: ax("roi:") }) });
}

export function runD8Guard(rgb, options = {}) {
  const evidence = extractD8Evidence(rgb, options);
  return frz({ ...evaluateD8(evidence, options), evidence });
}
