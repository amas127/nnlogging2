"""Float predicates shared by the windowed maintainers.

`fisfinite` is `math.isfinite`; `fisclose` is `math.isclose` with a fixed
relative and absolute tolerance of `1e-12`. The maintainers use them to skip
non-finite values and to detect an eviction that no longer matches the
committed incremental state, which is their corruption guard.
"""

from functools import partial
from math import isclose as _math_isclose, isfinite as _math_isfinite

fisfinite = _math_isfinite
fisclose = partial(_math_isclose, rel_tol=1e-12, abs_tol=1e-12)
