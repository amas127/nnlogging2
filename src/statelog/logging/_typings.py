from dataclasses import dataclass, field

import statelog._typings as tp
from statelog.series_library import SeriesId, SeriesIdLike

type StateLabel = str
type SeriesFmt = str | None
type Style = tp.Literal["%", "{", "$"]
type SeriesFmtStyle = Style | None


type AnyData = tp.Any
type AnySeriesId = tp.Any


# >>> spec


type SeriesSpec = tuple[tp.Many[StateLabel], SeriesFmt]
type StateSpec = dict[SeriesId, SeriesSpec]

type RawRootStateSpec = tp.Many[
    tuple[SeriesIdLike, tp.Many[StateLabel]]
    | tuple[SeriesIdLike, tp.Many[StateLabel], SeriesFmt]
]
type RawForkStateSpec = tp.Many[StateLabel]


# <<< spec
# >>> record


@tp.final
class SeriesRecord(tp.NamedTuple):
    states: tp.Mapping[StateLabel, tp.Any]
    fmt: SeriesFmt = None


@tp.final
@dataclass(eq=False, match_args=True, slots=True)
class StateRecord:
    states: tp.Mapping[SeriesId, SeriesRecord]
    style: SeriesFmtStyle = field(default=None)


# <<< record
# >>> style


type Fieldnames = frozenset[str]
type Fields = tp.Mapping[str, tp.Any]


# <<< style
