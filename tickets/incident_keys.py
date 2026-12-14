"""Stable incident identity shared by creation, editing and maintenance."""

import hashlib
import unicodedata


ACTIVE_STATUSES = ('new', 'in_progress')


def normalized_location(value):
    # Keep campus/building identifiers and accents: rooms at different sites
    # must never collide just because their room codes are the same.
    return ' '.join(unicodedata.normalize('NFKC', value).casefold().split())


def incident_key(category, location):
    return hashlib.sha256(f'{category}\0{normalized_location(location)}'.encode()).hexdigest()
