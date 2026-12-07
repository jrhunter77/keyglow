#!/usr/bin/env python3
"""Start Keyglow. Installed as /usr/bin/keyglow (symlink); also runs straight from the source tree."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

from keyglow.app import main  # noqa: E402

sys.exit(main())
