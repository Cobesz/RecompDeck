"""Error types used by the RecompDeck backend."""


class RecompDeckError(Exception):
    """Base class for expected user-facing errors."""


class LauncherNotFound(RecompDeckError):
    """No readable RecompLauncher data folder was found."""


class LibraryError(RecompDeckError):
    """The library.json file is missing, unreadable or has an unsupported shape."""


class NetworkError(RecompDeckError):
    """A request to the catalog or a release host failed."""


class ReleaseError(RecompDeckError):
    """A release or a build for this PC could not be selected."""


class ArchiveError(RecompDeckError):
    """An archive or AppImage could not be unpacked safely."""


class SetupError(RecompDeckError):
    """The recomp's setup step failed."""


class UnsupportedProfile(RecompDeckError):
    """The recomp asks for something this version of the plugin cannot set up."""


class Cancelled(RecompDeckError):
    """The user cancelled the job."""


class BusyError(RecompDeckError):
    """RecompLauncher or a game is running, or another write is in progress."""


class SteamError(RecompDeckError):
    """A non-Steam shortcut could not be added or Steam could not be restarted."""
