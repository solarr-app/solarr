from typing import Literal

SceneNumberBodySourceType0 = Literal["manual", "thexem"]

SCENE_NUMBER_BODY_SOURCE_TYPE_0_VALUES: set[SceneNumberBodySourceType0] = {
    "manual",
    "thexem",
}


def check_scene_number_body_source_type_0(value: str) -> SceneNumberBodySourceType0:
    if value in SCENE_NUMBER_BODY_SOURCE_TYPE_0_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {SCENE_NUMBER_BODY_SOURCE_TYPE_0_VALUES!r}"
    )
