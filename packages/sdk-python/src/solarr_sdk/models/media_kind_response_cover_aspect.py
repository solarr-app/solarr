from typing import Literal

MediaKindResponseCoverAspect = Literal["poster", "square"]

MEDIA_KIND_RESPONSE_COVER_ASPECT_VALUES: set[MediaKindResponseCoverAspect] = {
    "poster",
    "square",
}


def check_media_kind_response_cover_aspect(value: str) -> MediaKindResponseCoverAspect:
    if value in MEDIA_KIND_RESPONSE_COVER_ASPECT_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {MEDIA_KIND_RESPONSE_COVER_ASPECT_VALUES!r}"
    )
