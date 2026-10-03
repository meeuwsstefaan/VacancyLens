import pytest

from app.collectors.remoteok import RemoteOKCollector
from app.collectors.remotive import RemotiveCollector
from app.collectors.weworkremotely import WeWorkRemotelyCollector
from app.collectors.arbeitnow import ArbeitnowCollector
from app.collectors.ashby import AshbyCollector
from app.collectors.greenhouse import GreenhouseCollector
from app.collectors.himalayas import HimalayasCollector
from app.collectors.jobicy import JobicyCollector
from app.main import main


def test_cli_full_workflow(monkeypatch, tmp_path, capsys, remotive_job, remoteok_job, wwr_job,
                           additional_source_jobs) -> None:
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'cli.db').as_posix()}")
    monkeypatch.setattr(RemotiveCollector, "fetch_jobs", lambda self: [remotive_job])
    monkeypatch.setattr(RemoteOKCollector, "fetch_jobs", lambda self: [remoteok_job])
    monkeypatch.setattr(WeWorkRemotelyCollector, "fetch_jobs", lambda self: [wwr_job])
    for collector in (ArbeitnowCollector, JobicyCollector, HimalayasCollector, AshbyCollector, GreenhouseCollector):
        monkeypatch.setattr(collector, "fetch_jobs", lambda self: [additional_source_jobs[self.source]])
    assert main(["collect"]) == 0
    assert main(["collect"]) == 0
    assert main(["stats"]) == 0
    assert "Total vacancies: 8" in capsys.readouterr().out
    assert main(["skills"]) == 0
    assert "Python" in capsys.readouterr().out
    assert main(["jobs", "--limit", "25", "--source", "remotive", "--skill", "postgres"]) == 0
    assert "remotive" in capsys.readouterr().out
    assert main(["jobs", "--source", "weworkremotely", "--skill", "Python"]) == 0
    assert "Example" in capsys.readouterr().out
    assert main(["collect", "--source", "weworkremotely"]) == 0


def test_cli_help(capsys) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0
    assert "collect" in capsys.readouterr().out


def test_invalid_configuration(monkeypatch, capsys) -> None:
    monkeypatch.setenv("HTTP_TIMEOUT", "invalid")
    assert main(["stats"]) == 1
    assert "Configuration error" in capsys.readouterr().out


def test_invalid_limit() -> None:
    with pytest.raises(SystemExit) as exc:
        main(["jobs", "--limit", "0"])
    assert exc.value.code == 2
