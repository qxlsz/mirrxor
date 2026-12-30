/**
 * Read-only zero-dependency Node ESM bridge invoking:
 *   - webapp/public/ble_hr_parser.mjs
 *   - webapp/public/rr_hrv_engine.mjs
 *
 * Strictly uses file paths passed on argv (living under $TMPDIR) rather than
 * interactive stdio pipes for deterministic, deadlock-free offline replay.
 *
 * Usage:
 *   node experiments/wearable_bench_harness/ble_bridge.mjs <input.json> <output.json>
 */

import { readFileSync, writeFileSync } from "node:fs";
import {
  BleHrParseError,
  getHrGatingReason,
  normalizeBleSource,
  parseHeartRateMeasurement,
  toCorrelationRecord,
  toWearableTuple,
} from "../../webapp/public/ble_hr_parser.mjs";
import { computeHrvFromRr } from "../../webapp/public/rr_hrv_engine.mjs";

function decodePacketBytes(pkt) {
  if (typeof pkt.hex === "string") {
    const clean = pkt.hex.trim().replace(/\s+/g, "");
    if (clean.length === 0 || clean.length % 2 !== 0 || !/^[0-9a-fA-F]+$/.test(clean)) {
      throw new BleHrParseError(
        "ERR_INVALID_HEX",
        `BLE packet hex payload must be a non-empty even-length hex string`,
      );
    }
    const out = new Uint8Array(clean.length / 2);
    for (let i = 0; i < out.length; i += 1) {
      out[i] = Number.parseInt(clean.slice(i * 2, i * 2 + 2), 16);
    }
    return out;
  }
  if (Array.isArray(pkt.bytes)) {
    const out = new Uint8Array(pkt.bytes.length);
    for (let i = 0; i < pkt.bytes.length; i += 1) {
      const b = pkt.bytes[i];
      if (!Number.isInteger(b) || b < 0 || b > 255) {
        throw new BleHrParseError(
          "ERR_INVALID_BYTE",
          `BLE packet byte at offset ${i} must be uint8 (0..255)`,
        );
      }
      out[i] = b;
    }
    return out;
  }
  throw new BleHrParseError(
    "ERR_MISSING_PAYLOAD",
    "BLE packet must provide either 'hex' or 'bytes'",
  );
}

function main() {
  const [, , inputPath, outputPath] = process.argv;
  if (!inputPath || !outputPath) {
    process.stderr.write("Usage: node ble_bridge.mjs <input.json> <output.json>\n");
    process.exit(1);
  }

  let payload;
  try {
    payload = JSON.parse(readFileSync(inputPath, "utf-8"));
  } catch (err) {
    const result = {
      ok: false,
      source: "ble_hr:generic",
      packetCount: 0,
      validRecordCount: 0,
      gatedCount: 0,
      gatedReasons: {},
      wearableTuples: [],
      hrv: null,
      errors: [{ index: null, code: "ERR_BLE_MALFORMED_JSON", message: `Malformed BLE JSON: ${err.message}` }],
    };
    writeFileSync(outputPath, JSON.stringify(result, null, 2) + "\n", "utf-8");
    return;
  }

  if (!payload || typeof payload !== "object" || !Array.isArray(payload.packets)) {
    const result = {
      ok: false,
      source: "ble_hr:generic",
      packetCount: 0,
      validRecordCount: 0,
      gatedCount: 0,
      gatedReasons: {},
      wearableTuples: [],
      hrv: null,
      errors: [{ index: null, code: "ERR_BLE_SCHEMA", message: "BLE file must contain a 'packets' array" }],
    };
    writeFileSync(outputPath, JSON.stringify(result, null, 2) + "\n", "utf-8");
    return;
  }

  const source = normalizeBleSource(payload.deviceName ?? "");
  const packets = payload.packets;
  const errors = [];
  const records = [];
  const wearableTuples = [];
  const gatedReasons = {};
  let gatedCount = 0;
  let prevValidEndMs = null;
  let maxSeenEndMs = null;

  if (packets.length === 0) {
    errors.push({
      index: null,
      code: "ERR_BLE_NO_PACKETS",
      message: "BLE packet stream contains zero packets",
    });
  }

  for (let i = 0; i < packets.length; i += 1) {
    const pkt = packets[i];
    if (!pkt || typeof pkt !== "object") {
      errors.push({
        index: i,
        code: "ERR_BLE_PACKET_OBJECT",
        message: `Packet ${i} must be an object`,
      });
      continue;
    }

    const endMs = pkt.endMs;
    if (typeof endMs !== "number" || !Number.isFinite(endMs)) {
      errors.push({
        index: i,
        code: "ERR_INVALID_TIMESTAMP",
        message: `Packet ${i} has non-finite endMs`,
      });
      continue;
    }

    if (maxSeenEndMs !== null && endMs < maxSeenEndMs) {
      errors.push({
        index: i,
        code: "ERR_OUT_OF_ORDER_TIMESTAMP",
        message: `Packet ${i} endMs (${endMs}) precedes previous packet (${maxSeenEndMs})`,
      });
    } else {
      maxSeenEndMs = endMs;
    }

    try {
      const bytes = decodePacketBytes(pkt);
      const parsed = parseHeartRateMeasurement(bytes, { strict: true });
      const record = toCorrelationRecord(parsed, {
        endMs,
        prevEndMs: prevValidEndMs !== null && endMs >= prevValidEndMs ? prevValidEndMs : null,
        source,
      });
      records.push(record);
      const reason = getHrGatingReason(record);
      if (reason !== null) {
        gatedCount += 1;
        gatedReasons[reason] = (gatedReasons[reason] ?? 0) + 1;
      } else {
        const tuple = toWearableTuple(record);
        if (tuple !== null) {
          wearableTuples.push(tuple);
        }
      }
      if (prevValidEndMs === null || endMs >= prevValidEndMs) {
        prevValidEndMs = endMs;
      }
    } catch (err) {
      errors.push({
        index: i,
        code: err instanceof BleHrParseError ? err.code : "ERR_BLE_PARSE_UNKNOWN",
        message: `Packet ${i}: ${err.message}`,
      });
    }
  }

  // Fail-closed: if any packet was malformed, truncated, or out-of-order,
  // emit zero correlation tuples and skip HRV acceptance.
  if (errors.length > 0) {
    const result = {
      ok: false,
      source,
      packetCount: packets.length,
      validRecordCount: records.length,
      gatedCount,
      gatedReasons,
      wearableTuples: [],
      hrv: null,
      errors,
    };
    writeFileSync(outputPath, JSON.stringify(result, null, 2) + "\n", "utf-8");
    return;
  }

  const hrv = computeHrvFromRr(records);
  const result = {
    ok: true,
    source,
    packetCount: packets.length,
    validRecordCount: records.length,
    gatedCount,
    gatedReasons,
    wearableTuples,
    hrv,
    errors: [],
  };
  writeFileSync(outputPath, JSON.stringify(result, null, 2) + "\n", "utf-8");
}

main();
