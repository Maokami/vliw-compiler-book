"""학습자 작업 파일. README의 계약을 보고 구현하세요."""


def raw_edges(program):
    """Return {(producer_id, consumer_id)} for string-valued operands only."""
    raise NotImplementedError("exercise 1: RAW edges")


def ready_at(ops, edges, starts, now):
    """Return unscheduled operation ids whose predecessors are ready at now."""
    raise NotImplementedError("exercise 2: timing-aware ready set")


def dependence_ok(edges, starts, ii):
    """Check periodic dependence inequalities, not resource feasibility."""
    raise NotImplementedError("exercise 3: recurrence constraints")


def pressure(intervals):
    """Maximum overlap of half-open live intervals."""
    raise NotImplementedError("exercise 4: storage pressure")


def reuse_edges(tiles, buffers):
    """Return input/output reuse edges for the tile pipeline, without data edges."""
    raise NotImplementedError("exercise 5: buffer reuse")


def admission_order(commands):
    """Return a permutation of command ids that makes the given example progress."""
    raise NotImplementedError("exercise 6: queue admission")


def resource_bound(ops, machine):
    """Integer resource-demand lower bound, including global issue capacity."""
    raise NotImplementedError("exercise 7: search lower bound")
