#!/usr/bin/env python3
"""WA08 public filename. Algorithm remains the Suwa-approved WA07 six-dimension algorithm."""
import runpy
from pathlib import Path
runpy.run_path(str(Path(__file__).with_name('score_wa07.py')),run_name='__main__')
