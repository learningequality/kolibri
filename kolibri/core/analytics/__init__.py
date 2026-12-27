try:
    from kolibri.utils.pskolibri import MACOS

    SUPPORTED_OS = not MACOS
except NotImplementedError:
    # This module can't work on this OS
    SUPPORTED_OS = False
