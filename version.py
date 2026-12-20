"""The program's version. The build workflow also writes build_info.py (the commit), so
two test builds of the same version can be told apart."""

APP_VERSION = "1.3.2"          # keep installer_public.iss (AppVersion) in step

try:
    from build_info import BUILD
except ImportError:
    BUILD = "source"

FULL = f"{APP_VERSION} ({BUILD})"
