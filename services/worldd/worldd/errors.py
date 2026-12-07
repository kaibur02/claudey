class WorldError(Exception):
    """A refused request. `code` is a stable reason code, `status` the HTTP mapping."""

    def __init__(self, code: str, message: str, status: int = 422, **extra) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.extra = extra
