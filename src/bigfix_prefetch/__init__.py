"""
import functions so they can be run as the module
"""

import logging

from . import (
    prefetch,
    prefetch_find,
    prefetch_from_dictionary,
    prefetch_from_file,
    prefetch_from_url,
    prefetch_https,
    prefetch_parse,
    prefetch_repair,
    prefetch_validate,
    prefetches_have_matching_hashes,
)

# library: leave logging output to the application
logging.getLogger(__name__).addHandler(logging.NullHandler())

__version__ = "2.6.0"
