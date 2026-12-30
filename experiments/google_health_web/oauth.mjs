// Isolated prototype — Google Health API v4 OAuth 2.0 scope & client helpers.
// Verified against live official Google Health docs (2026-12-29):
//   - https://developers.google.com/health/setup (updated 2026-12-17 UTC)
//   - https://developers.google.com/health/scopes (updated 2026-11-10 UTC)
//   - https://developers.google.com/health/app-verification (updated 2026-11-04 UTC)
//   - https://health.googleapis.com/$discovery/rest?version=v4 (rev 20261217)
//
// Deployment status: CONDITIONAL-GO (owner / <=100 test users only, separate GCP project).
// Public launch (>100 users) requires Google OAuth verification + annual CASA Tier 2/3 ($500-$4,500/yr).

import { createHash, randomBytes } from "node:crypto";

export const GOOGLE_OAUTH_AUTH_ENDPOINT =
  "https://accounts.google.com/o/oauth2/v2/auth";
export const GOOGLE_OAUTH_TOKEN_ENDPOINT =
  "https://oauth2.googleapis.com/token";
export const GOOGLE_HEALTH_SCOPE_PREFIX =
  "https://www.googleapis.com/auth/googlehealth";

export const GOOGLE_HEALTH_SCOPES = Object.freeze({
  // Required for BOTH `heart-rate` and `oxygen-saturation` (plus 15 other vitals/measurement types).
  // No heart-rate-only scope exists in Google Health API v4.
  HEALTH_METRICS_READ: `${GOOGLE_HEALTH_SCOPE_PREFIX}.health_metrics_and_measurements.readonly`,
  ACTIVITY_READ: `${GOOGLE_HEALTH_SCOPE_PREFIX}.activity_and_fitness.readonly`,
  SLEEP_READ: `${GOOGLE_HEALTH_SCOPE_PREFIX}.sleep.readonly`,
  PROFILE_READ: `${GOOGLE_HEALTH_SCOPE_PREFIX}.profile.readonly`,
});

export const HEALTH_METRICS_READ_BUNDLED_TYPES = Object.freeze([
  "blood-glucose",
  "body-fat",
  "core-body-temperature",
  "daily-heart-rate-variability",
  "daily-heart-rate-zones",
  "daily-oxygen-saturation",
  "daily-respiratory-rate",
  "daily-resting-heart-rate",
  "daily-sleep-temperature-derivations",
  "heart-rate",
  "heart-rate-notification",
  "heart-rate-variability",
  "height",
  "oxygen-saturation",
  "respiratory-rate-sleep-summary",
  "skin-temperature-sensors",
  "weight",
]);

export const VERIFICATION_LIMITS = Object.freeze({
  unverifiedUserCap: 100,
  testingRefreshTokenDays: 7,
  unverifiedProjectMaxQps: 250,
  unverifiedPerUserMaxQps: 2.5,
  casaAnnualUsdRange: [500, 4500],
  workspaceAccountsSupported: false,
});

const VALID_SCOPES = new Set(Object.values(GOOGLE_HEALTH_SCOPES));

function isAllowedRedirectUri(uri) {
  let parsed;
  try {
    parsed = new URL(uri);
  } catch {
    return false;
  }
  if (parsed.hash) return false;
  if (parsed.protocol === "https:") return true;
  if (
    parsed.protocol === "http:" &&
    (parsed.hostname === "localhost" || parsed.hostname === "127.0.0.1")
  ) {
    return true;
  }
  return false;
}

/**
 * Guard against contaminating MirrXor's production Google Sign-In project
 * (`openid email profile`) with unverified restricted Google Health scopes,
 * and prevent accidental unverified public deployment past the 100-user gate.
 */
export function assertSeparateProjectConfig({
  clientId,
  existingSignInClientId = null,
  redirectUri = null,
  mode = "testing",
  casaApproved = false,
} = {}) {
  if (typeof clientId !== "string" || !clientId.trim()) {
    throw new TypeError("clientId must be a non-empty OAuth 2.0 Client ID");
  }
  const normalizedClientId = clientId.trim();
  if (
    existingSignInClientId &&
    normalizedClientId === String(existingSignInClientId).trim()
  ) {
    throw new Error(
      "Google Health OAuth must use a separate Google Cloud project and Client ID from MirrXor's existing Google Sign-In client",
    );
  }
  if (redirectUri !== null && !isAllowedRedirectUri(redirectUri)) {
    throw new TypeError(
      "redirectUri must be an HTTPS URL (or http://localhost / 127.0.0.1 for local testing) without a fragment",
    );
  }
  if (mode !== "testing" && mode !== "production") {
    throw new TypeError('mode must be "testing" or "production"');
  }
  if (mode === "production" && casaApproved !== true) {
    throw new Error(
      "Production mode (>100 users) requires Google OAuth restricted-scope verification and CASA Tier 2/3 Letter of Validation (set casaApproved: true only after approval)",
    );
  }
  return {
    clientId: normalizedClientId,
    redirectUri,
    mode,
    maxUsers: mode === "testing" ? VERIFICATION_LIMITS.unverifiedUserCap : null,
  };
}

export function generateState(bytes = 32) {
  if (!Number.isInteger(bytes) || bytes < 16 || bytes > 64) {
    throw new RangeError("state length must be 16..64 bytes");
  }
  return randomBytes(bytes).toString("base64url");
}

export function generatePkcePair() {
  const codeVerifier = randomBytes(32).toString("base64url");
  const codeChallenge = createHash("sha256")
    .update(codeVerifier)
    .digest("base64url");
  return {
    codeVerifier,
    codeChallenge,
    codeChallengeMethod: "S256",
  };
}

export function normalizeScopes(scopes = [GOOGLE_HEALTH_SCOPES.HEALTH_METRICS_READ]) {
  if (!Array.isArray(scopes) || scopes.length === 0) {
    throw new TypeError("scopes must be a non-empty array");
  }
  const deduped = [];
  for (const s of scopes) {
    if (typeof s !== "string" || !VALID_SCOPES.has(s)) {
      throw new TypeError(`Unsupported or unrecognized Google Health scope: ${String(s)}`);
    }
    if (!deduped.includes(s)) deduped.push(s);
  }
  return deduped;
}

/**
 * Build Google OAuth 2.0 Authorization Code + PKCE URL for Google Health API v4.
 * Defaults to online access (no refresh token needed for ephemeral browser comparison).
 */
export function buildAuthorizationUrl({
  clientId,
  existingSignInClientId = null,
  redirectUri,
  scopes = [GOOGLE_HEALTH_SCOPES.HEALTH_METRICS_READ],
  state,
  codeChallenge,
  accessType = "online",
  prompt = "consent",
  includeGrantedScopes = false,
  mode = "testing",
  casaApproved = false,
}) {
  assertSeparateProjectConfig({
    clientId,
    existingSignInClientId,
    redirectUri,
    mode,
    casaApproved,
  });
  if (typeof redirectUri !== "string" || !redirectUri) {
    throw new TypeError("redirectUri is required for authorization code flow");
  }
  if (typeof state !== "string" || state.length < 22) {
    throw new TypeError("state must be a high-entropy token (>=22 chars)");
  }
  if (typeof codeChallenge !== "string" || codeChallenge.length < 43) {
    throw new TypeError("codeChallenge (PKCE S256) is required");
  }
  if (accessType !== "online" && accessType !== "offline") {
    throw new TypeError('accessType must be "online" or "offline"');
  }
  const validScopes = normalizeScopes(scopes);
  const url = new URL(GOOGLE_OAUTH_AUTH_ENDPOINT);
  const params = new URLSearchParams({
    client_id: clientId.trim(),
    redirect_uri: redirectUri,
    response_type: "code",
    scope: validScopes.join(" "),
    state,
    code_challenge: codeChallenge,
    code_challenge_method: "S256",
    access_type: accessType,
    include_granted_scopes: includeGrantedScopes ? "true" : "false",
  });
  if (prompt) params.set("prompt", prompt);
  url.search = params.toString();
  return url.toString();
}

/**
 * Browser-direct Google Identity Services (GIS) Token Model config.
 * Because `health.googleapis.com` returns CORS allow-origin headers, a browser
 * page can hold an ephemeral access token strictly in memory without routing
 * readings or client secrets through a backend server.
 */
export function buildGisTokenClientConfig({
  clientId,
  existingSignInClientId = null,
  scopes = [GOOGLE_HEALTH_SCOPES.HEALTH_METRICS_READ],
  prompt = "consent",
  mode = "testing",
  casaApproved = false,
}) {
  assertSeparateProjectConfig({
    clientId,
    existingSignInClientId,
    redirectUri: null,
    mode,
    casaApproved,
  });
  const validScopes = normalizeScopes(scopes);
  return {
    client_id: clientId.trim(),
    scope: validScopes.join(" "),
    prompt,
    include_granted_scopes: false,
    error_callback_required: true,
    notes: {
      browserDirectCorsVerified: true,
      accessTokenStorage: "in-memory-only",
      workspaceAccountsSupported: false,
      testingModeUserCap:
        mode === "testing" ? VERIFICATION_LIMITS.unverifiedUserCap : null,
    },
  };
}

/**
 * Build mandatory prominent in-app disclosure text required by Google Health
 * Developer and User Data Policy (2026-03-24 UTC) immediately prior to OAuth consent.
 */
export function buildConsentDisclosure({
  appName = "MirrXor",
  scopes = [GOOGLE_HEALTH_SCOPES.HEALTH_METRICS_READ],
  purpose = "compare wearable heart rate readings against your local camera pulse session on this device",
} = {}) {
  const validScopes = normalizeScopes(scopes);
  const includesVitalsBundle = validScopes.includes(
    GOOGLE_HEALTH_SCOPES.HEALTH_METRICS_READ,
  );
  return {
    headline: `${appName} requests read-only access to Google Health measurements`,
    summary: `${appName} reads Google Health data to ${purpose}. Readings stay in your browser session and are not sold or used for advertising.`,
    scopeBreadthWarning: includesVitalsBundle
      ? "Google Health API does not offer a heart-rate-only permission: granting health_metrics_and_measurements.readonly allows read access to heart rate, SpO2, HRV, blood glucose, weight, body temperature, and related vitals. MirrXor only queries heart-rate (and optional oxygen-saturation) endpoints."
      : null,
    bundledTypes: includesVitalsBundle ? [...HEALTH_METRICS_READ_BUNDLED_TYPES] : [],
    limitedUseNotice:
      "The use of information received from Google Health API and/or Developer Tools will adhere to the Google Health API Developer and User Data Policy, including the Limited Use requirements.",
    accountRequirement:
      "Requires a personal Google Account previously linked in the Google Health mobile app (Google Workspace accounts are not supported).",
  };
}
