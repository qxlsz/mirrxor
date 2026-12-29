import HealthKit
import SwiftUI
import WatchConnectivity

@main
struct IndoorWalkApp: App {
    @StateObject private var walk = IndoorWalk()
    @State private var confirming = false

    var body: some Scene {
        WindowGroup {
            ScrollView {
                VStack {
                    Text(walk.status).font(.headline)
                    if walk.active {
                        Button("Stop & discard", role: .destructive) { walk.stop() }
                        if let latest = walk.latest {
                            Text("Last reading")
                            Text(latest, style: .time)
                        }
                    } else {
                        Text("Pair iPhone in Watch workout mode first. For real indoor walking only.")
                        Text("Uses battery, may affect rings and interrupt another workout. Health can retain sensor and calorie samples even after discard.")
                        Text("Shares heart rate and time with iPhone and paired Mac for up to 15 minutes. No workout saved by this app.")
                        Button("Indoor walk…") { confirming = true }
                            .confirmationDialog("Start workout and share?", isPresented: $confirming,
                                                titleVisibility: .visible) {
                                Button("Start & share") { walk.start() }
                                Button("Cancel", role: .cancel) {}
                            }
                    }
                }
            }
        }
    }
}

@MainActor
final class IndoorWalk: NSObject, ObservableObject, WCSessionDelegate,
                        HKWorkoutSessionDelegate, HKLiveWorkoutBuilderDelegate {
    @Published private(set) var status = "Indoor walk"
    @Published private(set) var active = false
    @Published private(set) var latest: Date?
    private let store = HKHealthStore()
    private let heart = HKQuantityType(.heartRate)
    private var session: HKWorkoutSession?
    private var builder: HKLiveWorkoutBuilder?
    private var id: UUID?
    private var started = Date.distantPast
    private var lastReply = Date.distantPast
    private var watchdog: Task<Void, Never>?

    override init() {
        super.init()
        WCSession.default.delegate = self
        WCSession.default.activate()
    }

    func start() {
        guard !active else { return }
        let key = UUID()
        id = key
        active = true
        latest = nil
        status = "Authorizing…"
        Task {
            do {
                let workout = HKObjectType.workoutType()
                try await store.requestAuthorization(toShare: [workout], read: [heart])
                guard id == key else { return }
                guard store.authorizationStatus(for: workout) == .sharingAuthorized else {
                    stop("Workout access needed.")
                    return
                }
                status = "Checking iPhone…"
                lastReply = Date()
                watchdog = Task {
                    while !Task.isCancelled {
                        do { try await Task.sleep(for: .seconds(5)) } catch { return }
                        guard id == key else { return }
                        guard Date().timeIntervalSince(lastReply) < 15 else {
                            stop("iPhone timeout.")
                            return
                        }
                        if session != nil {
                            guard Date().timeIntervalSince(started) < 900 else {
                                stop("Time limit reached.")
                                return
                            }
                            transmit(WorkoutMessage(key, .check))
                        }
                    }
                }
                transmit(WorkoutMessage(key, .begin))
            } catch {
                if id == key { stop("Health access unavailable.") }
            }
        }
    }

    private func beginWalk() {
        do {
            let config = HKWorkoutConfiguration()
            config.activityType = .walking
            config.locationType = .indoor
            let workout = try HKWorkoutSession(healthStore: store, configuration: config)
            let live = workout.associatedWorkoutBuilder()
            let source = HKLiveWorkoutDataSource(healthStore: store, workoutConfiguration: config)
            source.enableCollection(for: heart, predicate: HKQuery.predicateForObjects(from: [HKDevice.local()]))
            live.dataSource = source
            live.delegate = self
            workout.delegate = self
            session = workout
            builder = live
            started = Date()
            status = "Indoor walk · waiting for heart rate"
            workout.startActivity(with: started)
            live.beginCollection(withStart: started) { [weak self] ok, _ in
                Task { @MainActor in
                    if !ok, let self, self.session === workout { self.stop("Collection failed.") }
                }
            }
        } catch { stop("Couldn’t start workout.") }
    }

    func stop(_ reason: String = "Stopped") {
        guard let key = id else { return }
        id = nil
        watchdog?.cancel()
        watchdog = nil
        session?.end()
        builder?.discardWorkout()
        builder = nil
        session = nil
        active = false
        latest = nil
        status = reason
        if WCSession.default.isReachable, let bytes = WorkoutMessage(key, .end).encoded {
            WCSession.default.sendMessageData(bytes, replyHandler: { _ in }, errorHandler: nil)
        }
    }

    private func transmit(_ packet: WorkoutMessage) {
        guard WCSession.default.activationState == .activated,
              WCSession.default.isReachable, let bytes = packet.encoded else {
            stop("Open and pair iPhone.")
            return
        }
        WCSession.default.sendMessageData(bytes, replyHandler: { reply in
            Task { @MainActor in
                guard self.id == packet.id else { return }
                guard reply == Data([1]) else { self.stop("Relay closed."); return }
                self.lastReply = Date()
                if packet.kind == .begin { self.beginWalk() }
            }
        }, errorHandler: { _ in
            Task { @MainActor in
                if self.id == packet.id { self.stop("iPhone disconnected.") }
            }
        })
    }

    nonisolated func session(_ session: WCSession, activationDidCompleteWith state: WCSessionActivationState,
                             error: Error?) {}

    nonisolated func workoutSession(_ workoutSession: HKWorkoutSession, didChangeTo toState: HKWorkoutSessionState,
                                    from fromState: HKWorkoutSessionState, date: Date) {
        Task { @MainActor in
            guard self.session === workoutSession else { return }
            if [.paused, .ended, .stopped].contains(toState) { self.stop("Workout interrupted.") }
        }
    }

    nonisolated func workoutSession(_ workoutSession: HKWorkoutSession, didFailWithError error: Error) {
        Task { @MainActor in
            if self.session === workoutSession { self.stop("Workout failed.") }
        }
    }

    nonisolated func workoutBuilderDidCollectEvent(_ workoutBuilder: HKLiveWorkoutBuilder) {}

    nonisolated func workoutBuilder(_ workoutBuilder: HKLiveWorkoutBuilder,
                                    didCollectDataOf collectedTypes: Set<HKSampleType>) {
        Task { @MainActor in
            guard self.builder === workoutBuilder, let id = self.id,
                  collectedTypes.contains(self.heart),
                  let stats = workoutBuilder.statistics(for: self.heart),
                  let quantity = stats.mostRecentQuantity(),
                  let time = stats.mostRecentQuantityDateInterval()?.start,
                  time >= self.started, time > (self.latest ?? .distantPast),
                  (0...15).contains(Date().timeIntervalSince(time)) else { return }
            let bpm = quantity.doubleValue(for: HKUnit.count().unitDivided(by: .minute()))
            guard bpm.isFinite, bpm > 0, bpm <= 300 else { return }
            self.latest = time
            self.status = "Indoor walk · sharing"
            self.transmit(WorkoutMessage(id, .sample, at: time, bpm: bpm))
        }
    }
}
