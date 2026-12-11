import statelog._typings as tp


def raise_evict_from_empty_state_valueerror(state: str, /) -> tp.Never:
    emsg = f"Cannot evict from empty state {state!r}"
    raise ValueError(emsg)


def raise_intolerant_float_eviction_valueerror(
    state: str, eviction: float, /
) -> tp.Never:
    emsg = f"Cannot evict {eviction:e} from state {state!r}: Too far from eviction candidate"
    raise ValueError(emsg)
