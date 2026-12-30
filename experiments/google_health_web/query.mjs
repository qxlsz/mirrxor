// Isolated prototype — Google Health API v4 REST query & error helpers.
// Strictly follows the live Google Health API v4 Discovery schema (rev 20261217)
// and AIP-160 filter specification (https://developers.google.com/health/filters, 2026-12-16 UTC):
//   - Endpoint paths use kebab-case (e.g. `heart-rate`, `oxygen-saturation`).
//   - AIP-160 `filter` expressions use snake_case (`heart_rate`, `oxygen_saturation`).
//   - Only `>=`, `<`, and `AND` are valid filter operators.
//   - Uses `list` (NOT `:reconcile`) so `DataPoint.dataSource` provenance is preserved.
//   - Defaults to `all-sources` because Google's `filters` and `local-datastores` docs
//     contradict each other on whether `google-sources` includes Health Connect.

import { GOOGLE_HEALTH_SCOPES } from "./oauth.mjs";

export const GOOGLE_HEALTH_API_BASE = "https://health.googleapis.com/v4";

export const DATA_TYPES = Object.freeze({
  HEART_RATE: Object.freeze({
    pathId: "heart-rate",
    filterKey: "heart_rate",
    recordType: "sample",
    filterField: "heart_rate.sample_time.physical_time",
    requiredScope: GOOGLE_HEALTH_SCOPES.HEALTH_METRICS_READ,
  }),
  OXYGEN_SATURATION: Object.freeze({
    pathId: "oxygen-saturation",
    filterKey: "oxygen_saturation",
    recordType: "sample",
    filterField: "oxygen_saturation.sample_time.physical_time",
    requiredScope: GOOGLE_HEALTH_SCOPES.HEALTH_METRICS_READ,
  }),
  DAILY_OXYGEN_SATURATION: Object.freeze({
    pathId: "daily-oxygen-saturation",
    filterKey: "daily_oxygen_saturation",
    recordType: "daily",
    filterField: "daily_oxygen_saturation.date",
    requiredScope: GOOGLE_HEALTH_SCOPES.HEALTH_METRICS_READ,
  }),
});

const DATA_TYPE_BY_PATH = new Map(
  Object.values(DATA_TYPES).map((dt) => [dt.pathId, dt]),
);

export const DATA_SOURCE_FAMILY_IDS = Object.freeze({
  ALL_SOURCES: "all-sources",
  GOOGLE_WEARABLES: "google-wearables",
  GOOGLE_SOURCES: "google-sources",
  SELF_SOURCES: "self-sources",
});

const VALID_FAMILIES = new Set(Object.values(DATA_SOURCE_FAMILY_IDS));
const USER_ID_RE = /^(me|[A-Za-z0-9-]{1,63})$/;
const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

function assertValidUserId(userId) {
  if (typeof userId !== "string" || !USER_ID_RE.test(userId)) {
    throw new TypeError(`Invalid Google Health userId: ${String(userId)}`);
  }
  return userId;
}

function toRfc3339Utc(value, label) {
  let ms;
  if (value instanceof Date) {
    ms = value.getTime();
  } else if (typeof value === "number" && Number.isFinite(value)) {
    ms = value;
  } else if (typeof value === "string") {
    if (!/(Z|[+-]\d\d:\d\d)$/.test(value.trim())) {
      throw new TypeError(`${label} string must include explicit UTC offset or Z`);
    }
    ms = Date.parse(value);
  } else {
    throw new TypeError(`${label} must be Date, epoch ms, or RFC 3339 string`);
  }
  if (!Number.isFinite(ms) || ms < 0) {
    throw new RangeError(`${label} is not a valid timestamp`);
  }
  return { ms, iso: new Date(ms).toISOString() };
}

export function resolveDataType(pathId) {
  const dt = DATA_TYPE_BY_PATH.get(pathId);
  if (!dt) {
    throw new TypeError(`Unsupported Google Health dataType: ${String(pathId)}`);
  }
  return dt;
}

/**
 * Format full `dataSourceFamily` resource name required by Google Health v4.
 * Short names like `"all-sources"` fail with 400 INVALID_ARGUMENT.
 */
export function formatDataSourceFamily(
  familyId = DATA_SOURCE_FAMILY_IDS.ALL_SOURCES,
  userId = "me",
) {
  assertValidUserId(userId);
  if (!VALID_FAMILIES.has(familyId)) {
    throw new TypeError(`Unsupported dataSourceFamily: ${String(familyId)}`);
  }
  return `users/${userId}/dataSourceFamilies/${familyId}`;
}

/**
 * Build AIP-160 filter expression for physical time range `[start, end)` on
 * Sample types (`heart-rate`, `oxygen-saturation`) or calendar date range on
 * Daily types (`daily-oxygen-saturation`).
 */
export function buildTimeRangeFilter(pathId, { start, end }) {
  const dt = resolveDataType(pathId);
  if (dt.recordType === "daily") {
    if (typeof start !== "string" || !ISO_DATE_RE.test(start)) {
      throw new TypeError("Daily start must be YYYY-MM-DD");
    }
    if (end !== undefined && end !== null) {
      if (typeof end !== "string" || !ISO_DATE_RE.test(end)) {
        throw new TypeError("Daily end must be YYYY-MM-DD");
      }
      if (end <= start) {
        throw new RangeError("Daily end date must be strictly greater than start date");
      }
      return `${dt.filterField} >= "${start}" AND ${dt.filterField} < "${end}"`;
    }
    return `${dt.filterField} >= "${start}"`;
  }

  const s = toRfc3339Utc(start, "start");
  if (end !== undefined && end !== null) {
    const e = toRfc3339Utc(end, "end");
    if (e.ms <= s.ms) {
      throw new RangeError("Query end time must be strictly larger than start time");
    }
    return `${dt.filterField} >= "${s.iso}" AND ${dt.filterField} < "${e.iso}"`;
  }
  return `${dt.filterField} >= "${s.iso}"`;
}

/**
 * Build `GET https://health.googleapis.com/v4/users/{user}/dataTypes/{dataType}/dataPoints`
 * URL. Always targets `list` (never `:reconcile`) to preserve `dataSource` provenance.
 */
export function buildDataPointsListUrl({
  dataType = DATA_TYPES.HEART_RATE.pathId,
  userId = "me",
  start,
  end,
  pageSize = 1440,
  pageToken = null,
  dataSourceFamily = DATA_SOURCE_FAMILY_IDS.ALL_SOURCES,
}) {
  const dt = resolveDataType(dataType);
  assertValidUserId(userId);
  if (!Number.isInteger(pageSize) || pageSize < 1 || pageSize > 10000) {
    throw new RangeError("pageSize must be an integer between 1 and 10000");
  }
  const url = new URL(
    `${GOOGLE_HEALTH_API_BASE}/users/${userId}/dataTypes/${dt.pathId}/dataPoints`,
  );
  const params = new URLSearchParams();
  if (start !== undefined && start !== null) {
    params.set("filter", buildTimeRangeFilter(dt.pathId, { start, end }));
  }
  params.set("pageSize", String(pageSize));
  if (dataSourceFamily) {
    params.set(
      "dataSourceFamily",
      formatDataSourceFamily(dataSourceFamily, userId),
    );
  }
  if (pageToken) {
    if (typeof pageToken !== "string") {
      throw new TypeError("pageToken must be a string");
    }
    params.set("pageToken", pageToken);
  }
  url.search = params.toString();
  return url.toString();
}

/**
 * Endpoint to verify the authenticated personal Google Account has an active
 * Google Health profile before querying vitals (`400 ACCOUNT_NOT_LINKED`).
 */
export function buildIdentityUrl(userId = "me") {
  assertValidUserId(userId);
  return `${GOOGLE_HEALTH_API_BASE}/users/${userId}/identity`;
}

/**
 * Classify Google Health API v4 error responses into actionable categories.
 */
export function classifyGoogleHealthError(status, payload) {
  const err = payload?.error ?? {};
  const details = Array.isArray(err.details) ? err.details : [];
  const reasons = [];
  for (const d of details) {
    if (typeof d?.reason === "string") reasons.push(d.reason);
    const detailed = d?.metadata?.detailedReasons;
    if (typeof detailed === "string") reasons.push(detailed);
    if (Array.isArray(detailed)) reasons.push(...detailed.filter((x) => typeof x === "string"));
  }
  const joined = `${err.status || ""} ${err.message || ""} ${reasons.join(" ")}`;

  if (status === 400 && /ACCOUNT_NOT_LINKED/.test(joined)) {
    return {
      code: "ACCOUNT_NOT_LINKED",
      retryable: false,
      action:
        "Prompt user to open the Google Health mobile app with their personal Google Account to create/link a profile, then retry.",
    };
  }
  if (status === 403 && /MISSING_OAUTH_SCOPE|PERMISSION_DENIED/.test(joined)) {
    return {
      code: "MISSING_OAUTH_SCOPE",
      retryable: false,
      action:
        "User withheld health_metrics_and_measurements.readonly or only granted a write scope. Render graceful partial/zero-consent prompt.",
    };
  }
  if (status === 401) {
    return {
      code: "TOKEN_EXPIRED_OR_REVOKED",
      retryable: false,
      action: "Clear in-memory token and prompt user to re-authorize.",
    };
  }
  if (status === 429 || status === 503 || status === 504) {
    return {
      code: status === 429 ? "RATE_LIMITED" : "TRANSIENT_UNAVAILABLE",
      retryable: true,
      action: "Retry with exponential backoff and random jitter.",
    };
  }
  if (status === 400 && /INVALID_DATA_POINT_FILTER|INVALID_TIME_RANGE|INVALID_ARGUMENT/.test(joined)) {
    return {
      code: "INVALID_QUERY",
      retryable: false,
      action: "Inspect AIP-160 filter syntax, snake_case field name, or full dataSourceFamily URI.",
    };
  }
  return {
    code: "UNKNOWN_ERROR",
    retryable: status >= 500,
    action: err.message || `Unexpected HTTP ${status}`,
  };
}
