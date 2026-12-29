"""Label-free checks on paired windows. Rows are (features, label, flags) as in experiment.py."""


def newly_accepted(source, encoded):
    """Indices of windows that abstained on the source and were accepted after encoding."""
    if len(source) != len(encoded):
        raise ValueError("unpaired windows")
    return [i for i, (a, b) in enumerate(zip(source, encoded)) if a[2] and not b[2]]


def newly_accepted_count(source_accepted, encoded_accepted, jointly_accepted):
    """The same count from aggregate acceptance totals."""
    if jointly_accepted > min(source_accepted, encoded_accepted):
        raise ValueError("inconsistent counts")
    return encoded_accepted - jointly_accepted
