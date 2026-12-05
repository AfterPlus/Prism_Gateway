import time


class CircuitBreaker:
    def __init__(self):
        self.failures = {}
        self.open_until = {}

    def allow(self, name):
        now = time.monotonic()
        if now < self.open_until.get(name, 0):
            return False
        return True

    def record_failure(self, name):
        self.failures[name] = self.failures.get(name, 0) + 1
        if self.failures[name] >= 3:
            self.open_until[name] = time.monotonic() + 10
            self.failures[name] = 0
    def record_success(self, name):
        self.failures[name] = 0

    def state(self, name):
        return "open" if time.monotonic() < self.open_until.get(name, 0) else "closed"