"""Compatibility wrapper forwarding to build_macos_installer.py."""
from build_macos_installer import main

if __name__ == "__main__":
    raise SystemExit(main())
