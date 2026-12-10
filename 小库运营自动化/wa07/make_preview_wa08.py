#!/usr/bin/env python3
"""WA08 consistent public filename; same approved visual score renderer."""
from pathlib import Path
import runpy
runpy.run_path(str(Path(__file__).with_name('make_preview_wa07.py')),run_name='__main__')
