"""Connector Registry.

Runtime registry mapping platform keys to connector factories.

Registration is explicit. The registry never walks the filesystem or imports a
package directory wholesale, so templates, helpers, auth modules, base classes
and tests can never become connector entries by accident.
"""

from __future__ import annotations

from collections.abc import Callable

from jobindex.connectors.adp import AdpConnector
from jobindex.connectors.applicantpro import ApplicantProConnector
from jobindex.connectors.artha import ArthaConnector
from jobindex.connectors.ashby import AshbyConnector
from jobindex.connectors.avature import AvatureConnector
from jobindex.connectors.bamboohr import BambooHRConnector
from jobindex.connectors.base import Connector
from jobindex.connectors.breezyhr import BreezyConnector
from jobindex.connectors.careerplug import CareerPlugConnector
from jobindex.connectors.comeet import ComeetConnector
from jobindex.connectors.context import ConnectorContext
from jobindex.connectors.csod import CSODConnector
from jobindex.connectors.dayforce import DayforceConnector
from jobindex.connectors.deel import DeelConnector
from jobindex.connectors.dover import DoverConnector
from jobindex.connectors.eightfold import EightfoldConnector
from jobindex.connectors.ejobsite import EJobSiteConnector
from jobindex.connectors.exenzo import ExenzoConnector
from jobindex.connectors.firststage import FirstStageConnector
from jobindex.connectors.freshteam import FreshteamConnector
from jobindex.connectors.gem import GemConnector
from jobindex.connectors.gohire import GoHireConnector
from jobindex.connectors.greenhouse import GreenhouseConnector
from jobindex.connectors.hibob import HiBobConnector
from jobindex.connectors.hirebridge import HireBridgeConnector
from jobindex.connectors.hirehive import HireHiveConnector
from jobindex.connectors.hireology import HireologyConnector
from jobindex.connectors.hiringthing import HiringThingConnector
from jobindex.connectors.icims import IcimsConnector
from jobindex.connectors.isolvedhire import ISolvedHireConnector
from jobindex.connectors.jazzhr import JazzHRConnector
from jobindex.connectors.jboard import JBoardConnector
from jobindex.connectors.jobboardhq import JobBoardHqConnector
from jobindex.connectors.jobboardly import JobBoardlyConnector
from jobindex.connectors.jobiqo import JobiqoConnector
from jobindex.connectors.jobkit import JobKitConnector
from jobindex.connectors.jobmount import JobMountConnector
from jobindex.connectors.jobvite import JobviteConnector
from jobindex.connectors.join import JoinConnector
from jobindex.connectors.leverco import LeverConnector
from jobindex.connectors.manatal import ManatalConnector
from jobindex.connectors.niceboard import NiceboardConnector
from jobindex.connectors.nodex import NodexConnector
from jobindex.connectors.oracle import OracleConnector
from jobindex.connectors.pageup import PageUpConnector
from jobindex.connectors.paycom import PaycomConnector
from jobindex.connectors.paylocity import PaylocityConnector
from jobindex.connectors.personio import PersonioConnector
from jobindex.connectors.phenom import PhenomConnector
from jobindex.connectors.pinpoint import PinpointConnector
from jobindex.connectors.polymer import PolymerConnector
from jobindex.connectors.recooty import RecootyConnector
from jobindex.connectors.recruitee import RecruiteeConnector
from jobindex.connectors.rippling import RipplingConnector
from jobindex.connectors.sapsuccessfactors import SapSuccessFactorsConnector
from jobindex.connectors.smartjobboard import SmartJobBoardConnector
from jobindex.connectors.smartrecruiters import SmartRecruitersConnector
from jobindex.connectors.talenetic import TaleneticConnector
from jobindex.connectors.taleo import TaleoConnector
from jobindex.connectors.teamtailor import TeamtailorConnector
from jobindex.connectors.trakstar import TrakstarConnector
from jobindex.connectors.trinet import TriNetConnector
from jobindex.connectors.ultipro import UltiProConnector
from jobindex.connectors.werecruit import WeRecruitConnector
from jobindex.connectors.workable import WorkableConnector
from jobindex.connectors.workday import WorkdayConnector
from jobindex.connectors.wpjobmanager import WpJobManagerConnector
from jobindex.connectors.zohorecruit import ZohoRecruitConnector

ConnectorFactory = Callable[[ConnectorContext], Connector]
ConnectorDecorator = Callable[[ConnectorFactory], ConnectorFactory]


class ConnectorRegistry:
    """Runtime registry mapping platform keys to connector factories.

    The registry guarantees:
    - one factory per platform key, with duplicates rejected;
    - unknown keys fail loudly instead of returning ``None``;
    - factories are callable and produce a ``Connector``-compatible object;
    - ``list_platforms`` is deterministic.

    A platform key is an internal identifier (for example ``greenhouse``), not a
    display name. Case matters.
    """

    def __init__(self) -> None:
        self._factories: dict[str, ConnectorFactory] = {}

    def register(self, platform_key: str, factory: ConnectorFactory) -> None:
        """Register the factory for one platform.

        Raises:
            ValueError: if the key is empty or already registered.
            TypeError: if the factory is not callable.
        """

        if not isinstance(platform_key, str) or not platform_key.strip():
            raise ValueError("platform_key must be a non-empty string")
        if platform_key != platform_key.strip():
            raise ValueError("platform_key must not have leading or trailing whitespace")
        if platform_key in self._factories:
            raise ValueError(f"Connector for platform {platform_key!r} already registered")
        if not callable(factory):
            raise TypeError(f"Factory for {platform_key!r} must be callable")

        self._factories[platform_key] = factory

    def register_connector(self, platform_key: str) -> ConnectorDecorator:
        """Return a decorator that registers a connector factory."""

        def decorator(factory: ConnectorFactory) -> ConnectorFactory:
            self.register(platform_key, factory)
            return factory

        return decorator

    def get(self, platform_key: str, context: ConnectorContext) -> Connector:
        """Instantiate the registered connector for ``platform_key``.

        Raises:
            KeyError: if the platform is not registered.
            TypeError: if the factory result is not a ``Connector``.
            ValueError: if the connector reports a different platform key.
        """

        if platform_key not in self._factories:
            available = ", ".join(sorted(self._factories)) or "<none>"
            raise KeyError(
                f"No connector registered for platform {platform_key!r}. Available: {available}"
            )

        connector = self._factories[platform_key](context)

        for attribute in ("platform_key", "transport", "completeness"):
            if not hasattr(connector, attribute):
                raise TypeError(
                    f"Connector for {platform_key!r} missing required attribute {attribute!r}"
                )
        for method in ("list_page", "fetch_detail"):
            if not callable(getattr(connector, method, None)):
                raise TypeError(
                    f"Connector for {platform_key!r} missing required method {method!r}"
                )
        if not isinstance(connector, Connector):
            raise TypeError(f"Factory for {platform_key!r} did not return a Connector")
        if connector.platform_key != platform_key:
            raise ValueError(
                f"Connector for {platform_key!r} has mismatched platform_key: "
                f"{connector.platform_key!r}"
            )
        return connector

    def list_platforms(self) -> list[str]:
        """Return registered platform keys in deterministic order."""

        return sorted(self._factories)

    def __contains__(self, platform_key: object) -> bool:
        return isinstance(platform_key, str) and platform_key in self._factories

    def __len__(self) -> int:
        return len(self._factories)


# Global registry used by the runtime and the coverage command.
_registry = ConnectorRegistry()
_registry.register("greenhouse", GreenhouseConnector)
# Phase H S7 C1 tranche (JI-PROMPT-2026-12-07-01).
_registry.register("ashby", AshbyConnector)
_registry.register("breezyhr", BreezyConnector)
_registry.register("comeet", ComeetConnector)
_registry.register("leverco", LeverConnector)
_registry.register("manatal", ManatalConnector)
_registry.register("personio", PersonioConnector)
_registry.register("pinpoint", PinpointConnector)
_registry.register("recruitee", RecruiteeConnector)
_registry.register("smartrecruiters", SmartRecruitersConnector)
_registry.register("workable", WorkableConnector)
# Wave 1a verified-API tranche (JI-PROMPT-2026-12-08-03). Registration
# only: every connector ships disabled-by-default (no source is created
# enabled, no publication approval exists).
_registry.register("adp", AdpConnector)
_registry.register("applicantpro", ApplicantProConnector)
_registry.register("bamboohr", BambooHRConnector)
_registry.register("eightfoldai", EightfoldConnector)
_registry.register("ejobsitesoftwarecom", EJobSiteConnector)
_registry.register("gemcom", GemConnector)
_registry.register("hibob", HiBobConnector)
_registry.register("hirehive", HireHiveConnector)
_registry.register("isolvedhire", ISolvedHireConnector)
_registry.register("jobkit", JobKitConnector)
_registry.register("joincom", JoinConnector)
_registry.register("polymer", PolymerConnector)
_registry.register("rippling", RipplingConnector)
_registry.register("trakstar", TrakstarConnector)
_registry.register("wpjobmanager", WpJobManagerConnector)
# Wave 1b enterprise tranche (JI-PROMPT-2026-12-08-08). Registration
# only, disabled-by-default; ultipro is DOCUMENTED (U-D3: fixture-only,
# live verification deferred, closures disabled).
_registry.register("ultipro", UltiProConnector)
_registry.register("zohorecruit", ZohoRecruitConnector)
_registry.register("csod", CSODConnector)
_registry.register("workday", WorkdayConnector)
_registry.register("oraclerecruiting", OracleConnector)
_registry.register("taleo", TaleoConnector)
_registry.register("phenompeople", PhenomConnector)
# Wave 2 feed tranche (JI-PROMPT-2026-12-09-02; comprehensive directive
# JI-PROMPT-2026-12-09-03). Registration only, disabled-by-default;
# feed-only scope (U-D11), WeRecruit multi-run convergence (U-D12),
# one sitemap engine (U-D13). SmartJobBoard detail is DOCUMENTED
# (live detail blocked on sampled board); closures stay proof-gated.
_registry.register("teamtailor", TeamtailorConnector)
_registry.register("jobvite", JobviteConnector)
_registry.register("dover", DoverConnector)
_registry.register("hirebridge", HireBridgeConnector)
_registry.register("jazzhr", JazzHRConnector)
_registry.register("hiringthing", HiringThingConnector)
_registry.register("werecruit", WeRecruitConnector)
_registry.register("niceboard", NiceboardConnector)
_registry.register("smartjobboard", SmartJobBoardConnector)
# Wave 3 enterprise HTML tranche (JI-PROMPT-2026-12-09-03, team D-B).
# Paycom is DOCUMENTED (detail pass / listing blocked on sampled
# tenants); closures disabled by its proof gating.
_registry.register("dayforce", DayforceConnector)
_registry.register("paycom", PaycomConnector)
_registry.register("paylocity", PaylocityConnector)
_registry.register("icims", IcimsConnector)
_registry.register("sapsuccessfactors", SapSuccessFactorsConnector)
_registry.register("avature", AvatureConnector)
# Wave 3 ATS HTML/JSON-LD tranche (JI-PROMPT-2026-12-09-03, team D-C).
# WINDOWED declarations (freshteam, careerplug, pageup, trinet) are
# never closure-eligible.
_registry.register("deel", DeelConnector)
_registry.register("freshteam", FreshteamConnector)
_registry.register("careerplug", CareerPlugConnector)
_registry.register("firststage", FirstStageConnector)
_registry.register("gohire", GoHireConnector)
_registry.register("hireology", HireologyConnector)
_registry.register("pageup", PageUpConnector)
_registry.register("recooty", RecootyConnector)
_registry.register("trinet", TriNetConnector)
# Wave 3 job-board tranche (JI-PROMPT-2026-12-09-03, team D-D).
# Talenetic is DOCUMENTED (attribution blocker; fixture-verified);
# Artha is WINDOWED with detail DOCUMENTED (403-blocked); Exenzo and
# JobBoardHQ are WINDOWED and never closure-eligible.
_registry.register("jobboardly", JobBoardlyConnector)
_registry.register("jboardio", JBoardConnector)
_registry.register("jobiqo", JobiqoConnector)
_registry.register("jobboardsoftwarecom", ExenzoConnector)
_registry.register("jobboardhq", JobBoardHqConnector)
_registry.register("nodex", NodexConnector)
_registry.register("talenetic", TaleneticConnector)
_registry.register("jobmount", JobMountConnector)
_registry.register("artha", ArthaConnector)


def get_registry() -> ConnectorRegistry:
    """Return the process-wide registry."""

    return _registry


def register_connector(platform_key: str) -> ConnectorDecorator:
    """Register a connector factory on the process-wide registry."""

    return _registry.register_connector(platform_key)


def get_connector(platform_key: str, context: ConnectorContext) -> Connector:
    """Instantiate a connector from the process-wide registry."""

    return _registry.get(platform_key, context)


def list_connectors() -> list[str]:
    """List platform keys registered on the process-wide registry."""

    return _registry.list_platforms()


__all__ = [
    "ConnectorDecorator",
    "ConnectorFactory",
    "ConnectorRegistry",
    "get_connector",
    "get_registry",
    "list_connectors",
    "register_connector",
]
