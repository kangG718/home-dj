"""Compare detections by class presence, independently of capture and upload."""


def newly_present_classes(previous, current):
    """Return the distinct classes present now that were absent in the last check."""
    return sorted(set(current).difference(previous))
