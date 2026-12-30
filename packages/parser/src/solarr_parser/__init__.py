"""Release-name parsing — pure functions, corpus-tested.

Use the parser of the kind of name you hold: ``tv_parser``, ``movie_parser`` or
``audiobook_parser``. The functions beside them read films and episodes together, for
a caller that does not know which it holds or weighs both; they misread many audiobook
names.
"""

from . import audiobook_parser, movie_parser, tv_parser
from .api import (
    is_possible_special_episode,
    is_scene_name,
    normalize_episode_title,
    normalize_imdb_id,
    normalize_title,
    parse,
    parse_basic_subtitle,
    parse_candidates,
    parse_languages,
    parse_path,
    parse_path_candidates,
    parse_quality,
    parse_release_group,
    parse_scene_name,
    parse_season_title,
    parse_series_name,
    parse_subtitle_info,
    parse_subtitle_language,
)
from .types import (
    Detection,
    Episodes,
    InterpretationShape,
    Language,
    Modifier,
    ParsedRelease,
    Quality,
    Resolution,
    Revision,
    Source,
    SubtitleInfo,
    TitleContext,
)

try:
    from solarr_parser._version import __version__
except ImportError:  # a source tree that was never built: no tag to read
    __version__ = "0.0.0"

__all__ = [
    "Detection",
    "Episodes",
    "InterpretationShape",
    "Language",
    "Modifier",
    "ParsedRelease",
    "Quality",
    "Resolution",
    "Revision",
    "Source",
    "SubtitleInfo",
    "TitleContext",
    "__version__",
    "audiobook_parser",
    "is_possible_special_episode",
    "is_scene_name",
    "movie_parser",
    "normalize_episode_title",
    "normalize_imdb_id",
    "normalize_title",
    "parse",
    "parse_basic_subtitle",
    "parse_candidates",
    "parse_languages",
    "parse_path",
    "parse_path_candidates",
    "parse_quality",
    "parse_release_group",
    "parse_scene_name",
    "parse_season_title",
    "parse_series_name",
    "parse_subtitle_info",
    "parse_subtitle_language",
    "tv_parser",
]
