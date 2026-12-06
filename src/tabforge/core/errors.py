class TabForgeError(Exception):
    """A user-facing error with a readable message."""


class UnsupportedFileError(TabForgeError):
    pass


class CancelledError(TabForgeError):
    def __init__(self, msg: str = "Analysis cancelled") -> None:
        super().__init__(msg)


class ModelMissingError(TabForgeError):
    pass
