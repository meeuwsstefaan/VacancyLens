from typing import Any

import httpx
import pytest

from app.collectors.base import CollectorError
from app.collectors.remoteok import RemoteOKCollector
from app.collectors.remotive import RemotiveCollector


def test_remotive_fetch(remotive_job: dict[str, Any]) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert "VacancyLens" in request.headers["User-Agent"]
        return httpx.Response(200, json={"jobs": [remotive_job]})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        assert RemotiveCollector(client=client).fetch_jobs() == [remotive_job]


def test_remoteok_metadata(remoteok_job: dict[str, Any]) -> None:
    payload = [{"legal": "feed terms", "last_updated": 123}, remoteok_job]
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload))) as client:
        assert RemoteOKCollector(client=client).fetch_jobs() == [remoteok_job]


@pytest.mark.parametrize("collector_class", [RemotiveCollector, RemoteOKCollector])
@pytest.mark.parametrize("response", [httpx.Response(503), httpx.Response(200, text="not-json"),
                                      httpx.Response(200, json={"wrong": "shape"})])
def test_http_json_and_shape_failures(collector_class, response: httpx.Response) -> None:
    with httpx.Client(transport=httpx.MockTransport(lambda request: response)) as client:
        with pytest.raises(CollectorError):
            collector_class(client=client).fetch_jobs()


def test_timeout() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(CollectorError):
            RemotiveCollector(client=client).fetch_jobs()
