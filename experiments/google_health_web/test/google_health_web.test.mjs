import { describe, it } from "node:test";
import assert from "node:assert/strict";

import {
  GOOGLE_HEALTH_SCOPES,
  HEALTH_METRICS_READ_BUNDLED_TYPES,
  VERIFICATION_LIMITS,
  assertSeparateProjectConfig,
  buildAuthorizationUrl,
  buildConsentDisclosure,
  buildGisTokenClientConfig,
  generatePkcePair,
  generateState,
} from "../oauth.mjs";

import {
  DATA_SOURCE_FAMILY_IDS,
  DATA_TYPES,
  buildDataPointsListUrl,
  buildIdentityUrl,
  buildTimeRangeFilter,
  classifyGoogleHealthError,
  formatDataSourceFamily,
} from "../query.mjs";

import {
  normalizeDataSource,
  parseBeatsPerMinute,
  parseDailyOxygenSaturationResponse,
  parseHeartRateResponse,
  parseOxygenSaturationResponse,
  parseRfc3339Ms,
  parseUtcOffsetSeconds,
  toCorrelationSamples,
  toHrTuple,
} from "../parser.mjs";

describe("Google Health v4 OAuth config & scope guards", () => {
  it("enforces separate GCP project from MirrXor sign-in and blocks unapproved production mode", () => {
    assert.throws(
      () =>
        assertSeparateProjectConfig({
          clientId: "12345.apps.googleusercontent.com",
          existingSignInClientId: "12345.apps.googleusercontent.com",
          mode: "testing",
        }),
      /separate Google Cloud project/,
    );

    assert.throws(
      () =>
        assertSeparateProjectConfig({
          clientId: "health-proj.apps.googleusercontent.com",
          existingSignInClientId: "mirrxor-signin.apps.googleusercontent.com",
          mode: "production",
          casaApproved: false,
        }),
      /CASA Tier 2\/3/,
    );

    const testingCfg = assertSeparateProjectConfig({
      clientId: "health-proj.apps.googleusercontent.com",
      existingSignInClientId: "mirrxor-signin.apps.googleusercontent.com",
      redirectUri: "https://mirrxor.com/api/google-health/callback",
      mode: "testing",
    });
    assert.equal(testingCfg.maxUsers, 100);
    assert.equal(VERIFICATION_LIMITS.workspaceAccountsSupported, false);
  });

  it("builds PKCE S256 authorization URL with exact verified health_metrics_and_measurements.readonly scope", () => {
    const pkce = generatePkcePair();
    const state = generateState();
    const urlStr = buildAuthorizationUrl({
      clientId: "health-only-client.apps.googleusercontent.com",
      existingSignInClientId: "mirrxor-signin-client.apps.googleusercontent.com",
      redirectUri: "https://mirrxor.com/oauth/health/callback",
      state,
      codeChallenge: pkce.codeChallenge,
    });
    const url = new URL(urlStr);
    assert.equal(url.origin + url.pathname, "https://accounts.google.com/o/oauth2/v2/auth");
    assert.equal(
      url.searchParams.get("scope"),
      "https://www.googleapis.com/auth/googlehealth.health_metrics_and_measurements.readonly",
    );
    assert.equal(url.searchParams.get("code_challenge_method"), "S256");
    assert.equal(url.searchParams.get("access_type"), "online");
    assert.equal(url.searchParams.get("include_granted_scopes"), "false");
  });

  it("rejects insecure redirect URIs and unknown scopes", () => {
    const pkce = generatePkcePair();
    const state = generateState();
    assert.throws(
      () =>
        buildAuthorizationUrl({
          clientId: "health-only.apps.googleusercontent.com",
          redirectUri: "http://evil.example.com/cb",
          state,
          codeChallenge: pkce.codeChallenge,
        }),
      /HTTPS/,
    );
    assert.throws(
      () =>
        buildGisTokenClientConfig({
          clientId: "health-only.apps.googleusercontent.com",
          scopes: ["https://www.googleapis.com/auth/fitness.heart_rate.read"],
        }),
      /Unsupported/,
    );
  });

  it("builds browser-direct GIS token config and accurate bundled-vitals disclosure", () => {
    const gis = buildGisTokenClientConfig({
      clientId: "health-only.apps.googleusercontent.com",
      existingSignInClientId: "mirrxor-signin.apps.googleusercontent.com",
    });
    assert.equal(gis.scope, GOOGLE_HEALTH_SCOPES.HEALTH_METRICS_READ);
    assert.equal(gis.notes.browserDirectCorsVerified, true);
    assert.equal(gis.notes.testingModeUserCap, 100);

    const disclosure = buildConsentDisclosure();
    assert.match(disclosure.scopeBreadthWarning, /does not offer a heart-rate-only permission/);
    assert.equal(disclosure.bundledTypes.length, 17);
    assert.ok(HEALTH_METRICS_READ_BUNDLED_TYPES.includes("heart-rate"));
    assert.ok(HEALTH_METRICS_READ_BUNDLED_TYPES.includes("oxygen-saturation"));
    assert.match(disclosure.limitedUseNotice, /Google Health API Developer and User Data Policy/);
  });
});

describe("Google Health v4 REST query builder & error classifier", () => {
  it("builds AIP-160 snake_case filter on kebab-case heart-rate list endpoint with all-sources default", () => {
    const urlStr = buildDataPointsListUrl({
      dataType: DATA_TYPES.HEART_RATE.pathId,
      start: "2026-12-29T18:00:00Z",
      end: "2026-12-29T18:05:00Z",
      pageSize: 500,
    });
    const url = new URL(urlStr);
    assert.equal(
      url.origin + url.pathname,
      "https://health.googleapis.com/v4/users/me/dataTypes/heart-rate/dataPoints",
    );
    assert.equal(
      url.searchParams.get("filter"),
      'heart_rate.sample_time.physical_time >= "2026-12-29T18:00:00.000Z" AND heart_rate.sample_time.physical_time < "2026-12-29T18:05:00.000Z"',
    );
    assert.equal(
      url.searchParams.get("dataSourceFamily"),
      "users/me/dataSourceFamilies/all-sources",
    );
    assert.equal(url.searchParams.get("startTime"), null);
    assert.equal(url.searchParams.get("endTime"), null);
  });

  it("rejects reversed ranges, timezone-less timestamps, and invalid dataSourceFamily", () => {
    assert.throws(
      () =>
        buildTimeRangeFilter("heart-rate", {
          start: "2026-12-29T18:05:00Z",
          end: "2026-12-29T18:00:00Z",
        }),
      /strictly larger/,
    );
    assert.throws(
      () =>
        buildTimeRangeFilter("heart-rate", {
          start: "2026-12-29T18:00:00",
          end: "2026-12-29T18:05:00Z",
        }),
      /explicit UTC offset/,
    );
    assert.throws(() => formatDataSourceFamily("FITBIT"), /Unsupported dataSourceFamily/);
  });

  it("builds daily-oxygen-saturation date filter and identity endpoint", () => {
    const f = buildTimeRangeFilter("daily-oxygen-saturation", {
      start: "2026-12-28",
      end: "2026-12-29",
    });
    assert.equal(
      f,
      'daily_oxygen_saturation.date >= "2026-12-28" AND daily_oxygen_saturation.date < "2026-12-29"',
    );
    assert.equal(buildIdentityUrl(), "https://health.googleapis.com/v4/users/me/identity");
    assert.equal(
      formatDataSourceFamily(DATA_SOURCE_FAMILY_IDS.GOOGLE_WEARABLES, "12345"),
      "users/12345/dataSourceFamilies/google-wearables",
    );
  });

  it("classifies ACCOUNT_NOT_LINKED, MISSING_OAUTH_SCOPE, and 429 rate limits", () => {
    const unlinked = classifyGoogleHealthError(400, {
      error: {
        code: 400,
        status: "FAILED_PRECONDITION",
        details: [{ reason: "ACCOUNT_NOT_LINKED" }],
      },
    });
    assert.equal(unlinked.code, "ACCOUNT_NOT_LINKED");
    assert.equal(unlinked.retryable, false);

    const missingScope = classifyGoogleHealthError(403, {
      error: { details: [{ reason: "MISSING_OAUTH_SCOPE" }] },
    });
    assert.equal(missingScope.code, "MISSING_OAUTH_SCOPE");

    const throttled = classifyGoogleHealthError(429, {
      error: { status: "RESOURCE_EXHAUSTED" },
    });
    assert.equal(throttled.code, "RATE_LIMITED");
    assert.equal(throttled.retryable, true);
  });
});

describe("Google Health v4 HR & SpO2 parser with [start, end, bpm, source] fidelity", () => {
  it("parses multi-source HR fixture (Pixel/Fitbit, Galaxy Health Connect, Oura Health Connect, Apple HealthKit) and excludes MANUAL entries by default", () => {
    const fixture = {
      dataPoints: [
        {
          name: "users/me/dataTypes/heart-rate/dataPoints/hr-galaxy-1",
          dataSource: {
            platform: "HEALTH_CONNECT",
            recordingMethod: "PASSIVELY_MEASURED",
            application: { packageName: "com.sec.android.app.shealth" },
            device: {
              formFactor: "WATCH",
              manufacturer: "Samsung",
              displayName: "Galaxy Watch 7",
            },
          },
          heartRate: {
            sampleTime: {
              physicalTime: "2026-12-29T18:01:00Z",
              utcOffset: "-28800s",
            },
            beatsPerMinute: "68",
            metadata: {
              motionContext: "SEDENTARY",
              sensorLocation: "WRIST",
            },
          },
        },
        {
          name: "users/me/dataTypes/heart-rate/dataPoints/hr-pixel-1",
          dataSource: {
            platform: "FITBIT",
            recordingMethod: "ACTIVELY_MEASURED",
            application: { packageName: "com.google.fitbit" },
            device: {
              formFactor: "WATCH",
              manufacturer: "Google",
              displayName: "Pixel Watch 4",
            },
          },
          heartRate: {
            sampleTime: {
              physicalTime: "2026-12-29T18:00:01Z",
              utcOffset: "-28800s",
            },
            beatsPerMinute: "72",
            metadata: {
              motionContext: "SEDENTARY",
              sensorLocation: "WRIST",
            },
          },
        },
        {
          name: "users/me/dataTypes/heart-rate/dataPoints/hr-oura-1",
          dataSource: {
            platform: "HEALTH_CONNECT",
            recordingMethod: "PASSIVELY_MEASURED",
            application: { packageName: "com.ouraring.oura" },
            device: {
              formFactor: "RING",
              manufacturer: "Oura",
            },
          },
          heartRate: {
            sampleTime: {
              physicalTime: "2026-12-29T18:00:30Z",
              utcOffset: "-28800s",
            },
            beatsPerMinute: "70",
            metadata: {
              sensorLocation: "FINGER",
            },
          },
        },
        {
          name: "users/me/dataTypes/heart-rate/dataPoints/hr-apple-1",
          dataSource: {
            platform: "HEALTH_KIT",
            recordingMethod: "PASSIVELY_MEASURED",
            application: { packageName: "com.apple.health" },
            device: { formFactor: "WATCH", manufacturer: "Apple" },
          },
          heartRate: {
            sampleTime: {
              physicalTime: "2026-12-29T18:00:01Z",
              utcOffset: "-28800s",
            },
            beatsPerMinute: "72",
          },
        },
        {
          name: "users/me/dataTypes/heart-rate/dataPoints/hr-manual-1",
          dataSource: {
            platform: "GOOGLE_WEB_API",
            recordingMethod: "MANUAL",
            application: { googleWebClientId: "some-client-id" },
          },
          heartRate: {
            sampleTime: {
              physicalTime: "2026-12-29T18:02:00Z",
              utcOffset: "0s",
            },
            beatsPerMinute: "80",
          },
        },
      ],
      nextPageToken: "page-2-tok",
    };

    const parsed = parseHeartRateResponse(fixture);
    assert.equal(parsed.nextPageToken, "page-2-tok");
    assert.equal(parsed.stats.totalRaw, 5);
    assert.equal(parsed.stats.accepted, 4);
    assert.equal(parsed.stats.excludedManual, 1);

    // Distinct platforms at the same timestamp (FITBIT + HEALTH_KIT at 18:00:01Z) are both preserved
    assert.equal(parsed.samples[0].startIso, "2026-12-29T18:00:01.000Z");
    assert.equal(parsed.samples[1].startIso, "2026-12-29T18:00:01.000Z");

    const oura = parsed.samples.find((s) => s.source.appId === "com.ouraring.oura");
    assert.ok(oura);
    assert.equal(oura.source.platform, "HEALTH_CONNECT");
    assert.equal(oura.source.deviceFormFactor, "RING");
    assert.equal(oura.source.isThirdPartyLocalSync, true);
    assert.equal(oura.sensorLocation, "FINGER");

    const galaxy = parsed.samples.find(
      (s) => s.source.appId === "com.sec.android.app.shealth",
    );
    assert.ok(galaxy);
    const [start, end, bpm, source] = toHrTuple(galaxy);
    assert.equal(start, Date.parse("2026-12-29T18:01:00Z"));
    assert.equal(end, start);
    assert.equal(bpm, 68);
    assert.equal(source.deviceDisplayName, "Galaxy Watch 7");
    assert.equal(galaxy.utcOffsetSeconds, -28800);

    const corr = toCorrelationSamples(parsed.samples);
    assert.equal(corr.length, 4);
    assert.equal(corr[0].timestampMs, parsed.samples[0].start);
    assert.ok(corr[0].source.label);

    // Opting into manual entries includes the 5th sample cleanly flagged as isManual
    const withManual = parseHeartRateResponse(fixture, { includeManual: true });
    assert.equal(withManual.samples.length, 5);
    assert.equal(withManual.samples[4].source.isManual, true);
    assert.equal(withManual.samples[4].source.appIdKind, "googleWebClientId");
  });

  it("handles reconciled points lacking dataSource and rejects malformed records fail-closed", () => {
    const reconciledLike = {
      dataPoints: [
        {
          dataPointName: "users/me/dataTypes/heart-rate/dataPoints/rec-1",
          heartRate: {
            sampleTime: { physicalTime: "2026-12-29T18:00:00Z", utcOffset: "0s" },
            beatsPerMinute: "65",
          },
        },
        {
          // Missing timezone offset -> rejected
          heartRate: {
            sampleTime: { physicalTime: "2026-12-29T18:00:05", utcOffset: "0s" },
            beatsPerMinute: "66",
          },
        },
        {
          // Out-of-range BPM -> rejected
          heartRate: {
            sampleTime: { physicalTime: "2026-12-29T18:00:10Z", utcOffset: "0s" },
            beatsPerMinute: "350",
          },
        },
        {
          // Float BPM string -> rejected (int64 only)
          heartRate: {
            sampleTime: { physicalTime: "2026-12-29T18:00:15Z", utcOffset: "0s" },
            beatsPerMinute: "72.5",
          },
        },
      ],
    };

    const strict = parseHeartRateResponse(reconciledLike, { requireProvenance: true });
    assert.equal(strict.samples.length, 0);
    assert.equal(strict.stats.excludedMissingProvenance, 1);
    assert.equal(strict.stats.rejectedInvalid, 3);

    const permissive = parseHeartRateResponse(reconciledLike);
    assert.equal(permissive.samples.length, 1);
    assert.equal(permissive.samples[0].source.provenancePresent, false);
    assert.equal(permissive.samples[0].source.platform, "PLATFORM_UNSPECIFIED");
  });

  it("parses intraday oxygen-saturation (flagging Fitbit nocturnal-only) and daily-oxygen-saturation summaries", () => {
    const spo2Fixture = {
      dataPoints: [
        {
          name: "users/me/dataTypes/oxygen-saturation/dataPoints/spo2-1",
          dataSource: {
            platform: "FITBIT",
            recordingMethod: "PASSIVELY_MEASURED",
            device: { formFactor: "WATCH", displayName: "Pixel Watch 4" },
          },
          oxygenSaturation: {
            sampleTime: { physicalTime: "2026-12-29T03:00:00Z", utcOffset: "-28800s" },
            percentage: 98.2,
          },
        },
        {
          // Invalid below physiological floor (<50%)
          dataSource: { platform: "FITBIT", recordingMethod: "PASSIVELY_MEASURED" },
          oxygenSaturation: {
            sampleTime: { physicalTime: "2026-12-29T03:01:00Z", utcOffset: "-28800s" },
            percentage: 12.0,
          },
        },
      ],
    };

    const parsedSpo2 = parseOxygenSaturationResponse(spo2Fixture);
    assert.equal(parsedSpo2.samples.length, 1);
    assert.equal(parsedSpo2.stats.rejectedInvalid, 1);
    assert.equal(parsedSpo2.samples[0].spo2Pct, 98.2);
    assert.equal(parsedSpo2.samples[0].nocturnalOnlyLikely, true);

    const dailyFixture = {
      dataPoints: [
        {
          name: "users/me/dataTypes/daily-oxygen-saturation/dataPoints/d-1",
          dataSource: { platform: "FITBIT", recordingMethod: "DERIVED" },
          dailyOxygenSaturation: {
            date: { year: 2026, month: 12, day: 29 },
            averagePercentage: 97.4,
            lowerBoundPercentage: 95.0,
            upperBoundPercentage: 99.0,
            standardDeviationPercentage: 0.9,
          },
        },
      ],
    };
    const daily = parseDailyOxygenSaturationResponse(dailyFixture);
    assert.equal(daily.summaries.length, 1);
    assert.equal(daily.summaries[0].date, "2026-12-29");
    assert.equal(daily.summaries[0].cadence, "daily_sleep_summary");
    assert.equal(daily.summaries[0].averagePercentage, 97.4);
  });

  it("validates low-level timestamp, offset, bpm, and provenance primitives", () => {
    assert.ok(Number.isFinite(parseRfc3339Ms("2026-12-29T18:00:00.123Z")));
    assert.ok(Number.isNaN(parseRfc3339Ms("2026-12-29 18:00:00Z")));
    assert.equal(parseUtcOffsetSeconds("-28800s"), -28800);
    assert.equal(parseUtcOffsetSeconds("0s"), 0);
    assert.ok(Number.isNaN(parseUtcOffsetSeconds("99999s")));
    assert.equal(parseBeatsPerMinute("72"), 72);
    assert.equal(parseBeatsPerMinute(72), 72);
    assert.ok(Number.isNaN(parseBeatsPerMinute("0")));
    assert.ok(Number.isNaN(parseBeatsPerMinute("72.1")));
    assert.equal(normalizeDataSource(null).provenancePresent, false);
  });
});
