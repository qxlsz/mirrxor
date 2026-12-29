export const limit = 1800000;
export const maxBytes = 4 * 1024 * 1024;
export const stamp = () => ({ wall: Date.now(), mono: performance.now() });
export const profiles = {
  workout: "Apple Watch · workout (~5 s)",
  desk: "Apple Watch · desk (~30 s)",
  oura: "Oura · daytime (~5 min)",
  health: "Health export · variable cadence",
};

function time(value) {
  const s = String(value).trim();
  if (/^\d{10}$/.test(s)) return Number(s) * 1000;
  if (/^\d{13}$/.test(s)) return Number(s);
  // Require an explicit offset. Apple Health uses a space before ±HHMM.
  if (
    !/^\d{4}-\d\d-\d\d[T ]\d\d:\d\d(:\d\d(\.\d+)?)? ?(Z|[+-]\d\d:?\d\d)$/.test(
      s,
    )
  )
    return NaN;
  return Date.parse(
    s
      .replace(/^(.{10}) /, "$1T")
      .replace(/ ([+-])/, "$1")
      .replace(/([+-]\d\d)(\d\d)$/, "$1:$2"),
  );
}

function csv(line) {
  const out = [];
  let field = "",
    quoted = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (ch === '"') {
      if (quoted && line[i + 1] === '"') {
        field += '"';
        i++;
      } else quoted = !quoted;
    } else if (ch === "," && !quoted) {
      out.push(field.trim());
      field = "";
    } else field += ch;
  }
  if (quoted) throw Error();
  return [...out, field.trim()];
}

export function parseHealth(text) {
  if (text.length > maxBytes) throw Error();
  text = text.trim();
  const samples = [];
  function add(row) {
    if (!row || typeof row !== "object") return;
    if (
      row.type &&
      !/^(HKQuantityTypeIdentifierHeartRate|HeartRateRecord|heart[ _-]?rate)$/i.test(
        row.type,
      )
    )
      return;
    if (row.unit && !/^(count\/min|bpm|beats\/min)$/i.test(row.unit)) return;
    const timestampMs = time(
      row.timestampMs ??
        row.timestamp_ms ??
        row.timestamp ??
        row.time ??
        row.startDate ??
        row.startTime,
    );
    const value = row.bpm ?? row.beatsPerMinute ?? row.value;
    if (!["string", "number"].includes(typeof value)) return;
    const bpm = Number(value);
    if (Number.isFinite(timestampMs) && bpm > 0 && bpm <= 300)
      samples.push({ timestampMs, bpm });
    if (samples.length > 50000) throw Error();
  }
  if (text.startsWith("<")) {
    // Extract only flat records. Never resolve XML entities or load resources.
    for (const [tag] of text.matchAll(
      /<(?:Record|HeartRateSample|sample)\s[^<>]*>/gi,
    )) {
      add(
        Object.fromEntries(
          Array.from(tag.matchAll(/(\w+)\s*=\s*"([^"]*)"/g), (m) => [
            m[1],
            m[2],
          ]),
        ),
      );
    }
  } else if (/^[{[]/.test(text)) {
    const data = JSON.parse(text);
    const rows = Array.isArray(data)
      ? data
      : (data.records ?? data.HeartRateRecord ?? data.data ?? [data]);
    for (const row of rows) {
      if (Array.isArray(row?.samples)) {
        if (!row.type || /^heart[ _-]?rate(record)?$/i.test(row.type))
          for (const item of row.samples) add(item);
      } else add(row);
    }
  } else {
    const lines = text.split(/\r?\n/);
    if (lines.length > 60000) throw Error();
    const header = csv(lines[0]);
    const keys = header
      .map((k) => k.toLowerCase().replace(/[ _]/g, ""))
      .map(
        (k) =>
          ({
            timestampms: "timestampMs",
            startdate: "startDate",
            starttime: "startTime",
            beatsperminute: "beatsPerMinute",
            heartrate: "bpm",
          })[k] ?? k,
      );
    const named = keys.some((k) =>
      ["time", "timestamp", "timestampMs", "startDate", "startTime"].includes(
        k,
      ),
    );
    for (let i = named ? 1 : 0; i < lines.length; i++) {
      const values = csv(lines[i]);
      add(
        named
          ? Object.fromEntries(keys.map((k, j) => [k, values[j]]))
          : { timestamp: values[0], bpm: values[1] },
      );
    }
  }
  if (!samples.length) throw Error();
  return samples;
}

export function correlate({ start, end, windows }, samples, profile) {
  if (!end || Math.abs(end.wall - start.wall - (end.mono - start.mono)) > 1000)
    throw Error();
  const rows = [
    ...new Map(
      samples
        .filter((r) => r.timestampMs >= start.wall && r.timestampMs <= end.wall)
        .map((r) => [r.timestampMs, r]),
    ).values(),
  ].sort((a, b) => a.timestampMs - b.timestampMs);
  const pairs = [],
    intervals = [];
  let i = 0;
  for (const [index, r] of rows.entries()) {
    if (index) intervals.push(r.timestampMs - rows[index - 1].timestampMs);
    // One containing 20 s window per sample, closest midpoint first.
    const t = start.mono + r.timestampMs - start.wall;
    while (i < windows.length && windows[i].mono < t) i++;
    let best;
    for (let j = i; j < windows.length && windows[j].mono <= t + 20000; j++) {
      const w = windows[j];
      if (
        w.mono > end.mono ||
        Math.abs(w.wall - start.wall - (w.mono - start.mono)) > 1000
      )
        continue;
      if (
        !best ||
        Math.abs(w.mono - t - 10000) < Math.abs(best.mono - t - 10000)
      )
        best = w;
    }
    if (best)
      pairs.push({ ...r, camera: best.bpm, difference: best.bpm - r.bpm });
  }
  intervals.sort((a, b) => a - b);
  const mid = Math.floor(intervals.length / 2);
  return {
    source: profiles[profile],
    count: rows.length,
    pairs,
    cadence: intervals.length
      ? (intervals[mid] + intervals[(intervals.length - 1) >> 1]) / 2000
      : null,
    mean: pairs.length
      ? pairs.reduce((sum, p) => sum + p.difference, 0) / pairs.length
      : null,
  };
}

export function shortcut({ start, end }) {
  const input = [
    new Date(start.wall).toISOString(),
    new Date(end.wall).toISOString(),
  ].join("\n");
  return (
    "shortcuts://run-shortcut?name=MirrXor%20Watch%20Sync&input=text&text=" +
    encodeURIComponent(input)
  );
}
