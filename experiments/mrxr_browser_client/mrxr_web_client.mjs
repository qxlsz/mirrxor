/** MRXR v1 Zero-Dependency Browser ROI-Tile Client (pure Web APIs only). */
const U8=Uint8Array,isA=Array.isArray,isI=Number.isInteger,frz=Object.freeze,isS=v=>typeof v==='string';
export const MRXR_MIME='application/vnd.mirrxor.roi+deflate',MRXR_MAGIC=new U8([77,82,88,82]);
export const MRXR_VERSION=1,MAX_FRAMES=1800,MAX_KEYFRAME_INTERVAL=60,MAX_MRXR_BYTES=16<<20;
export const FLAG_SRGB=1,FLAG_AE_LOCKED=4,FLAG_AWB_LOCKED=8;
export const TILE_NAMES=frz(['forehead','left_cheek','right_cheek','bg_ref']);
export const STATES=frz({IDLE:'idle',RECORDING_LOCAL_ONLY:'recording_local_only',CONSENT_PREVIEW:'consent_preview',UPLOADED_EPHEMERAL:'uploaded_ephemeral',VERIFIED_NUKED:'verified_nuked'});
const {IDLE,RECORDING_LOCAL_ONLY:REC,CONSENT_PREVIEW:PREV,UPLOADED_EPHEMERAL:UP,VERIFIED_NUKED:NUKED}=STATES;
const mkP=(id,name,d)=>{
  const tiles=frz(d.map(([width,height],i)=>({name:TILE_NAMES[i],width,height,pixels:width*height})));
  const px=tiles.reduce((a,t)=>a+t.pixels,0);
  return frz({id,name,tiles,pixelsPerFrame:px,bytesPerFrame:px*3});
};
export const PROFILES=frz({1:mkP(1,'Profile A',[[64,32],[32,32],[32,32],[32,16]]),2:mkP(2,'Profile B',[[32,16],[24,24],[24,24],[16,16]])});
export class MrxrClientError extends Error{constructor(code,message){super(message);this.name='MrxrClientError';this.code=code;}}

const F=(c,m=c)=>{throw new MrxrClientError(c,m);};
const TE=new TextEncoder(),H32=/^[0-9a-f]{32}$/,H64=/^[0-9a-f]{64}$/,LB=new Set(['127.0.0.1','::1','[::1]','localhost']);
const X25={name:'X25519'},ED={name:'Ed25519'},AES={name:'AES-GCM',length:256},PFX='mirrxor/v2/';
const ED_P=(1n<<255n)-19n,ED_L=(1n<<252n)+27742317777372353535851937790883648493n;
const ED_SM=new Set(['00'.repeat(32),`01${'00'.repeat(31)}`,`ec${'ff'.repeat(30)}7f`,'c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a','26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05']);
const CRC=Uint32Array.from({length:256},(_,i)=>{let c=i;for(let k=8;k--;)c=c&1?0xedb88320^(c>>>1):c>>>1;return c>>>0;});
export const crc32=(b,s=0,e=b.length)=>{let c=-1;for(let i=s;i<e;i++)c=CRC[(c^b[i])&255]^(c>>>8);return(c^-1)>>>0;};
const inR=(v,lo,hi)=>isI(v)&&v>=lo&&v<=hi;
const u8=v=>v instanceof U8?v:ArrayBuffer.isView(v)?new U8(v.buffer,v.byteOffset,v.byteLength):v instanceof ArrayBuffer?new U8(v):F('INVALID_INPUT');
const dv=b=>new DataView(b.buffer,b.byteOffset,b.byteLength);
export const bytesToHex=b=>Array.from(u8(b),x=>x.toString(16).padStart(2,'0')).join('');
export const hexToBytes=(h,n=null)=>(!isS(h)||h.length%2||!/^[0-9a-fA-F]*$/.test(h)||(n!==null&&h.length!==n*2))?F('INVALID_HEX'):U8.from({length:h.length/2},(_,i)=>parseInt(h.slice(i*2,i*2+2),16));
const k32=v=>{const b=isS(v)?hexToBytes(v,32):u8(v);return b.byteLength===32?b:F('INVALID_KEY');};
const eq=(a,b)=>isS(a)&&isS(b)&&a.length===b.length&&![...a].reduce((d,_,i)=>d|(a.charCodeAt(i)^b.charCodeAt(i)),0);
const b64e=b=>btoa(String.fromCharCode(...b)).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'');
const cat=ps=>{const o=new U8(ps.reduce((a,p)=>a+p.byteLength,0));let k=0;for(const p of ps){o.set(p,k);k+=p.byteLength;}return o;};
const leBI=b=>b.reduceRight((v,x)=>(v<<8n)|BigInt(x),0n);
const rnd=(c,n)=>c.getRandomValues(new U8(n));
const imp=(s,raw,alg,us)=>s.importKey('raw',raw,alg,false,us);
const hkAes=async(s,ikm,salt,info)=>s.deriveKey({name:'HKDF',hash:'SHA-256',salt,info},await imp(s,ikm,'HKDF',['deriveKey']),AES,false,['encrypt']);
const gcm=(s,k,iv,aad,pt)=>s.encrypt({name:'AES-GCM',iv,additionalData:TE.encode(aad),tagLength:128},k,pt).then(b=>new U8(b));
const b64uDec=t=>{
  if(!isS(t)||!t.length||!/^[A-Za-z0-9_-]+$/.test(t)||t.length%4===1)F('INVALID_RECEIPT');
  const raw=U8.from(atob(t.replace(/-/g,'+').replace(/_/g,'/')+'='.repeat((4-(t.length%4))%4)),c=>c.charCodeAt(0));
  return b64e(raw)===t?raw:F('INVALID_RECEIPT');
};

export async function assertBrowserCapabilities(env=globalThis){
  const {CompressionStream:CS,DecompressionStream:DS,crypto:c}=env||{},s=c?.subtle;
  if(typeof CS!=='function'||typeof DS!=='function')F('UNSUPPORTED_BROWSER','CompressionStream');
  try{new CS('deflate-raw');new DS('deflate-raw');}catch(e){F('UNSUPPORTED_BROWSER',e.message);}
  if(typeof c?.getRandomValues!=='function'||!s)F('UNSUPPORTED_BROWSER','WebCrypto');
  try{
    const z=new U8(32),x=await s.generateKey(X25,true,['deriveBits']);
    if((await s.deriveBits({...X25,public:x.publicKey},x.privateKey,256)).byteLength!==32)throw 0;
    const e=await s.generateKey(ED,true,['sign','verify']);
    if(!(await s.verify(ED,e.publicKey,await s.sign(ED,e.privateKey,z),z)))throw 0;
    await hkAes(s,z,z,z);
  }catch(e){F('UNSUPPORTED_BROWSER',`WebCrypto:${e?.message||e}`);}
  return {ok:true,deflateRaw:true,x25519:true,ed25519:true,aesGcm:true};
}

const ov=(a,b)=>a[0]<b[0]+b[2]&&a[0]+a[2]>b[0]&&a[1]<b[1]+b[3]&&a[1]+a[3]>b[1];
export function evaluateRoiHygiene({roiRectsNorm:rr}){
  if(!isA(rr)||rr.length!==4||rr.some(r=>!isA(r)||r.length!==4||!r.every(v=>inR(v,0,65535))||!r[2]||!r[3]||r[0]+r[2]>65535||r[1]+r[3]>65535))return{ok:false,reasons:['invalid_roi_rects']};
  const ns=rr.map(r=>r.map(v=>v/65535)),[fh,lc,rc,bg]=ns,rs=[];
  if(fh[1]+fh[3]>.38)rs.push('forehead_periocular_bleed');
  if(lc[1]<.46||rc[1]<.46)rs.push('cheek_periocular_bleed');
  if(lc[1]+lc[3]>.68||rc[1]+rc[3]>.68)rs.push('cheek_oral_bleed');
  if(lc[0]+lc[2]>.48||rc[0]<.52)rs.push('cheek_nasal_bleed');
  for(let i=0;i<3;i++)if(ov(ns[i],bg))rs.push(`bg_overlaps_${TILE_NAMES[i]}`);
  if(ov(bg,[.2,.38,.6,.08]))rs.push('bg_periocular_bleed');
  if(ov(bg,[.2,.68,.6,.2]))rs.push('bg_oral_bleed');
  if(ov(bg,[.45,.38,.1,.5]))rs.push('bg_nasal_bleed');
  return{ok:!rs.length,reasons:rs};
}

export function packRoiTilesToFrameBytes(tiles,pid=2){
  const sp=PROFILES[pid]||F('INVALID_PROFILE'),out=new U8(sp.bytesPerFrame);
  let o=0;
  for(const{name,pixels:n}of sp.tiles){
    const s=tiles?.[name]||F('INVALID_TILES');
    if(s.r&&s.g&&s.b)[s.r,s.g,s.b].forEach((p,c)=>{const b=u8(p);if(b.length!==n)F('INVALID_TILES');out.set(b,o+c*n);});
    else if(s.rgba||s.data||s.rgb){const st=s.rgba||s.data?4:3,b=u8(s.rgba||s.data||s.rgb);if(b.length!==n*st)F('INVALID_TILES');for(let i=0;i<n;i++)for(let c=0;c<3;c++)out[o+c*n+i]=b[i*st+c];}
    else F('INVALID_TILES');
    o+=3*n;
  }
  return out;
}

async function pipe(C,b,lim=Infinity){
  if(typeof C!=='function')F('UNSUPPORTED_BROWSER');
  const st=new C('deflate-raw'),w=st.writable.getWriter(),r=st.readable.getReader();
  const wp=w.write(u8(b)).then(()=>w.close()).catch(e=>e),ps=[];
  let tot=0;
  try{for(let x=await r.read();!x.done;x=await r.read()){if((tot+=x.value.byteLength)>lim){await r.cancel().catch(()=>{});F('DECOMPRESSION_BOMB');}ps.push(x.value);}}
  catch(e){if(e instanceof MrxrClientError)throw e;F('CORRUPT_DEFLATE',e.message);}
  finally{r.releaseLock();}
  return(await wp)instanceof Error?F('CORRUPT_DEFLATE'):cat(ps);
}
export const deflateRawWeb=(b,env=globalThis)=>pipe(env?.CompressionStream,b);
export const inflateRawWebBounded=async(b,len,env=globalThis)=>{const o=await pipe(env?.DecompressionStream,b,len);return o.byteLength===len?o:F('SIZE_MISMATCH');};

export async function encodeMrxrWeb({profile:p=2,flags:fl=1,keyframeInterval:kf=60,nominalFpsMilli:fps=3e4,telemetry:tel,pixels,env=globalThis}){
  const sp=PROFILES[p]||F('INVALID_PROFILE'),bpf=sp.bytesPerFrame,flat=u8(pixels);
  if(!inR(fl,0,255)||!(fl&1)||(fl&240))F('INVALID_FLAGS');
  if(!isA(tel)||!inR(tel.length,1,MAX_FRAMES)||!inR(kf,1,60)||!inR(fps,15e3,6e4))F('INVALID_INPUT');
  const fc=tel.length,cc=Math.ceil(fc/kf);
  if(cc>30||flat.byteLength!==fc*bpf)F('INVALID_PIXELS');
  for(let f=0,pv=-1;f<fc;f++){
    const e=tel[f];
    if(!e||!inR(e.ptsUs,0,12e7)||(f?e.ptsUs<=pv:e.ptsUs))F('INVALID_PTS');
    if(!evaluateRoiHygiene(e).ok)F('INVALID_ROI_RECTS');
    if(!isA(e.skinFracMilli)||e.skinFracMilli.length!==3||e.skinFracMilli.some(v=>!inR(v,0,1e3))||!inR(e.clipFracMilli,0,1e3)||!inR(e.motionPxDeci,0,65535)||!inR(e.aeStepFlag,0,1)||!inR(e.awbStepFlag,0,1))F('INVALID_TELEMETRY');
    pv=e.ptsUs;
  }
  const hdr=new U8(24),hv=dv(hdr),ps=[hdr],sc=new U8(kf*(48+bpf));
  hdr.set(MRXR_MAGIC);hdr.set([1,p,fl,kf],4);
  [fc,fps,cc].forEach((v,i)=>hv.setUint32(8+i*4,v,true));hv.setUint32(20,crc32(hdr,0,20),true);
  for(let c=0,tot=24;c<cc;c++){
    const s=c*kf,fic=Math.min(kf,fc-s),tb=fic*48,raw=sc.subarray(0,tb+fic*bpf),rv=dv(raw);
    for(let lf=0;lf<fic;lf++){
      const e=tel[s+lf],o=lf*48;rv.setUint32(o,e.ptsUs,true);
      [...e.roiRectsNorm.flat(),...e.skinFracMilli,e.clipFracMilli,e.motionPxDeci].forEach((v,i)=>rv.setUint16(o+4+i*2,v,true));
      rv.setUint8(o+46,e.aeStepFlag);rv.setUint8(o+47,e.awbStepFlag);
    }
    raw.set(flat.subarray(s*bpf,(s+1)*bpf),tb);
    for(let lf=1;lf<fic;lf++)for(let i=0,cur=(s+lf)*bpf,dst=tb+lf*bpf;i<bpf;i++){const d=(flat[cur+i]-flat[cur-bpf+i])&255;raw[dst+i]=d<128?d<<1:((256-d)<<1)-1;}
    const comp=await deflateRawWeb(raw,env),ch=new U8(16),cv=dv(ch);
    cv.setUint32(0,c,true);cv.setUint16(4,fic,true);cv.setUint32(8,comp.byteLength,true);cv.setUint32(12,crc32(raw),true);
    if((tot+=16+comp.byteLength)>MAX_MRXR_BYTES)F('PAYLOAD_TOO_LARGE');
    ps.push(ch,comp);
  }
  sc.fill(0);return cat(ps);
}

export const sha256HexWeb=async(b,env=globalThis)=>bytesToHex(new U8(await(env?.crypto?.subtle||F('UNSUPPORTED_BROWSER')).digest('SHA-256',u8(b))));

async function x25519Eph(s,pubB){
  let eph,sh;
  try{eph=await s.generateKey(X25,true,['deriveBits']);sh=new U8(await s.deriveBits({...X25,public:await imp(s,pubB,X25,[])},eph.privateKey,256));}
  catch(e){F('INVALID_KEY',e.message);}
  if(sh.length!==32||sh.every(v=>!v)){sh.fill(0);F('INVALID_KEY','low-order');}
  return{sh,ephPub:new U8(await s.exportKey('raw',eph.publicKey))};
}

async function wrapX25(c,s,pubB,lbl,pt){
  let sh=null;
  try{
    const r=await x25519Eph(s,pubB),wn=rnd(c,12);sh=r.sh;
    const kek=await hkAes(s,sh,cat([r.ephPub,pubB]),TE.encode(`${PFX}dek-wrap|${lbl}`));
    const wd=await gcm(s,kek,wn,`${PFX}dek|${lbl}`,pt);
    return TE.encode(JSON.stringify({alg:'X25519-HKDF-SHA256-AES-256-GCM',ephemPubHex:bytesToHex(r.ephPub),ingestId:lbl,nonceHex:bytesToHex(wn),v:2,wrappedDekHex:bytesToHex(wd)}));
  }finally{if(sh)sh.fill(0);}
}

export async function sealMrxrEnvelope(mrxrBytes,pub,id,{env=globalThis}={}){
  await assertBrowserCapabilities(env);
  if(!isS(id)||!H32.test(id))F('INVALID_INPUT');
  const pt=u8(mrxrBytes),pubB=k32(pub),c=env.crypto,s=c.subtle,pSh=rnd(c,32),sSh=rnd(c,32),comb=cat([pSh,sSh]);
  try{
    const keyBytes=await wrapX25(c,s,pubB,id,pSh);
    const shredShareWrapped=bytesToHex(await wrapX25(c,s,pubB,`${id}|shred`,sSh));
    const dk=await hkAes(s,comb,new U8(0),TE.encode(`${PFX}split-dek|${id}`)),ps=[];
    for(let pos=0,ci=0;;ci++){
      const ch=pt.subarray(pos,pos+65536),iv=rnd(c,12),lb=new U8(4);
      if(!ch.byteLength){ps.push(lb,iv,await gcm(s,dk,iv,`${PFX}eof|${id}|${ci}`,ch));break;}
      dv(lb).setUint32(0,ch.byteLength,true);ps.push(lb,iv,await gcm(s,dk,iv,`${PFX}stage|${id}|${ci}`,ch));pos+=ch.byteLength;
    }
    const encBytes=cat(ps);
    return{ingestId:id,keyBytes,encBytes,shredShareWrapped,plaintextSha256:await sha256HexWeb(pt,env),ciphertextSha256:await sha256HexWeb(encBytes,env)};
  }finally{pSh.fill(0);sSh.fill(0);comb.fill(0);}
}

export async function verifyPullAckReceipt(r,o={}){
  const env=o.env||globalThis,s=env?.crypto?.subtle||F('UNSUPPORTED_BROWSER');
  if(!r||typeof r!=='object'||isA(r)||r.v!==2||!Number.isSafeInteger(r.ackedAt))F('INVALID_RECEIPT');
  const{ingestId:id,leaseId:lid,ciphertextSha256:ch,plaintextSha256:ph,ackedAt:ak,pullerKeyId:pkid,sig}=r;
  if([id,lid,ch,ph,pkid,sig].some(v=>!isS(v)||/[^\x00-\x7f]/.test(v))||!H32.test(id)||!H32.test(lid)||!H64.test(ch)||!H64.test(ph))F('INVALID_RECEIPT');
  for(const[a,b]of[[id,o.expectedIngestId],[ph,o.expectedPlaintextSha256],[ch,o.expectedCiphertextSha256],[pkid,o.expectedPullerKeyId]])if(b&&!eq(a,b))F('RECEIPT_MISMATCH');
  const pubB=k32(o.pullerEd25519Pub),yB=new U8(pubB);yB[31]&=127;
  if(ED_SM.has(bytesToHex(yB))||leBI(yB)>=ED_P)F('INVALID_KEY');
  const sigB=b64uDec(sig);
  if(sigB.byteLength!==64||leBI(sigB.subarray(32,64))>=ED_L)F('INVALID_RECEIPT');
  const msg=[`${PFX}pull-ack`,id,lid,ch,ph,ak,pkid].join('|');
  if(!(await s.verify(ED,await imp(s,pubB,ED,['verify']),sigB,TE.encode(msg))))F('INVALID_SIGNATURE');
  const receiptHash=await sha256HexWeb(TE.encode(`${msg}|${sig}`),env);
  if(o.seenReceiptHashes instanceof Set){if(o.seenReceiptHashes.has(receiptHash))F('RECEIPT_REPLAY');o.seenReceiptHashes.add(receiptHash);}
  return{ok:true,receiptHash,ingestId:id,leaseId:lid,ackedAt:ak,pullerKeyId:pkid};
}

const resolveUrl=(base,sfx,lb)=>{
  let u;try{u=new URL(base);}catch{F('INVALID_URL');}
  if(u.protocol!=='https:'&&!(lb&&u.protocol==='http:'&&LB.has(u.hostname.toLowerCase())))F('INSECURE_TRANSPORT');
  if(sfx&&!u.pathname.endsWith(sfx))u.pathname=u.pathname.replace(/\/+$/,'')+sfx;
  return u.toString();
};

export class MrxrBrowserClient{
  constructor({profile=2,nominalFpsMilli=3e4,keyframeInterval=60,maxFrames=MAX_FRAMES,flags=1,env=globalThis}={}){
    if(!PROFILES[profile]||!inR(maxFrames,1,MAX_FRAMES))F('INVALID_INPUT');
    Object.assign(this,{p:profile,fps:nominalFpsMilli,kf:keyframeInterval,mx:maxFrames,fl:flags,env,seen:new Set(),ring:[],mrxr:null,prev:null,ok:false,up:null,nk:null,state:IDLE,bytesSent:0});
  }
  _need(st){if(this.state!==st)F('INVALID_STATE',st);}
  _res(x){return{ok:true,state:this.state,bytesSent:this.bytesSent,...x};}
  startLocalRecording(o={}){
    if(this.state!==IDLE&&this.state!==NUKED)F('INVALID_STATE');
    if(o.profile!==undefined)this.p=PROFILES[o.profile]?o.profile:F('INVALID_PROFILE');
    this.fps=o.nominalFpsMilli??this.fps;this.mx=o.maxFrames??this.mx;
    this._wipe();this.up=this.nk=this.prev=null;this.ok=false;this.state=REC;
    return this._res({profile:this.p});
  }
  pushRoiFrame(f){
    this._need(REC);
    const {tiles,pixels,...meta}=f,sp=PROFILES[this.p],fb=pixels?new U8(u8(pixels)):packRoiTilesToFrameBytes(tiles,this.p);
    if(fb.byteLength!==sp.bytesPerFrame)F('INVALID_PIXELS');
    const hy=evaluateRoiHygiene(meta);if(!hy.ok){fb.fill(0);F('INVALID_ROI_RECTS',hy.reasons.join(','));}
    if(this.ring.length>=this.mx)this.ring.shift().fb.fill(0);
    this.ring.push({fb,tel:{skinFracMilli:[950,950,950],clipFracMilli:0,motionPxDeci:0,aeStepFlag:0,awbStepFlag:0,...meta}});
    return this._res({bufferedFrames:this.ring.length});
  }
  async stopAndBuildPreview(){
    this._need(REC);if(!this.ring.length)F('EMPTY_RECORDING');
    await assertBrowserCapabilities(this.env);
    const sp=PROFILES[this.p],n=this.ring.length,b0=this.ring[0].tel.ptsUs,flat=new U8(n*sp.bytesPerFrame);
    const tel=this.ring.map((x,i)=>(flat.set(x.fb,i*sp.bytesPerFrame),{...x.tel,ptsUs:x.tel.ptsUs-b0}));
    let enc;try{enc=await encodeMrxrWeb({profile:this.p,flags:this.fl,keyframeInterval:this.kf,nominalFpsMilli:this.fps,telemetry:tel,pixels:flat,env:this.env});}finally{flat.fill(0);}
    const plaintextSha256=await sha256HexWeb(enc,this.env),rawRgbBytes=n*sp.bytesPerFrame;
    this._wipe();this.mrxr=enc;this.ok=false;this.state=PREV;
    return(this.prev={state:PREV,profile:this.p,profileName:sp.name,frameCount:n,durationMs:Math.round(tel[n-1].ptsUs/1e3),tiles:sp.tiles.map(({pixels:_,...t})=>({...t,channels:3,bitDepth:8})),rawRgbBytes,compressedMrxrBytes:enc.byteLength,compressionRatio:+(rawRgbBytes/enc.byteLength).toFixed(2),fullFaceRecorded:false,fullFaceSent:false,zeroMetadata:true,plaintextSha256,consentGranted:false,bytesSent:this.bytesSent});
  }
  getConsentPreview(){return this.prev&&{...this.prev,consentGranted:this.ok,bytesSent:this.bytesSent};}
  grantUploadConsent({confirmed=true}={}){this._need(PREV);if(confirmed!==true)F('CONSENT_REQUIRED');this.ok=true;return this._res({consentGranted:true,plaintextSha256:this.prev.plaintextSha256});}
  async sealPreviewForPuller(pub,id){this._need(PREV);return sealMrxrEnvelope(this.mrxr,pub,id,{env:this.env});}
  async _post(url,sfx,tok,ct,body,o){
    if(!isS(tok)||!tok.length)F('INVALID_INPUT');
    const fn=o.fetchImpl||this.env?.fetch||globalThis.fetch;
    if(typeof fn!=='function')F('UNSUPPORTED_BROWSER');
    const r=await fn(resolveUrl(url,sfx,o.allowLoopbackHttp),{method:'POST',headers:{Authorization:`Bearer ${tok}`,'Content-Type':ct,...(o.origin?{Origin:o.origin}:{})},body});
    return{status:r.status,data:await r.json().catch(()=>null)};
  }
  async uploadClip(o){
    this._need(PREV);if(!this.ok)F('CONSENT_REQUIRED');
    await assertBrowserCapabilities(this.env);
    if(o.pullerX25519Pub!=null)(await x25519Eph(this.env.crypto.subtle,k32(o.pullerX25519Pub))).sh.fill(0);
    const pl=this.mrxr,{status,data:d}=await this._post(o.ingestUrl,'/ingest',o.bearerToken,MRXR_MIME,pl,o);
    if(status!==201||!d?.ok||!H32.test(d.ingestId))F('UPLOAD_FAILED',`HTTP ${status}`);
    if(!eq(d.sha256,this.prev.plaintextSha256)||!H64.test(d.ciphertextSha256))F('INTEGRITY_MISMATCH');
    this.bytesSent+=pl.byteLength;this.mrxr.fill(0);this.mrxr=null;this.ok=false;
    this.up={ingestId:d.ingestId,plaintextSha256:d.sha256,ciphertextSha256:d.ciphertextSha256,expiresAt:d.expiresAt,state:d.state};
    this.state=UP;return this._res(this.up);
  }
  async verifyNukeReceipt(receipt,{pullerEd25519Pub,pullerKeyId=null}={}){
    if(this.state===NUKED)F('RECEIPT_REPLAY');this._need(UP);
    const u=this.up,v=await verifyPullAckReceipt(receipt,{pullerEd25519Pub,expectedIngestId:u.ingestId,expectedPlaintextSha256:u.plaintextSha256,expectedCiphertextSha256:u.ciphertextSha256,expectedPullerKeyId:pullerKeyId,seenReceiptHashes:this.seen,env:this.env});
    this.nk={mode:'pull_ack',...v};this.state=NUKED;return this._res({nukeProof:this.nk});
  }
  async revokeClip(o={}){
    if(this.state===REC||this.state===PREV){this.discardLocal();return this._res({localOnly:true,nukedCount:0});}
    this._need(UP);
    const u=this.up,revokedAt=o.revokedAt??Math.floor(Date.now()/1e3);
    let status,d;
    if(o.revokeProxyUrl){
      const fn=o.fetchImpl||this.env?.fetch||globalThis.fetch;
      if(typeof fn!=='function')F('UNSUPPORTED_BROWSER');
      const r=await fn(resolveUrl(o.revokeProxyUrl,'',o.allowLoopbackHttp),{method:'POST',credentials:o.credentials??'same-origin',headers:{'Content-Type':'application/json',...(o.origin?{Origin:o.origin}:{}),...(o.headers||{})},body:JSON.stringify({ingestId:u.ingestId})});
      status=r.status;d=await r.json().catch(()=>null);
      if(status===202&&d?.ok&&d?.studioRevocation?.status==='queued')return this._res({queued:true,ingestId:u.ingestId,studioRevocation:d.studioRevocation});
    }else{
      ({status,data:d}=await this._post(o.ingestUrl,'/revoke',o.revokeToken,'application/json',JSON.stringify({revokedAt,ingestId:u.ingestId}),o));
    }
    if(status!==200||!d?.ok||!isA(d.nukedIngestIds)||!d.nukedIngestIds.includes(u.ingestId))F('REVOKE_FAILED',`HTTP ${status}`);
    this.nk={mode:'user_revoked',ingestId:u.ingestId,revokedAt:d.revokedAt??revokedAt,nukedCount:d.nukedCount};
    this.state=NUKED;return this._res({nukeProof:this.nk,...(d.studioRevocation?{studioRevocation:d.studioRevocation}:{})});
  }
  discardLocal(){this._wipe();this.ok=false;this.prev=null;if(this.state===REC||this.state===PREV)this.state=IDLE;return this._res({});}
  _wipe(){for(const f of this.ring)f.fb.fill(0);this.ring.length=0;if(this.mrxr){this.mrxr.fill(0);this.mrxr=null;}}
}
