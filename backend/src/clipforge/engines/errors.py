"""The one error type of all engines and stages."""


class EngineError(Exception):
    """A step failed for a reason we can explain to a person.

    Set `retryable` only if trying again could work, for example after a network
    timeout. A broken video file stays broken.
    """

    def __init__(self, code: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
