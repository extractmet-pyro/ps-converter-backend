class TwinError(Exception):
    """Base error: carries an HTTP-friendly code and a machine-readable reason."""
    status = 400
    def __init__(self, reason, message=None, **detail):
        super().__init__(message or reason)
        self.reason, self.message, self.detail = reason, message or reason, detail

class InvalidTransition(TwinError): status = 400
class Forbidden(TwinError): status = 403
class NotFound(TwinError): status = 404
class VersionConflict(TwinError): status = 409
class InvalidInput(TwinError): status = 422
class ConfigError(TwinError): status = 422
class Unavailable(TwinError): status = 503
class SolverFailure(TwinError): status = 503
