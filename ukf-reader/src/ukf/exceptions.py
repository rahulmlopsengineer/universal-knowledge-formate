"""Clear exceptions raised by the independent UKF reader."""


class UKFError(Exception):
    """Base error for UKF reader operations."""


class PackageError(UKFError):
    """The archive is malformed or failed integrity validation."""


class CompatibilityError(UKFError):
    """The package requests a format feature this reader cannot interpret."""


class FeatureUnavailableError(UKFError):
    """An optional index or retrieval feature is not present."""
