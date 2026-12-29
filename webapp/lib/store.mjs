// One Redis transaction per request. Only hashes of credentials enter Redis.
// The capacity index has at most 128 members. Prefixing members with the
// creator's network hash keeps the per-network count atomic with admission.
export const script = `
local call = redis.call
local room, rooms, rate = KEYS[1], KEYS[2], KEYS[3]
local p = cjson.decode(ARGV[1])
local n = call('INCR',rate)
if n == 1 then call('EXPIRE',rate,60) end
if n > p.limit then return 429 end
local t = call('TIME')
local now = tonumber(t[1])*1000 + math.floor(tonumber(t[2])/1000)
local raw = call('GET',room)
local r
if p.op == 'session' then
  call('ZREMRANGEBYSCORE',rooms,'-inf',now)
  if raw or call('ZCARD',rooms) >= p.capacity then return 429 end
  local count = 0
  for _,member in ipairs(call('ZRANGE',rooms,0,-1)) do
    if string.sub(member,1,#p.ip) == p.ip then count = count+1 end
  end
  if count >= 4 then return 429 end
  r = {viewer=p.auth, member=p.ip..room, expiresAt=now+p.inviteMs, seq=0, frames={}}
else
  if not raw then return 410 end
  r = cjson.decode(raw)
  if now >= r.expiresAt or (r.sender and now >= math.min(r.viewerUntil,r.senderUntil)) then
    call('DEL',room)
    call('ZREM',rooms,r.member)
    return 410
  end
  if p.op == 'join' then
    if r.sender then return 410 end
    r.sender = p.auth
    r.expiresAt = now+p.sessionMs
    r.viewerUntil = now+25000
    r.senderUntil = now+25000
  else
    if p.auth ~= r.viewer and p.auth ~= r.sender then return 410 end
    if p.op == 'stop' then
      call('DEL',room)
      call('ZREM',rooms,r.member)
      return 204
    end
    if p.op == 'send' then
      if p.auth ~= r.sender then return 410 end
      if p.seq ~= r.seq+1 then return 409 end
      r.seq = p.seq
      table.insert(r.frames,{seq=p.seq,box=p.box,at=now})
      if #r.frames > 16 then table.remove(r.frames,1) end
    end
    if r.sender then
      if p.auth == r.viewer then r.viewerUntil = now+25000
      else r.senderUntil = now+25000 end
    end
  end
end
local deadline = r.expiresAt
if r.sender then deadline = math.min(deadline,r.senderUntil,r.viewerUntil) end
call('SET',room,cjson.encode(r),'PX',deadline-now)
call('ZADD',rooms,deadline,r.member)
call('PEXPIRE',rooms,p.sessionMs+p.inviteMs)
local result = {expiresAt=r.expiresAt, now=now, seq=r.seq, status=r.sender and 'connected' or 'waiting'}
if p.op == 'poll' and p.auth == r.viewer then result.frames=r.frames end
return cjson.encode(result)
`;

export function redis(env, request = fetch) {
  const prefix = env.UPSTASH_REDIS_REST_URL
    ? "UPSTASH_REDIS_REST_"
    : "KV_REST_API_";
  const url = new URL(env[prefix + "URL"]);
  const token = env[prefix + "TOKEN"];
  if (!token || url.protocol !== "https:" || url.href !== url.origin + "/")
    throw Error();
  return async (command) => {
    const response = await request(url, {
      method: "POST",
      redirect: "error",
      signal: AbortSignal.timeout(4000),
      headers: {
        Authorization: "Bearer " + token,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(command),
    });
    if (!response.ok) throw Error();
    const { result, error } = await response.json();
    if (error || result == null) throw Error();
    return result;
  };
}

// Synchronous atomic counterpart for loopback and the offline REST fixture.
export function memory(clock = Date.now) {
  const rooms = new Map(),
    rates = new Map();
  function execute([verb, lua, keys, id, index, rate, arg]) {
    if (verb !== "EVAL" || lua !== script || keys !== 3) throw Error();
    const now = clock(),
      p = JSON.parse(arg);
    for (const [k, v] of rates) if (now >= v.until) rates.delete(k);
    if (!rates.has(rate)) rates.set(rate, { until: now + 60000, n: 0 });
    if (++rates.get(rate).n > p.limit) return 429;
    for (const [k, v] of rooms)
      if (now >= v.expiresAt || now >= v.viewerUntil || now >= v.senderUntil)
        rooms.delete(k);
    let r = rooms.get(id);
    if (p.op === "session") {
      if (
        r ||
        rooms.size >= p.capacity ||
        [...rooms.values()].filter((x) => x.ip === p.ip).length >= 4
      )
        return 429;
      r = {
        viewer: p.auth,
        ip: p.ip,
        expiresAt: now + p.inviteMs,
        seq: 0,
        frames: [],
      };
      rooms.set(id, r);
    } else if (!r) return 410;
    else if (p.op === "join") {
      if (r.sender) return 410;
      r.sender = p.auth;
      r.expiresAt = now + p.sessionMs;
      r.viewerUntil = r.senderUntil = now + 25000;
    } else {
      if (p.auth !== r.viewer && p.auth !== r.sender) return 410;
      if (p.op === "stop") {
        rooms.delete(id);
        return 204;
      }
      if (p.op === "send") {
        if (p.auth !== r.sender) return 410;
        if (p.seq !== r.seq + 1) return 409;
        r.frames.push({ seq: ++r.seq, box: p.box, at: now });
        if (r.frames.length > 16) r.frames.shift();
      }
      if (r.sender)
        r[p.auth === r.viewer ? "viewerUntil" : "senderUntil"] = now + 25000;
    }
    return JSON.stringify({
      expiresAt: r.expiresAt,
      now,
      seq: r.seq,
      status: r.sender ? "connected" : "waiting",
      frames: p.op === "poll" && p.auth === r.viewer ? r.frames : undefined,
    });
  }
  return Object.assign(execute, { rooms, rates });
}
