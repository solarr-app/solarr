from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, TextIO, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.audio_track_response import AudioTrackResponse
    from ..models.subtitle_track_response import SubtitleTrackResponse
    from ..models.video_track_response import VideoTrackResponse


T = TypeVar("T", bound="MediaFactsResponse")


@_attrs_define
class MediaFactsResponse:
    """What ffprobe read from one file.

    Attributes:
        audio (list[AudioTrackResponse]):
        container (str):
        duration_seconds (float):
        subtitles (list[SubtitleTrackResponse]):
        video (None | VideoTrackResponse):
    """

    audio: list[AudioTrackResponse]
    container: str
    duration_seconds: float
    subtitles: list[SubtitleTrackResponse]
    video: None | VideoTrackResponse
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.audio_track_response import AudioTrackResponse  # noqa: PLC0415
        from ..models.subtitle_track_response import SubtitleTrackResponse  # noqa: PLC0415
        from ..models.video_track_response import VideoTrackResponse  # noqa: PLC0415

        audio = []
        for audio_item_data in self.audio:
            audio_item = audio_item_data.to_dict()
            audio.append(audio_item)

        container = self.container

        duration_seconds = self.duration_seconds

        subtitles = []
        for subtitles_item_data in self.subtitles:
            subtitles_item = subtitles_item_data.to_dict()
            subtitles.append(subtitles_item)

        video: dict[str, Any] | None
        if isinstance(self.video, VideoTrackResponse):
            video = self.video.to_dict()
        else:
            video = self.video

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "audio": audio,
                "container": container,
                "duration_seconds": duration_seconds,
                "subtitles": subtitles,
                "video": video,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.audio_track_response import AudioTrackResponse  # noqa: PLC0415
        from ..models.subtitle_track_response import SubtitleTrackResponse  # noqa: PLC0415
        from ..models.video_track_response import VideoTrackResponse  # noqa: PLC0415

        d = dict(src_dict)
        audio = []
        _audio = d.pop("audio")
        for audio_item_data in _audio:
            audio_item = AudioTrackResponse.from_dict(audio_item_data)

            audio.append(audio_item)

        container = d.pop("container")

        duration_seconds = d.pop("duration_seconds")

        subtitles = []
        _subtitles = d.pop("subtitles")
        for subtitles_item_data in _subtitles:
            subtitles_item = SubtitleTrackResponse.from_dict(subtitles_item_data)

            subtitles.append(subtitles_item)

        def _parse_video(data: object) -> None | VideoTrackResponse:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                video_type_0 = VideoTrackResponse.from_dict(data)

                return video_type_0
            except (TypeError, ValueError, AttributeError, KeyError):
                pass
            return cast(None | VideoTrackResponse, data)

        video = _parse_video(d.pop("video"))

        media_facts_response = cls(
            audio=audio,
            container=container,
            duration_seconds=duration_seconds,
            subtitles=subtitles,
            video=video,
        )

        media_facts_response.additional_properties = d
        return media_facts_response

    @property
    def additional_keys(self) -> list[str]:
        return list(self.additional_properties.keys())

    def __getitem__(self, key: str) -> Any:
        return self.additional_properties[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.additional_properties[key] = value

    def __delitem__(self, key: str) -> None:
        del self.additional_properties[key]

    def __contains__(self, key: str) -> bool:
        return key in self.additional_properties
