import CryptoKit
import Foundation

struct WebPairing {
    let origin: String
    let expires: Date
    private let invite: String
    private let key: SymmetricKey

    static var trustedOrigins: [String] {
        trustedOrigins(host: Bundle.main.object(forInfoDictionaryKey: "WebRelayHost") as? String)
    }

    static func trustedOrigins(host: String?) -> [String] {
        var origins = [String]()
        if let host,
           host.range(of: #"\A[a-z0-9-]+(?:\.[a-z0-9-]+)+(?::[0-9]{1,5})?\z"#,
                      options: .regularExpression) != nil,
           let url = URL(string: "https://" + host),
           let parsedHost = url.host {
            let expected = url.port.map { "\(parsedHost):\($0)" } ?? parsedHost
            let validPort = url.port.map { $0 != 443 && (1...65535).contains($0) } ?? true
            if expected == host, validPort {
                origins.append("https://" + host)
            }
        }
        #if DEBUG
        origins += ["http://localhost:8080", "http://127.0.0.1:8080"]
        #endif
        return origins
    }

    init?(_ value: String, trustedOrigins: [String] = WebPairing.trustedOrigins) {
        guard value.utf8.count <= 512,
              let origin = trustedOrigins.first(where: { value.hasPrefix($0 + "/pair#") })
        else { return nil }
        let fields = value.dropFirst(origin.count + "/pair#".count)
            .split(separator: "&", omittingEmptySubsequences: false)
        guard fields.count == 4, fields[0] == "v=1", fields[1].hasPrefix("t="),
              fields[2].hasPrefix("k="), fields[3].hasPrefix("e=") else { return nil }
        let invite = String(fields[1].dropFirst(2))
        let time = String(fields[3].dropFirst(2))
        guard Self.secret(invite) != nil,
              let bytes = Self.secret(String(fields[2].dropFirst(2))),
              time.range(of: #"\A[0-9]{13}\z"#, options: .regularExpression) != nil,
              let ms = Int64(time) else { return nil }
        self.origin = origin
        self.invite = invite
        self.key = SymmetricKey(data: bytes)
        self.expires = Date(timeIntervalSince1970: Double(ms) / 1000)
    }

    static func secret(_ value: String) -> Data? {
        guard value.range(of: #"\A[A-Za-z0-9_-]{43}\z"#, options: .regularExpression) != nil
        else { return nil }
        let padded = value.replacingOccurrences(of: "-", with: "+")
            .replacingOccurrences(of: "_", with: "/") + "="
        guard let data = Data(base64Encoded: padded),
              data.count == 32,
              data.base64EncodedString() == padded
        else { return nil }
        return data
    }

    private func request(path: String, method: String, body: Data? = nil,
                         credentials: (sessionId: String, token: String)? = nil,
                         cursor: Int? = nil) -> URLRequest? {
        guard let url = URL(string: origin + path), url.query == nil else { return nil }
        var req = URLRequest(url: url)
        req.httpMethod = method
        req.cachePolicy = .reloadIgnoringLocalAndRemoteCacheData
        req.httpShouldHandleCookies = false
        req.setValue(origin, forHTTPHeaderField: "Origin")
        if let credentials {
            req.setValue(credentials.sessionId, forHTTPHeaderField: "X-Session-Id")
            req.setValue("Bearer " + credentials.token, forHTTPHeaderField: "Authorization")
        }
        if let cursor {
            req.setValue(String(cursor), forHTTPHeaderField: "X-Cursor")
        }
        if let body {
            guard body.count <= 1024 else { return nil }
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
            req.httpBody = body
        }
        return req
    }

    var joinRequest: URLRequest? {
        request(path: "/api/join", method: "POST", body: Data(#"{"invite":"\#(invite)"}"#.utf8))
    }

    func sendRequest(bpm: Double, date: Date, seq: Int,
                     credentials: (sessionId: String, token: String),
                     now: Date = Date()) throws -> URLRequest? {
        guard let body = try readingBody(bpm: bpm, date: date, seq: seq, now: now) else { return nil }
        return request(path: "/api/send", method: "POST", body: body, credentials: credentials)
    }

    func pollRequest(credentials: (sessionId: String, token: String), cursor: Int = 0) -> URLRequest? {
        request(path: "/api/poll", method: "GET", body: nil, credentials: credentials, cursor: cursor)
    }

    func stopRequest(credentials: (sessionId: String, token: String)) -> URLRequest? {
        request(path: "/api/stop", method: "POST", body: Data("{}".utf8), credentials: credentials)
    }

    func readingBody(bpm: Double, date: Date, seq: Int, now: Date = Date()) throws -> Data? {
        guard seq >= 1, bpm.isFinite, (25...250).contains(bpm),
              date <= now, now.timeIntervalSince(date) < 60 else { return nil }
        let rawMs = date.timeIntervalSince1970 * 1000
        guard rawMs.isFinite else { return nil }
        let ms = Int64(rawMs.rounded())
        guard abs(ms) <= 9_007_199_254_740_991 else { return nil }
        let json = #"{"bpm":\#(bpm),"timestampMs":\#(ms),"source":"watch"}"#
        let aad = Data("v1:\(invite):\(seq)".utf8)
        let box = try AES.GCM.seal(Data(json.utf8), using: key, authenticating: aad)
        guard let bytes = box.combined else { return nil }
        let encoded = bytes.base64EncodedString()
        guard (40...512).contains(encoded.count) else { return nil }
        let payload = Data(#"{"seq":\#(seq),"box":"\#(encoded)"}"#.utf8)
        guard payload.count <= 1024 else { return nil }
        return payload
    }
}

private final class NoRedirect: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

@MainActor
final class WebRelay {
    private struct JoinReply: Decodable {
        let status: String
        let seq: Int
        let now: Int64
        let expiresAt: Int64
        let sessionId: String
        let senderToken: String
    }

    private struct SendReply: Decodable {
        let status: String
        let seq: Int
        let now: Int64
        let expiresAt: Int64
    }

    private struct PollFrame: Decodable {
        let seq: Int
        let box: String
        let at: Int64
    }

    private struct PollReply: Decodable {
        let status: String
        let seq: Int?
        let now: Int64?
        let expiresAt: Int64?
        let frames: [PollFrame]?
    }

    private struct Credentials {
        let sessionId: String
        let senderToken: String
    }

    private let clock = ContinuousClock()
    private let session: URLSession
    private let pairing: WebPairing
    private let pollInterval: Duration
    private let failed: (String) -> Void
    private var credentials: Credentials?
    private var connectTask: Task<Void, Never>?
    private var timeoutTask: Task<Void, Never>?
    private var pollTask: Task<Void, Never>?
    private var sendTask: Task<Void, Never>?
    private var stopTask: Task<Void, Never>?
    private var deadline: ContinuousClock.Instant?
    private var lastPresence: ContinuousClock.Instant?
    private var nextAllowedSend: ContinuousClock.Instant?
    private var acknowledgedSeq = 0
    private var connecting = false
    private var connected = false
    private var sending = false
    private var stopped = false

    nonisolated private static func makeSession(timeout: TimeInterval = 6) -> URLSession {
        let config = URLSessionConfiguration.ephemeral
        config.httpCookieStorage = nil
        config.httpShouldSetCookies = false
        config.urlCredentialStorage = nil
        config.urlCache = nil
        config.requestCachePolicy = .reloadIgnoringLocalAndRemoteCacheData
        config.timeoutIntervalForRequest = timeout
        config.timeoutIntervalForResource = timeout + 4
        return URLSession(configuration: config, delegate: NoRedirect(), delegateQueue: nil)
    }

    init(_ pairing: WebPairing, pollInterval: Duration = .seconds(8), failed: @escaping (String) -> Void) {
        self.pairing = pairing
        self.pollInterval = pollInterval
        self.failed = failed
        self.session = Self.makeSession()
    }

    func connect(ready: @escaping () -> Void) {
        guard !stopped, !connecting, !connected else { return }
        guard let req = pairing.joinRequest else {
            fail("Web pairing failed. Pair again.")
            return
        }
        connecting = true
        let currentSession = session
        connectTask = Task { @MainActor [weak self] in
            let result = try? await currentSession.data(for: req)
            guard let self, !self.stopped, !Task.isCancelled else { return }
            guard let (data, response) = result,
                  let http = response as? HTTPURLResponse,
                  http.statusCode == 200,
                  let reply = try? JSONDecoder().decode(JoinReply.self, from: data),
                  reply.status == "connected",
                  reply.seq == 0,
                  reply.expiresAt > reply.now,
                  WebPairing.secret(reply.sessionId) != nil,
                  WebPairing.secret(reply.senderToken) != nil else {
                self.fail("Web pairing failed. Pair again.")
                return
            }
            let remainingMs = min(Int64(900_000), reply.expiresAt - reply.now)
            guard remainingMs > 0 else {
                self.fail("Web session expired.")
                return
            }
            let now = self.clock.now
            self.credentials = Credentials(sessionId: reply.sessionId, senderToken: reply.senderToken)
            self.connecting = false
            self.connected = true
            self.acknowledgedSeq = 0
            self.lastPresence = now
            self.deadline = now.advanced(by: .milliseconds(remainingMs))
            self.startExpiryTimer(milliseconds: remainingMs)
            self.startPollLoop()
            ready()
        }
    }

    private func startExpiryTimer(milliseconds: Int64) {
        timeoutTask?.cancel()
        timeoutTask = Task { @MainActor [weak self] in
            try? await Task.sleep(for: .milliseconds(milliseconds), clock: .continuous)
            guard let self, !self.stopped, !Task.isCancelled else { return }
            self.fail("Web pairing expired.")
        }
    }

    private func startPollLoop() {
        pollTask?.cancel()
        let interval = pollInterval
        pollTask = Task { @MainActor [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: interval, clock: .continuous)
                guard let self, !self.stopped, !Task.isCancelled else { return }
                await self.pollOnce()
            }
        }
    }

    private func pollOnce() async {
        guard !stopped, connected, let creds = credentials else { return }
        if let deadline, clock.now >= deadline {
            fail("Web pairing expired.")
            return
        }
        guard let req = pairing.pollRequest(credentials: (creds.sessionId, creds.senderToken), cursor: 0) else {
            fail("Web session disconnected.")
            return
        }
        let currentSession = session
        let result = try? await currentSession.data(for: req)
        guard !stopped, !Task.isCancelled else { return }
        guard let (data, response) = result,
              let http = response as? HTTPURLResponse,
              http.statusCode == 200,
              let reply = try? JSONDecoder().decode(PollReply.self, from: data) else {
            fail("Web session disconnected.")
            return
        }
        if reply.status == "stopped" {
            fail("Web session disconnected.", notifyServer: false)
            return
        }
        guard reply.status == "connected",
              let seq = reply.seq,
              let now = reply.now,
              let expiresAt = reply.expiresAt,
              let frames = reply.frames,
              seq >= acknowledgedSeq,
              expiresAt > now,
              frames.isEmpty else {
            fail("Web session disconnected.")
            return
        }
        lastPresence = clock.now
    }

    func ping() {
        guard !stopped, connected else { return }
        let now = clock.now
        if let deadline, now >= deadline {
            fail("Web pairing expired.")
            return
        }
        if let lastPresence, now >= lastPresence.advanced(by: .seconds(25)) {
            fail("Web connection timed out.")
        }
    }

    func send(_ frame: Data, at date: Date, now: Date = Date()) -> Bool {
        struct Sample: Decodable { let bpm: Double }
        let monoNow = clock.now
        guard !stopped, connected, !sending, let creds = credentials,
              let deadline, monoNow < deadline else { return false }
        if let nextAllowedSend, monoNow < nextAllowedSend { return false }
        let nextSeq = acknowledgedSeq + 1
        guard let sample = try? JSONDecoder().decode(Sample.self, from: frame),
              let req = try? pairing.sendRequest(
                  bpm: sample.bpm, date: date, seq: nextSeq,
                  credentials: (creds.sessionId, creds.senderToken), now: now
              ) else { return false }
        sending = true
        nextAllowedSend = monoNow.advanced(by: .milliseconds(210))
        let currentSession = session
        sendTask = Task { @MainActor [weak self] in
            let result = try? await currentSession.data(for: req)
            guard let self, !self.stopped, !Task.isCancelled else { return }
            guard let (data, response) = result,
                  let http = response as? HTTPURLResponse,
                  http.statusCode == 200,
                  let reply = try? JSONDecoder().decode(SendReply.self, from: data),
                  reply.status == "connected",
                  reply.seq == nextSeq,
                  reply.expiresAt > reply.now else {
                self.fail("Web session disconnected.")
                return
            }
            self.acknowledgedSeq = nextSeq
            self.sending = false
            self.lastPresence = self.clock.now
        }
        return true
    }

    private func fail(_ message: String, notifyServer: Bool = true) {
        guard !stopped else { return }
        teardown(notifyServer: notifyServer)
        failed(message)
    }

    func stop() {
        teardown(notifyServer: true)
    }

    func finishStop() async {
        await stopTask?.value
    }

    private func teardown(notifyServer: Bool) {
        guard !stopped else { return }
        stopped = true
        connecting = false
        connected = false
        sending = false
        connectTask?.cancel()
        connectTask = nil
        timeoutTask?.cancel()
        timeoutTask = nil
        pollTask?.cancel()
        pollTask = nil
        sendTask?.cancel()
        sendTask = nil
        let activeCreds = credentials
        credentials = nil
        session.invalidateAndCancel()
        guard notifyServer, let activeCreds,
              let req = pairing.stopRequest(credentials: (activeCreds.sessionId, activeCreds.senderToken))
        else { return }
        stopTask = Task.detached {
            let stopSession = Self.makeSession(timeout: 4)
            defer { stopSession.finishTasksAndInvalidate() }
            _ = try? await stopSession.data(for: req)
        }
    }
}
