"""Permite importar medir_c7 desde cualquier carpeta de ejecución de pytest."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
