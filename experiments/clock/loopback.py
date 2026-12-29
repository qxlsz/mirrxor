"""Carry the timed line over a real local socket, using this Mac's own clocks.

One thread plays the Watch, with a skewed oscillator and a wall clock that steps. Lines
cross the socket as JSON, so the matcher gets only what the line can carry. The link
drops once, readings queue meanwhile, and the last three lines are sent again.
"""
import json
import random
import socket
import threading
import time

import clockmatch

SPACING, WINDOW, WINDOWS = .2, 1.0, 5


def together(read_a, read_b):
    """Read two clocks within 0.5 ms of each other, as both devices must."""
    while True:
        a, b = read_a(), read_b()
        if read_a() - a < .0005:
            return a, b


class Watch(threading.Thread):
    def __init__(self, port):
        super().__init__(daemon=True)
        self.port, self.zero, self.step = port, clockmatch.mac_now()[1], 0
        self.measured = {}  # number -> true Mac uptime, for scoring only
        self.lines, self.sent, self.pong = [], 0, None

    def elapsed(self):
        return (clockmatch.mac_now()[1] - self.zero) * 1.0002

    def wall(self):
        return 1767323045 + clockmatch.mac_now()[1] - self.zero + self.step

    def send(self, link, **line):
        link.sendall((json.dumps({key: round(value, 3) if isinstance(value, float) else value
                                  for key, value in line.items()}) + "\n").encode())

    def measure(self):
        number = len(self.lines)
        uptime, stamp = together(lambda: clockmatch.mac_now()[0], self.wall)
        time.sleep(random.uniform(.005, .05))  # the app gets the reading later
        noted, noted_wall = together(self.elapsed, self.wall)
        self.measured[number] = uptime
        self.lines.append(dict(number=number, stamp=stamp, bpm=60 + number,
                               noted_wall=noted_wall, noted=noted))

    def run(self):
        elapsed, wall = together(self.elapsed, self.wall)
        self.lines.append(dict(elapsed=elapsed, wall=wall))
        total = int((WINDOW * WINDOWS + 1) / SPACING)
        for connected, count in ((True, total // 2), (False, 3), (True, total - total // 2)):
            if connected:
                with socket.create_connection(("127.0.0.1", self.port)) as link:
                    replies = link.makefile()
                    self.sent = max(0, self.sent - 3)
                    for step in range(count):
                        self.flush(link)
                        self.send(link, ping=step, sent=self.elapsed(), pong=self.pong)
                        self.pong = [json.loads(replies.readline())["pong"], round(self.elapsed(), 3)]
                        self.step = {5: -.7, 9: 1.9}.get(step, self.step)
                        time.sleep(SPACING)
                        self.measure()
                    self.flush(link)
            else:
                for _ in range(count):
                    time.sleep(SPACING)
                    self.measure()

    def flush(self, link):
        for line in self.lines[self.sent:]:
            self.send(link, **line)
        self.sent = len(self.lines)


def serve(listener, matcher, lock):
    """Mac side. Stamp every line on the clock that counts sleep, as soon as it arrives."""
    for _ in range(2):
        link, _ = listener.accept()
        with link:
            for text in link.makefile():
                received, line = clockmatch.mac_now()[1], json.loads(text)
                with lock:
                    if "ping" in line:
                        matcher.to_mac("run", line["sent"], received)
                        if line["pong"]:
                            matcher.to_watch("run", *line["pong"])
                        # The reply carries the Mac's own send time, returned with the next ping.
                        link.sendall((json.dumps({"pong": clockmatch.mac_now()[1]}) + "\n").encode())
                    elif "number" in line:
                        matcher.reading("run", received=received, **line)
                    else:
                        matcher.watch_clocks("run", **line)


def main():
    matcher, lock = clockmatch.Matcher(), threading.Lock()
    with socket.create_server(("127.0.0.1", 0)) as listener:
        watch = Watch(listener.getsockname()[1])
        server = threading.Thread(target=serve, args=(listener, matcher, lock), daemon=True)
        begin = clockmatch.mac_now()[0] + .5
        server.start()
        watch.start()
        while server.is_alive():
            with lock:
                matcher.mac_clocks(*clockmatch.mac_now())
            time.sleep(.05)
    windows = [(begin + i * WINDOW, begin + (i + 1) * WINDOW) for i in range(WINDOWS)]
    result = dict(readings=len(watch.measured), windows=WINDOWS, labelled=0, wrong=0, statuses=[])
    for (start, end), window in zip(windows, matcher.match(windows)):
        true = [n for n, uptime in sorted(watch.measured.items()) if start <= uptime < end]
        result["statuses"].append(window.status)
        result["labelled"] += window.status == "ok"
        result["wrong"] += window.status == "ok" and [p.number for p in window.readings] != true
    return result


if __name__ == "__main__":
    print(json.dumps(main()))
