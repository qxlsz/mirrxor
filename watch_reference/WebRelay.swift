import CryptoKit
import Foundation

struct WebPairing {
    let origin: String
    let expires: Date
    private let token: String
    private let key: SymmetricKey

    static var trustedOrigins: [String] {
        var origins = [String]()
        if let host = Bundle.main.object(forInfoDictionaryKey: "WebRelayHost") as? String,
           host.range(of: #"\A[a-z0-9-]+(?:\.[a-z0-9-]+)+(?::[0-9]{1,5})?\z"#,
                      options: .regularExpression) != nil {
            origins.append("https://" + host)
        }
        #if DEBUG
        origins += ["http://localhost:8080", "http://127.0.0.1:8080"]
        #endif
        return origins
    }

    init?(_ value: String, now: Date = Date()) {
        guard value.utf8.count <= 512,
              let origin = Self.trustedOrigins.first(where: { value.hasPrefix($0 + "/pair#") })
        else { return nil }
        let fields = value.dropFirst(origin.count + "/pair#".count)
            .split(separator: "&", omittingEmptySubsequences: false)
        guard fields.count == 4, fields[0] == "v=1", fields[1].hasPrefix("t="),
              fields[2].hasPrefix("k="), fields[3].hasPrefix("e=") else { return nil }
        let token = String(fields[1].dropFirst(2))
        let time = fields[3].dropFirst(2)
        guard Self.secret(token) != nil, let bytes = Self.secret(String(fields[2].dropFirst(2))),
              let ms = Int64(time), String(ms) == time else { return nil }
        let expires = Date(timeIntervalSince1970: Double(ms) / 1000)
        guard expires > now, expires.timeIntervalSince(now) <= 125 else { return nil }
        self.origin = origin
        self.token = token
        self.key = SymmetricKey(data: bytes)
        self.expires = expires
    }

    private static func secret(_ value: String) -> Data? {
        guard value.range(of: #"\A[A-Za-z0-9_-]{43}\z"#, options: .regularExpression) != nil
        else { return nil }
        let padded = value.replacingOccurrences(of: "-", with: "+")
            .replacingOccurrences(of: "_", with: "/") + "="
        guard let data = Data(base64Encoded: padded), data.base64EncodedString() == padded
        else { return nil }
        return data
    }

    var request: URLRequest {
        var request = URLRequest(url: URL(string: "ws" + origin.dropFirst(4) + "/relay")!)
        request.setValue(origin, forHTTPHeaderField: "Origin")
        return request
    }

    var join: String { #"{"type":"join","token":"\#(token)"}"# }

    func message(bpm: Double, date: Date, seq: Int, now: Date = Date()) throws -> String? {
        guard (25...250).contains(bpm), date <= now, now.timeIntervalSince(date) < 60 else { return nil }
        let ms = Int64((date.timeIntervalSince1970 * 1000).rounded())
        let json = #"{"bpm":\#(bpm),"timestampMs":\#(ms),"source":"watch"}"#
        let aad = Data("v1:\(token):\(seq)".utf8)
        let box = try AES.GCM.seal(Data(json.utf8), using: key, authenticating: aad)
        guard let bytes = box.combined else { return nil }
        return #"{"type":"reading","seq":\#(seq),"box":"\#(bytes.base64EncodedString())"}"#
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
    private struct Reply: Decodable {
        let type: String
        let expiresAt: Int64
    }

    private let session: URLSession
    private let socket: URLSessionWebSocketTask
    private let pairing: WebPairing
    private let failed: (String) -> Void
    private var timeout: Task<Void, Never>?
    private var deadline: Date
    private var seq = 0
    private var lastSend = Date.distantPast
    private var lastPong = Date()
    private var stopped = false

    init(_ pairing: WebPairing, failed: @escaping (String) -> Void) {
        self.pairing = pairing
        self.failed = failed
        deadline = pairing.expires
        let config = URLSessionConfiguration.ephemeral
        config.httpCookieStorage = nil
        config.urlCredentialStorage = nil
        config.urlCache = nil
        session = URLSession(configuration: config, delegate: NoRedirect(), delegateQueue: nil)
        socket = session.webSocketTask(with: pairing.request)
        socket.maximumMessageSize = 1024
        expire(at: deadline)
    }

    private func expire(at date: Date) {
        deadline = date
        timeout?.cancel()
        timeout = Task { [weak self] in
            try? await Task.sleep(for: .seconds(max(0, date.timeIntervalSinceNow)))
            guard !Task.isCancelled else { return }
            self?.failed("Web pairing expired.")
        }
    }

    func connect(ready: @escaping () -> Void) {
        guard !stopped, Date() < deadline else { failed("Web pairing expired."); return }
        socket.resume()
        socket.send(.string(pairing.join)) { [weak self] error in
            if error != nil { self?.disconnect() }
        }
        socket.receive { [weak self] result in
            Task { @MainActor in
                guard let self, !self.stopped else { return }
                guard case .success(.string(let text)) = result,
                      let reply = try? JSONDecoder().decode(Reply.self, from: Data(text.utf8)),
                      reply.type == "connected", Date() < self.deadline else {
                    self.failed("Web pairing failed. Pair again.")
                    return
                }
                let end = Date(timeIntervalSince1970: Double(reply.expiresAt) / 1000)
                guard end > Date() else { self.failed("Web session expired."); return }
                self.lastPong = Date()
                self.expire(at: min(end, Date().addingTimeInterval(900)))
                self.socket.receive { [weak self] _ in self?.disconnect() }
                ready()
            }
        }
    }

    nonisolated private func disconnect() {
        Task { @MainActor [weak self] in
            guard let self, !self.stopped else { return }
            self.failed("Web session disconnected.")
        }
    }

    func ping() {
        guard Date().timeIntervalSince(lastPong) < 20 else {
            failed("Web connection timed out.")
            return
        }
        socket.sendPing { [weak self] error in
            if error != nil { self?.disconnect(); return }
            Task { @MainActor in self?.lastPong = Date() }
        }
    }

    func send(_ frame: Data, at date: Date) -> Bool {
        struct Sample: Decodable { let bpm: Double }
        let now = Date()
        guard !stopped, now < deadline, now.timeIntervalSince(lastPong) < 20,
              now.timeIntervalSince(lastSend) >= 0.21,
              let sample = try? JSONDecoder().decode(Sample.self, from: frame),
              let message = try? pairing.message(bpm: sample.bpm, date: date, seq: seq + 1, now: now)
        else { return false }
        lastSend = now
        seq += 1
        socket.send(.string(message)) { [weak self] error in
            if error != nil { self?.disconnect() }
        }
        return true
    }

    func stop() {
        stopped = true
        timeout?.cancel()
        socket.cancel(with: .normalClosure, reason: nil)
        session.invalidateAndCancel()
    }
}
