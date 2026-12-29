import Network
import CryptoKit
import Security
import Foundation

struct Pairing {
    let host: String
    let port: UInt16
    let pin: String
    let token: String

    init?(_ text: String) {
        let value = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard value.range(of: #"^watchref://[0-9.]+:[0-9]{1,5}/[a-f0-9]{64}/[a-f0-9]{32}$"#,
                          options: .regularExpression) != nil,
              let url = URL(string: value), let host = url.host,
              let number = url.port, let port = UInt16(exactly: number), port > 0 else { return nil }
        let octets = host.split(separator: ".", omittingEmptySubsequences: false).compactMap { UInt8($0) }
        guard octets.count == 4, octets.map(String.init).joined(separator: ".") == host,
              octets[0] == 10 ||
              (octets[0] == 172 && (16...31).contains(octets[1])) ||
              (octets[0] == 192 && octets[1] == 168) else { return nil }
        self.host = host
        self.port = port
        pin = url.pathComponents[1]
        token = url.pathComponents[2]
    }

    // One-way digest for in-memory reuse detection without retaining the private link.
    var fingerprint: Data {
        Data(SHA256.hash(data: Data("\(host):\(port)/\(pin)/\(token)".utf8)))
    }

    static func connection(host: String, port: UInt16, pin: String) -> NWConnection {
        let tls = NWProtocolTLS.Options()
        sec_protocol_options_set_min_tls_protocol_version(tls.securityProtocolOptions, .TLSv12)
        sec_protocol_options_set_verify_block(tls.securityProtocolOptions, { _, trust, complete in
            let server = sec_trust_copy_ref(trust).takeRetainedValue()
            guard let chain = SecTrustCopyCertificateChain(server) as? [SecCertificate],
                  let leaf = chain.first else { complete(false); return }
            let digest = SHA256.hash(data: SecCertificateCopyData(leaf) as Data)
            complete(digest.map { String(format: "%02x", $0) }.joined() == pin)
        }, .global())
        let tcp = NWProtocolTCP.Options()
        tcp.connectionTimeout = 5
        let parameters = NWParameters(tls: tls, tcp: tcp)
        parameters.preferNoProxies = true
        return NWConnection(host: NWEndpoint.Host(host),
                            port: NWEndpoint.Port(rawValue: port)!,
                            using: parameters)
    }
}
