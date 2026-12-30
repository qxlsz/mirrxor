// Pure-JS zero-dependency 30 Hz pyramidal KLT forehead & cheek ROI tracker (camera.js/face_tracker.mjs aligned).
export const FACE_ROI_LAYOUT = Object.freeze([[0.28, 0.14, 0.44, 0.19], [0.15, 0.54, 0.26, 0.18], [0.59, 0.54, 0.26, 0.18]].map(Object.freeze));
const NAMES = ["forehead", "leftCheek", "rightCheek"];
const LUT = Float32Array.from({ length: 1024 }, (_, i) => (Math.log(1 + i / 48) * 255) / Math.log(22.25));
const { abs, hypot, max, min, floor, ceil, round, sqrt, cos, sin, atan2 } = Math;
const cl = (v, a, b) => (v < a ? a : v > b ? b : v), cf = (v, a, b) => cl(floor(v), a, b), cc = (v, a, b) => cl(ceil(v), a, b);
const f32 = (n) => new Float32Array(n), u8 = (n) => new Uint8Array(n);
const inB = (x, y, w, h, m) => x >= m && y >= m && x < w - m && y < h - m;
const med3 = (a) => a.slice().sort((u, v) => u - v)[1];
const lamMin = (xx, xy, yy) => 0.5 * (xx + yy - sqrt(max(0, (xx - yy) ** 2 + 4 * xy * xy)));
const r3 = (v) => round(v * 1e3) / 1e3;

export function boxIoU(a, b) {
	const iw = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]), ih = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]);
	const i = iw > 0 && ih > 0 ? iw * ih : 0, u = a[2] * a[3] + b[2] * b[3] - i;
	return u > 0 ? cl(i / u, 0, 1) : 0;
}

const mkPyr = (n) => ({ ox: 0, oy: 0, ds: 1, w: [0, 0, 0], h: [0, 0, 0], std: 0, vf: 0, l: [f32(n), f32((n >> 2) + 256), f32((n >> 4) + 128)], bad: u8(n), tmp: u8(n) });

function conv2(s, sw, sh, d, dw, dh, t, st) {
	for (let y = 0; y < sh; y++) for (let x = 0, sr = y * sw, tr = y * dw; x < dw; x++) {
		const k = x * st; t[tr + x] = 0.25 * s[sr + max(0, k - 1)] + 0.5 * s[sr + k] + 0.25 * s[sr + min(sw - 1, k + 1)];
	}
	for (let y = 0; y < dh; y++) for (let x = 0, k = y * st, dr = y * dw, r0 = max(0, k - 1) * dw, r1 = k * dw, r2 = min(sh - 1, k + 1) * dw; x < dw; x++)
		d[dr + x] = 0.25 * t[r0 + x] + 0.5 * t[r1 + x] + 0.25 * t[r2 + x];
}

function dil1D(s, d, len, str, stp, cnt, r) {
	for (let i = 0; i < cnt; i++) {
		let b = i * str, c = 0, k = 0;
		for (; k <= r && k < len; k++) c += s[b + k * stp];
		for (k = 0; k < len; k++) { d[b + k * stp] = c > 0 ? 1 : 0; if (k + r + 1 < len) c += s[b + (k + r + 1) * stp]; if (k - r >= 0) c -= s[b + (k - r) * stp]; }
	}
}

function blp(g, w, h, x, y) {
	const ix = x | 0, iy = y | 0;
	if (ix < 0 || iy < 0 || ix + 1 >= w || iy + 1 >= h) return NaN;
	const fx = x - ix, fy = y - iy, i = iy * w + ix;
	return (g[i] * (1 - fx) + g[i + 1] * fx) * (1 - fy) + (g[i + w] * (1 - fx) + g[i + w + 1] * fx) * fy;
}

function b4(pts) {
	let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
	for (const p of pts) { x0 = min(x0, p[0]); x1 = max(x1, p[0]); y0 = min(y0, p[1]); y1 = max(y1, p[1]); }
	return [x0, y0, x1, y1];
}

function trackPyr(P, C, x0, y0, dx, dy, out, o, wantNcc) {
	const r = o.winRadius, n = (2 * r + 1) ** 2, [pB, gx, gy, cB] = o._b;
	let pM = 0, cM = 0;
	for (let lv = 2; lv >= 0; lv--) {
		const pS = P.ds << lv, cS = C.ds << lv, pI = P.l[lv], cI = C.l[lv], pw = P.w[lv], ph = P.h[lv], cw = C.w[lv], ch = C.h[lv];
		const px = (x0 - P.ox) / pS, py = (y0 - P.oy) / pS;
		if (!inB(px, py, pw, ph, r + 2)) return false;
		let xx = 0, xy = 0, yy = 0, k = 0; pM = 0;
		for (let oy = -r; oy <= r; oy++) for (let ox = -r; ox <= r; ox++) {
			const sx = px + ox, sy = py + oy, v = blp(pI, pw, ph, sx, sy);
			const ix = 0.5 * (blp(pI, pw, ph, sx + 1, sy) - blp(pI, pw, ph, sx - 1, sy)), iy = 0.5 * (blp(pI, pw, ph, sx, sy + 1) - blp(pI, pw, ph, sx, sy - 1));
			pB[k] = v; gx[k] = ix; gy[k] = iy; pM += v; xx += ix * ix; xy += ix * iy; yy += iy * iy; k++;
		}
		const det = xx * yy - xy * xy;
		if (det < 1e-3 || lamMin(xx, xy, yy) < 0.25) return false;
		pM /= n;
		let cx = (x0 + dx - C.ox) / cS, cy = (y0 + dy - C.oy) / cS;
		for (let it = 0; it < o.maxIter; it++) {
			if (!inB(cx, cy, cw, ch, r + 1)) return false;
			cM = 0; let j = 0, bx = 0, by = 0;
			for (let oy = -r; oy <= r; oy++) for (let ox = -r; ox <= r; ox++) cM += (cB[j++] = blp(cI, cw, ch, cx + ox, cy + oy));
			cM /= n;
			for (let i = 0; i < n; i++) { const d = pB[i] - cB[i] - pM + cM; bx += gx[i] * d; by += gy[i] * d; }
			const vx = (yy * bx - xy * by) / det, vy = (-xy * bx + xx * by) / det;
			cx += vx; cy += vy; if (vx * vx + vy * vy < 9e-4) break;
		}
		dx = C.ox + cx * cS - x0; dy = C.oy + cy * cS - y0;
	}
	out.x = x0 + dx; out.y = y0 + dy;
	if (!Number.isFinite(out.x + out.y)) return false;
	if (wantNcc) {
		let vp = 0, vc = 0, cov = 0;
		for (let i = 0; i < n; i++) { const a = pB[i] - pM, b = cB[i] - cM; vp += a * a; vc += b * b; cov += a * b; }
		out.ncc = vp / n < 0.2 || vc / n < 0.25 ? -1 : cov / sqrt(vp * vc);
	}
	return true;
}

const sErr = (m, c) => hypot(m[0] * c[0] - m[1] * c[1] + m[2] - c[2], m[1] * c[0] + m[0] * c[1] + m[3] - c[3]);

function ransacSim(cs, fw, th) {
	const n = cs.length; if (n < 3) return null;
	const minB2 = max(100, (0.12 * fw) ** 2), t2 = th * th, stp = max(1, floor((n * (n - 1)) / 112));
	let best = -1, m = null, pid = 0;
	for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) {
		if (pid++ % stp) continue;
		const p0 = cs[i], p1 = cs[j], dx = p1[0] - p0[0], dy = p1[1] - p0[1], d2 = dx * dx + dy * dy;
		if (d2 < minB2) continue;
		const ux = p1[2] - p0[2], uy = p1[3] - p0[3], a = (dx * ux + dy * uy) / d2, b = (dx * uy - dy * ux) / d2;
		if (abs(hypot(a, b) - 1) > 0.08 || abs(atan2(b, a)) > 0.14) continue;
		const cd = [a, b, p0[2] - a * p0[0] + b * p0[1], p0[3] - b * p0[0] - a * p0[1]];
		let sc = 0, cnt = 0;
		for (const c of cs) { const e2 = sErr(cd, c) ** 2; if (e2 <= t2) { sc += 1 - e2 / (2 * t2); cnt++; } }
		if (sc > best && cnt >= 3) { best = sc; m = cd; }
	}
	if (!m) { const md = (k) => cs.map((c) => c[k + 2] - c[k]).sort((u, v) => u - v)[n >> 1]; m = [1, 0, md(0), md(1)]; }
	const wts = f32(n);
	for (let p = 0; p < 2; p++) {
		let cnt = 0, ws = 0, mx = 0, my = 0, nx = 0, ny = 0, den = 0, nA = 0, nB = 0;
		for (let k = 0; k < n; k++) {
			const c = cs[k], e = sErr(m, c), w = e <= th * 1.25 ? (cnt++, e <= th * 0.5 ? 1 : (th * 0.5) / e) : 0;
			wts[k] = w; if (w) { ws += w; mx += w * c[0]; my += w * c[1]; nx += w * c[2]; ny += w * c[3]; }
		}
		if (cnt < 3 || !ws) break;
		mx /= ws; my /= ws; nx /= ws; ny /= ws;
		for (let k = 0; k < n; k++) {
			const w = wts[k]; if (!w) continue;
			const c = cs[k], dx = c[0] - mx, dy = c[1] - my, ux = c[2] - nx, uy = c[3] - ny;
			den += w * (dx * dx + dy * dy); nA += w * (dx * ux + dy * uy); nB += w * (dx * uy - dy * ux);
		}
		const a = den > 1e-3 ? nA / den : 1, b = den > 1e-3 ? nB / den : 0;
		m = [a, b, nx - a * mx + b * my, ny - b * mx - a * my];
	}
	const inl = cs.filter((c) => sErr(m, c) <= th), k = inl.length; if (!k) return null;
	const [x0, y0, x1, y1] = b4(inl), sDx = inl.reduce((s, c) => s + c[2] - c[0], 0), sDy = inl.reduce((s, c) => s + c[3] - c[1], 0);
	let [a, b, tx, ty] = m;
	if (hypot(x1 - x0, y1 - y0) < 0.22 * fw) { a = 1; b = 0; tx = sDx / k; ty = sDy / k; }
	const sc = hypot(a, b), roll = atan2(b, a), stepM = hypot(sDx / k, sDy / k);
	return abs(sc - 1) > 0.08 || abs(roll) > 0.14 || stepM > max(16, 0.25 * fw) ? null : { a, b, tx, ty, sc, roll, inl, stepM };
}

function norm64(v, vm) {
	let m = 0, cn = 0, sq = 0;
	for (let i = 0; i < 64; i++) if (!vm || vm[i]) { m += v[i]; cn++; }
	m = cn ? m / cn : 0;
	for (let i = 0; i < 64; i++) { const d = !vm || vm[i] ? v[i] - m : 0; v[i] = d; sq += d * d; }
	const inv = 1 / sqrt(max(1e-4, sq / 64));
	for (let i = 0; i < 64; i++) v[i] *= inv;
}

const eyeG = (lm, w, h) => {
	if (!lm?.leftEye || !lm?.rightEye) return null;
	const [a, b] = [lm.leftEye, lm.rightEye], dx = (b[0] - a[0]) * w, dy = (b[1] - a[1]) * h;
	return { iod: hypot(dx, dy), roll: atan2(dy, dx), mx: 0.5 * (a[0] + b[0]) * w, my: 0.5 * (a[1] + b[1]) * h };
};

const DEF = { maxFeatures: 36, minInliers: 6, minInlierRatio: 0.28, winRadius: 3, maxIter: 6, maxFbError: 1.5, minNcc: 0.72, minTemplateNcc: 0.55, maxChromaShift: 16, keyframeAlpha: 0.35, maxCropDim: 288 };

export class KltFaceRoiTracker {
	constructor(o = {}) {
		this.opts = { ...DEF, ...o, _b: [f32(49), f32(49), f32(49), f32(49)] };
		const N = 320 * 320;
		this._pA = mkPyr(N); this._pB = mkPyr(N); this._dsT = f32(N); this._sc = f32(N); this._vm = u8(64);
		this._t = [0, 1, 2].map(() => [f32(64), f32(64), f32(64)]); this._c = [0, 1, 2].map(() => [f32(2), f32(2)]);
		this.reset();
	}
	reset() { Object.assign(this, { _st: "idle", _rsn: "no_keyframe", _w: 0, _h: 0, _p: null, _r: null, _q: [], _pP: this._pA, _cP: this._pB, _hc: false, _low: 0, _mot: 0, _inN: 0, _inR: 0 }); }
	_img(x, y) { const p = this._p, c = cos(p.roll) * p.sc, s = sin(p.roll) * p.sc; return [p.cx + c * x - s * y, p.cy + s * x + c * y]; }
	_loc(x, y) { const p = this._p, dx = (x - p.cx) / p.sc, dy = (y - p.cy) / p.sc, c = cos(p.roll), s = sin(p.roll); return [c * dx + s * dy, -s * dx + c * dy]; }
	_rect(a, b, c, d) { return [this._img(a, b), this._img(c, b), this._img(c, d), this._img(a, d)]; }
	_pyr(fr, w, h, P) {
		const p = this._p, fw = p.bw * p.sc, fh = p.bh * p.sc, pad = max(32, round(0.45 * max(fw, fh)));
		const x0 = cf(p.cx - 0.5 * fw - pad, 0, w - 16), y0 = cf(p.cy - 0.5 * fh - pad, 0, h - 16);
		const x1 = cc(p.cx + 0.5 * fw + pad, x0 + 16, w), y1 = cc(p.cy + 0.5 * fh + pad, y0 + 16, h);
		const ds = w > 360 && max(x1 - x0, y1 - y0) > this.opts.maxCropDim ? 2 : 1;
		const cw = min(320, max(16, floor((x1 - x0) / ds) & ~3)), ch = min(320, max(16, floor((y1 - y0) / ds) & ~3));
		P.ox = x0; P.oy = y0; P.ds = ds; P.w[0] = cw; P.h[0] = ch;
		const l0 = P.l[0], bad = P.bad, rgba = fr.length >= w * h * 4;
		const fx0 = cf((p.cx - 0.45 * fw - x0) / ds, 0, cw - 1), fx1 = cc((p.cx + 0.45 * fw - x0) / ds, fx0 + 1, cw);
		const fy0 = cf((p.cy - 0.45 * fh - y0) / ds, 0, ch - 1), fy1 = cc((p.cy + 0.45 * fh - y0) / ds, fy0 + 1, ch);
		let fS = 0, fQ = 0, fN = 0, fV = 0;
		for (let y = 0; y < ch; y++) for (let x = 0, inY = y >= fy0 && y < fy1, dr = y * cw, sr = (y0 + y * ds) * w; x < cw; x++) {
			let yv, isB;
			if (rgba) { const i = (sr + x0 + x * ds) * 4, r = fr[i], g = fr[i + 1], b = fr[i + 2], mx = max(r, g, b); yv = 0.299 * r + 0.587 * g + 0.114 * b; isB = yv >= 242 || (mx >= 250 && mx - min(r, g, b) < 30) || yv <= 8 ? 1 : 0; }
			else { yv = fr[sr + x0 + x * ds]; isB = yv >= 242 || yv <= 8 ? 1 : 0; }
			l0[dr + x] = LUT[cl((yv * 4) | 0, 0, 1023)]; bad[dr + x] = isB;
			if (inY && x >= fx0 && x < fx1) { fS += yv; fQ += yv * yv; fN++; if (!isB) fV++; }
		}
		P.std = fN ? sqrt(max(0, fQ / fN - (fS / fN) ** 2)) : 0; P.vf = fN ? fV / fN : 0;
		const rad = max(2, round(4 / ds));
		dil1D(bad, P.tmp, cw, cw, 1, ch, rad); dil1D(P.tmp, bad, ch, 1, cw, cw, rad);
		conv2(l0, cw, ch, l0, cw, ch, this._dsT, 1);
		for (let k = 1; k <= 2; k++) { P.w[k] = P.w[k - 1] >> 1; P.h[k] = P.h[k - 1] >> 1; conv2(P.l[k - 1], P.w[k - 1], P.h[k - 1], P.l[k], P.w[k], P.h[k], this._dsT, 2); }
	}
	_seed(P, keep, zOk = [1, 1, 1]) {
		const { l: [l0], bad, ox, oy, ds, w: [cw], h: [ch] } = P, sc = this._sc, q = max(4, floor(this.opts.maxFeatures / 3)), cnt = [0, 0, 0], pts = keep ? this._q.slice() : [];
		for (const pt of pts) cnt[pt[2]]++;
		for (let z = 0; z < 3; z++) {
			if (!zOk[z] || cnt[z] >= ceil(q * 0.65)) continue;
			const [lx0, ly0, lx1, ly1] = this._r[z], dx = 0.12 * (lx1 - lx0), dy = 0.12 * (ly1 - ly0), ix0 = lx0 + dx, ix1 = lx1 - dx, iy0 = ly0 + dy, iy1 = ly1 - dy;
			const [bx0, by0, bx1, by1] = b4(this._rect(ix0, iy0, ix1, iy1).map(([x, y]) => [(x - ox) / ds, (y - oy) / ds]));
			const u0 = cf(bx0, 5, cw - 6), u1 = cc(bx1, u0, cw - 6), v0 = cf(by0, 5, ch - 6), v1 = cc(by1, v0, ch - 6);
			let maxL = 0;
			for (let v = v0; v <= v1; v++) for (let u = u0; u <= u1; u++) {
				const i = v * cw + u; sc[i] = 0; if (bad[i]) continue;
				const [lx, ly] = this._loc(ox + u * ds, oy + v * ds);
				if (lx < ix0 || lx > ix1 || ly < iy0 || ly > iy1) continue;
				let xx = 0, xy = 0, yy = 0;
				for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) { const p = (v + a) * cw + u + b, gx = 0.5 * (l0[p + 1] - l0[p - 1]), gy = 0.5 * (l0[p + cw] - l0[p - cw]); xx += gx * gx; xy += gx * gy; yy += gy * gy; }
				sc[i] = lamMin(xx, xy, yy); if (sc[i] > maxL) maxL = sc[i];
			}
			const th = max(1.5, 0.05 * maxL), cands = [];
			for (let v = v0; v <= v1; v++) for (let u = u0; u <= u1; u++) { const i = v * cw + u, s = sc[i]; if (s >= th && s >= sc[i - 1] && s >= sc[i + 1] && s >= sc[i - cw] && s >= sc[i + cw]) cands.push([ox + u * ds, oy + v * ds, s]); }
			cands.sort((a, b) => b[2] - a[2]);
			const d2 = max(4, round(0.2 * min(lx1 - lx0, ly1 - ly0) * this._p.sc)) ** 2;
			for (const c of cands) if (cnt[z] < q && pts.every((p) => (p[0] - c[0]) ** 2 + (p[1] - c[1]) ** 2 >= d2)) { pts.push([c[0], c[1], z]); cnt[z]++; }
		}
		this._q = pts;
	}
	_tpls(P, fr, w, h, sl, cs) {
		const { l: [l0], bad, ox, oy, ds, w: [cw], h: [ch] } = P, rgba = fr.length >= w * h * 4, vm = this._vm;
		for (let z = 0; z < 3; z++) {
			const [lx0, ly0, lx1, ly1] = this._r[z], out = this._t[z][sl]; let k = 0, cb = 0, cr = 0, cn = 0;
			for (let j = 0; j < 8; j++) for (let i = 0; i < 8; i++) {
				const [ix, iy] = this._img(lx0 + ((i + 0.5) / 8) * (lx1 - lx0), ly0 + ((j + 0.5) / 8) * (ly1 - ly0));
				const u = cl((ix - ox) / ds, 1, cw - 2), v = cl((iy - oy) / ds, 1, ch - 2), ok = bad[round(v) * cw + round(u)] ? 0 : 1;
				vm[k] = ok; out[k++] = blp(l0, cw, ch, u, v);
				if (rgba && ok) { const q = (cl(round(iy), 0, h - 1) * w + cl(round(ix), 0, w - 1)) * 4; cb += -0.1687 * fr[q] - 0.3313 * fr[q + 1] + 0.5 * fr[q + 2]; cr += 0.5 * fr[q] - 0.4187 * fr[q + 1] - 0.0813 * fr[q + 2]; cn++; }
			}
			norm64(out, vm); if (rgba) { this._c[z][cs][0] = cn > 4 ? cb / cn : 0; this._c[z][cs][1] = cn > 4 ? cr / cn : 0; }
		}
		return rgba;
	}
	_fBox(w, h) {
		const [x0, y0, x1, y1] = b4(this._rect(-0.5 * this._p.bw, -0.5 * this._p.bh, 0.5 * this._p.bw, 0.5 * this._p.bh));
		const nx = cl(x0 / w, 0, 0.98), ny = cl(y0 / h, 0, 0.98);
		return [nx, ny, cl((x1 - x0) / w, 0.02, 1 - nx), cl((y1 - y0) / h, 0.02, 1 - ny)];
	}
	_fail(r) { Object.assign(this, { _st: "tracking_lost", _rsn: r, _q: [], _inN: 0, _inR: 0 }); return this._fmt(this._w || 1, this._h || 1); }
	_fmt(w, h) {
		const zc = [0, 0, 0]; for (const pt of this._q) zc[pt[2]]++;
		const out = { state: this._st, reason: this._rsn, faceBox: null, pose: null, forehead: null, leftCheek: null, rightCheek: null, rois: null, inlierCount: this._inN, inlierRatio: r3(this._inR), motionPx: round(this._mot * 100) / 100, confidence: 0 };
		if (this._st !== "tracking" || !this._p) return out;
		const p = this._p; out.faceBox = this._fBox(w, h); out.pose = { cx: p.cx / w, cy: p.cy / h, scale: p.sc, rollRad: p.roll };
		out.rois = this._r.map((r, z) => {
			const polygon = this._rect(...r).map(([x, y]) => [cl(x / w, 0, 1), cl(y / h, 0, 1)]);
			const [x0, y0, x1, y1] = b4(polygon), box = [x0, y0, max(0.01, x1 - x0), max(0.01, y1 - y0)];
			let sx = 0, sy = 0; for (const q of polygon) { sx += q[0]; sy += q[1]; }
			out[NAMES[z]] = { polygon, box, center: [0.25 * sx, 0.25 * sy], inlierCount: zc[z] };
			return box;
		});
		out.confidence = r3(cl(this._inR * 0.7 + min(1, this._inN / 18) * 0.3, 0, 1));
		return out;
	}
	update(fr, w, h, ts = 0, kf = null) {
		void ts; if (!fr || w < 32 || h < 32) return this._fail("blank_frame");
		this._w = w; this._h = h;
		const { _cP: cP, _pP: pP, _t: T, _c: C, opts: o } = this, hasKf = !!(kf?.faceBox || kf?.landmarks), acq = this._st !== "tracking";
		if (acq) {
			if (!hasKf) return this._fmt(w, h);
			const eg = eyeG(kf.landmarks, w, h);
			if (eg) {
				const d = max(12, eg.iod), bw = d / 0.38, bh = bw * 1.28, ey = -0.08 * bh;
				this._p = { cx: eg.mx - sin(eg.roll) * 0.08 * bh, cy: eg.my + cos(eg.roll) * 0.08 * bh, sc: 1, roll: eg.roll, bw, bh };
				this._r = [[-0.42 * d, ey - 0.72 * d, 0.42 * d, ey - 0.4 * d], [-0.76 * d, ey + 0.38 * d, -0.34 * d, ey + 0.72 * d], [0.34 * d, ey + 0.38 * d, 0.76 * d, ey + 0.72 * d]];
			} else {
				const [fx, fy, fw, fh] = kf.faceBox, bw = max(20, fw * w), bh = max(24, fh * h);
				this._p = { cx: (fx + 0.5 * fw) * w, cy: (fy + 0.5 * fh) * h, sc: 1, roll: kf.rollRad ?? 0, bw, bh };
				this._r = FACE_ROI_LAYOUT.map(([rx, ry, rw, rh]) => [(rx - 0.5) * bw, (ry - 0.5) * bh, (rx + rw - 0.5) * bw, (ry + rh - 0.5) * bh]);
			}
			this._q = []; this._hc = false; this._low = 0;
		}
		this._pyr(fr, w, h, cP); if (cP.std < 2.5 || cP.vf < 0.2) return this._fail("blank_frame");
		if (acq) {
			this._seed(cP, false); if (this._q.length < o.minInliers) return this._fail("low_inliers");
			this._hc = this._tpls(cP, fr, w, h, 0, 0); T.forEach((z) => z[1].set(z[0]));
			Object.assign(this, { _st: "tracking", _rsn: null, _inN: this._q.length, _inR: 1, _mot: 0, _pP: cP, _cP: pP });
			return this._fmt(w, h);
		}
		const prevN = this._q.length, cs = [], fwd = { x: 0, y: 0, ncc: -1 }, bwd = { x: 0, y: 0 }, fb2 = o.maxFbError ** 2;
		for (const [px, py, z] of this._q) {
			if (!trackPyr(pP, cP, px, py, 0, 0, fwd, o, true) || fwd.ncc < o.minNcc) continue;
			const cu = round((fwd.x - cP.ox) / cP.ds), cv = round((fwd.y - cP.oy) / cP.ds);
			if (!inB(cu, cv, cP.w[0], cP.h[0], 2) || cP.bad[cv * cP.w[0] + cu]) continue;
			if (trackPyr(cP, pP, fwd.x, fwd.y, px - fwd.x, py - fwd.y, bwd, o, false) && (bwd.x - px) ** 2 + (bwd.y - py) ** 2 <= fb2) cs.push([px, py, fwd.x, fwd.y, z]);
		}
		const p = this._p, fw = p.bw * p.sc, est = ransacSim(cs, fw, max(1.5, 0.015 * fw));
		if (!est) return this._fail(cs.length ? "low_inliers" : "occlusion");
		const inN = est.inl.length, inR = prevN ? inN / prevN : 0;
		if (inN < o.minInliers || inR < o.minInlierRatio) return this._fail(inN < 3 ? "occlusion" : "low_inliers");
		p.cx = cl(est.a * p.cx - est.b * p.cy + est.tx, 8, w - 8); p.cy = cl(est.b * p.cx + est.a * p.cy + est.ty, 8, h - 8);
		p.sc = cl(p.sc * est.sc, 0.45, 2.2); p.roll = cl(p.roll + est.roll, -0.7, 0.7);
		this._mot = est.stepM; this._inN = inN; this._inR = inR;
		const hasC = this._tpls(cP, fr, w, h, 2, 1), refS = [0, 0, 0], prvS = [0, 0, 0], chD = [0, 0, 0];
		const dot = (a, b) => { let d = 0; for (let i = 0; i < 64; i++) d += a[i] * b[i]; return d / 64; };
		for (let z = 0; z < 3; z++) { refS[z] = dot(T[z][2], T[z][0]); prvS[z] = dot(T[z][2], T[z][1]); if (hasC && this._hc) chD[z] = hypot(C[z][1][0] - C[z][0][0], C[z][1][1] - C[z][0][1]); }
		const medRef = med3(refS);
		if (med3(prvS) < o.minTemplateNcc || (hasC && this._hc && med3(chD) > o.maxChromaShift)) return this._fail("scene_cut");
		if (medRef < o.minTemplateNcc) { if (++this._low >= 2) return this._fail("scene_cut"); } else this._low = 0;
		const zOk = refS.map((s) => s >= 0.55);
		this._q = est.inl.filter((c) => { if (!zOk[c[4]]) return false; const [lx, ly] = this._loc(c[2], c[3]), [x0, y0, x1, y1] = this._r[c[4]]; return lx >= x0 && lx <= x1 && ly >= y0 && ly <= y1; }).map((c) => [c[2], c[3], c[4]]);
		if (hasKf) {
			const cur = this._fBox(w, h), a = o.keyframeAlpha, eg = eyeG(kf.landmarks, w, h);
			if (kf.faceBox) {
				const kb = kf.faceBox, sr = (kb[2] * w) / max(1, cur[2] * w);
				if (boxIoU(cur, kb) < 0.3 || sr < 0.7 || sr > 1.45) return this._fail("scene_cut");
				if (!eg) {
					p.cx += a * ((kb[0] + 0.5 * kb[2]) * w - p.cx); p.cy += a * ((kb[1] + 0.5 * kb[3]) * h - p.cy);
					const tSc = (kb[2] * w) / max(1, p.bw * abs(cos(p.roll)) + p.bh * abs(sin(p.roll)));
					if (abs(tSc / p.sc - 1) > 0.04) p.sc += a * 0.4 * (tSc - p.sc);
				}
			}
			if (eg && eg.iod > 10) {
				const tSc = eg.iod / (0.38 * p.bw); p.roll += a * (eg.roll - p.roll); if (tSc > 0.5 && tSc < 2) p.sc += a * (tSc - p.sc);
				p.cx += a * (eg.mx - sin(p.roll) * 0.08 * p.bh * p.sc - p.cx); p.cy += a * (eg.my + cos(p.roll) * 0.08 * p.bh * p.sc - p.cy);
			}
		}
		if ((hasKf && inR >= 0.45) || (this._q.length < 15 && inR >= 0.5 && medRef >= 0.65)) this._seed(cP, true, zOk);
		for (let z = 0; z < 3; z++) {
			const [rf, pv, cu] = T[z]; if (refS[z] >= 0.6) pv.set(cu);
			if (inR >= 0.65 && refS[z] >= 0.8) { for (let i = 0; i < 64; i++) rf[i] = 0.97 * rf[i] + 0.03 * cu[i]; norm64(rf); }
		}
		this._pP = cP; this._cP = pP; return this._fmt(w, h);
	}
}
