"""The package root exposes the data plane eagerly and loads logging lazily."""

import subprocess
import sys


def test_root_import_keeps_logging_lazy():
    """Importing the root must not import ``statelog.logging``."""
    code = (
        "import sys\n"
        "import statelog\n"
        "assert 'statelog.logging' not in sys.modules\n"
        "assert statelog.SeriesId.__name__ == 'SeriesId'\n"
    )

    subprocess.run([sys.executable, "-c", code], check=True)
