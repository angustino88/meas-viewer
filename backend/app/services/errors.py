class ServiceError(Exception):
    """An answer for the user. `main.py` turns it into an HTTP response."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message
