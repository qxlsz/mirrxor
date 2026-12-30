#if os(iOS)
import WatchConnectivity

final class PhoneBridge: NSObject, WCSessionDelegate {
    var receive: (@MainActor (Data) -> Bool)?

    func activate() {
        guard WCSession.isSupported() else { return }
        WCSession.default.delegate = self
        WCSession.default.activate()
    }

    func session(_ session: WCSession, activationDidCompleteWith state: WCSessionActivationState,
                 error: Error?) {}
    func sessionDidBecomeInactive(_ session: WCSession) {}
    func sessionDidDeactivate(_ session: WCSession) { session.activate() }

    func session(_ session: WCSession, didReceiveMessageData data: Data,
                 replyHandler: @escaping (Data) -> Void) {
        Task { @MainActor in
            replyHandler(Data([receive?(data) == true ? 1 : 0]))
        }
    }
}
#endif
