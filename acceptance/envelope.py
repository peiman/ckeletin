"""OUT-003 observations on dispatched commands in the generated demo."""


class EnvelopeViolation(AssertionError):
    """A JSON response contradicted the envelope contract."""


class Envelopes:
    def __init__(self):
        self.paths = set()
        self.successes = self.failures = 0
        self.bare_errors = 0
        self.codes = {}

    def observe(self, body, command, expected_exit):
        missing = {"command", "status", "data", "error"} - body.keys()
        if missing:
            raise EnvelopeViolation(f"{command}: missing fields {sorted(missing)}")
        if body["command"] != command:
            raise EnvelopeViolation(f"{command}: unexpected command path {body['command']!r}")
        if body["status"] == "success":
            if body["error"] is not None:
                raise EnvelopeViolation(f"{command}: expected null error on success")
            self.successes += 1
        elif body["status"] == "error":
            if body["data"] is not None:
                raise EnvelopeViolation(f"{command}: expected null data on failure")
            self._error(body["error"], command, expected_exit)
            self.failures += 1
        else:
            raise EnvelopeViolation(f"{command}: invalid status")
        self.paths.add(command)

    def _error(self, error, command, expected_exit):
        if isinstance(error, str) and error.strip():
            # A bare string is permitted but cannot demonstrate structured errors.
            self.bare_errors += 1
            return
        if not isinstance(error, dict) or not {"code", "message"} <= error.keys():
            raise EnvelopeViolation(f"{command}: expected error with code and message")
        if not isinstance(error["message"], str) or not error["message"].strip():
            raise EnvelopeViolation(f"{command}: empty or invalid error message")
        code = error["code"]
        if code is not None and type(code) is not int and not (isinstance(code, str) and code.strip()):
            raise EnvelopeViolation(f"{command}: expected an error identifier or null")
        # Each fixture repeats one failure per path and expected exit across
        # mode selectors (bad ID, missing file or invalid configuration).
        if self.codes.setdefault((command, expected_exit), code) != code:
            raise EnvelopeViolation(f"{command}: error code changed for the same failure")

    def finish(self, language, expected_paths):
        if self.paths != expected_paths or not self.successes or not self.failures:
            raise AssertionError(f"{language}: incomplete envelope observations")
        scope = "partial" if self.bare_errors else "verified"
        print("OUT-003", language, len(self.paths), "paths", self.successes, "successes",
              self.failures, "failures", self.bare_errors, "bare errors", scope, flush=True)
        return scope
