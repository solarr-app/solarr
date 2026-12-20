from typing import Literal

SceneNumberResponseSource = Literal["manual", "thexem"]

SCENE_NUMBER_RESPONSE_SOURCE_VALUES: set[SceneNumberResponseSource] = {
    "manual",
    "thexem",
}


def check_scene_number_response_source(value: str) -> SceneNumberResponseSource:
    if value in SCENE_NUMBER_RESPONSE_SOURCE_VALUES:
        return value
    raise TypeError(
        f"Unexpected value {value!r}. Expected one of {SCENE_NUMBER_RESPONSE_SOURCE_VALUES!r}"
    )
