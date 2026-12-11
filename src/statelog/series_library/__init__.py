"""Public surface of the series-library package.

`SeriesId` and its Tag types name a series; `SeriesLibrary` holds one logger
name's series table behind its lock; `SeriesLibraryRegistry` indexes one
library per logger name.
"""

from ._series_id import (
    NOTAG,
    ATag,
    SeriesId,
    SeriesIdLike,
    SeriesIdName,
    SeriesIdNameLike,
    SeriesIdTags,
    SeriesIdTagsLike,
    coerce_series_id,
    is_series_id,
)
from ._series_registry import (
    WILDCARD,
    ASeriesWithMeta,
    SeriesLibrary,
    SeriesLibraryRegistry,
    default_registry,
)

__all__ = [
    "NOTAG",
    "WILDCARD",
    "ASeriesWithMeta",
    "ATag",
    "SeriesId",
    "SeriesIdLike",
    "SeriesIdName",
    "SeriesIdNameLike",
    "SeriesIdTags",
    "SeriesIdTagsLike",
    "SeriesLibrary",
    "SeriesLibraryRegistry",
    "coerce_series_id",
    "default_registry",
    "is_series_id",
]
