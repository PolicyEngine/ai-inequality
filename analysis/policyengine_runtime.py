"""Managed PolicyEngine runtime helpers for reproducible analysis runs."""

from __future__ import annotations

import functools
import hashlib
import importlib.metadata
import json
import math
import sys
import threading

from .data_source import checked_sha256
from .run_record import dataset_sha256, file_sha256

#: Stored input columns that policyengine-us has since renamed, mapped to the
#: live input. policyengine-us 1.777.0 replaced ``would_claim_wic`` with
#: ``takes_up_wic_if_eligible`` (Person, MONTH, default True), and ``wic`` is
#: ``defined_for`` the new flag. Microcosm's certified US default, its
#: 15 September 2026 release, is build p plus one column, so it still stores
#: the old name; the 2.x engine ignores it and every WIC-eligible person takes
#: WIC up. Mapping the stored draw restores the seeded take-up. The rename is
#: skipped on an engine that still knows the old name, and on data that already
#: carries the new one, so it retires itself once the data is re-cut.
LEGACY_INPUT_RENAMES = {"would_claim_wic": "takes_up_wic_if_eligible"}

#: Programs kept out of household net income. policyengine-us 1.764.x lists
#: ``head_start`` and ``early_head_start`` in ``gov.household.household_benefits``
#: and values each enrollee at per-enrollee program cost; Early Head Start
#: take-up is not seeded, so it defaults to every eligible person (children
#: under the age limit and pregnant people). That put $124B of Early Head Start
#: and $5B of Head Start into the 2030 baseline's net income on build p
#: (analysis/outputs/transfer_detail_buildp_published.json) and let it respond
#: to the wage shocks. policyengine-us 2.x lists only
#: ``household_head_start_benefits``, which is zero unless
#: ``gov.simulation.include_head_start_benefits_in_net_income`` is set (default
#: false). Dropping these names from the list counts Head Start the 2.x way on
#: either engine; on 2.x the names are not listed and nothing is applied.
#: Neither engine counts Head Start in SPM resources, so poverty rates do not
#: change.
NET_INCOME_EXCLUDED_BENEFITS = ("head_start", "early_head_start")

#: Bump when anything that changes computed values without changing a package
#: version is added here (for example a new legacy rename), so resume stores
#: written before the change are not reused after it. Revision 2 excluded
#: ``NET_INCOME_EXCLUDED_BENEFITS`` from household benefits through ``reform=``,
#: which also put simulations into reform mode (see
#: ``net_income_exclusion_system``); revision 3 applies it through the
#: tax-benefit system instead. Revision 4 adds the data file to the
#: fingerprint and changes no computed value (``fingerprint_without_data``).
RUNTIME_REVISION = 4

#: The revision whose computed values ``RUNTIME_REVISION`` 4 still gives. Runs
#: saved at it carry a digest that names no data file.
REVISION_WITHOUT_DATA = {4: 3}


#: How deep a run's stack may go. On policyengine-us 2.x a shifted branch's
#: first Medicaid read evaluates the cold baseline's Medicaid chain (through
#: TANF, SSI and more) inside the branch's own stack, past Python's default
#: limit of 1,000 frames.
DEEP_RECURSION_LIMIT = 20_000
DEEP_STACK_BYTES = 512 * 2**20


_deep_stack = threading.local()
_deep_stack_lock = threading.Lock()
_deep_stack_users = 0
_deep_stack_previous_limit = None


def _set_recursion_limit(limit):
    sys.setrecursionlimit(limit)


def _reserve_deep_limit():
    """Raise the process's recursion limit for one more worker."""
    global _deep_stack_users, _deep_stack_previous_limit
    with _deep_stack_lock:
        if _deep_stack_users == 0:
            _deep_stack_previous_limit = sys.getrecursionlimit()
            _set_recursion_limit(max(_deep_stack_previous_limit, DEEP_RECURSION_LIMIT))
        _deep_stack_users += 1


def _release_deep_limit():
    """Drop one worker's reservation; the last restores the earlier limit.

    policyengine-us 2.x raises the limit once, when it is first imported. A
    worker that did that import would otherwise take the engine's own limit away
    from every later run in the process.
    """
    global _deep_stack_users
    with _deep_stack_lock:
        _deep_stack_users -= 1
        if _deep_stack_users == 0:
            engine = sys.modules.get("policyengine_us")
            floor = getattr(engine, "_RECURSION_LIMIT_FLOOR", 0)
            _set_recursion_limit(max(_deep_stack_previous_limit, floor))


def run_with_deep_stack(fn, *args, **kwargs):
    """``fn(*args, **kwargs)`` on a thread with a deep stack and recursion limit.

    policyengine-us evaluates some dependency chains, such as a branch's first
    Medicaid read on a fresh simulation, deeper than Python's default limit of
    1,000 frames. Returns what ``fn`` returns and raises what it raises.
    Called from inside such a thread, it runs ``fn`` there. The recursion
    limit is process-wide, so overlapping calls share it. Each worker raises
    it on starting and releases it on finishing, so only a running worker
    holds it, however its caller stops waiting; the last to finish restores
    the earlier limit, and a restore that fails reaches the caller. The stack
    size applies only to the thread started while it is set, under the lock.
    """
    if getattr(_deep_stack, "active", False):
        return fn(*args, **kwargs)

    outcome = {}

    def target():
        _deep_stack.active = True
        try:
            _reserve_deep_limit()
        except BaseException as error:  # re-raised on the calling thread
            outcome["error"] = error
            return
        try:
            outcome["value"] = fn(*args, **kwargs)
        except BaseException as error:
            outcome["error"] = error
        finally:
            try:
                _release_deep_limit()
            except BaseException as error:
                outcome["cleanup_error"] = error

    with _deep_stack_lock:
        previous_size = threading.stack_size(DEEP_STACK_BYTES)
        try:
            thread = threading.Thread(target=target, name="deep-stack")
            thread.start()
        finally:
            threading.stack_size(previous_size)
    thread.join()
    if "error" in outcome:
        if "cleanup_error" in outcome:
            outcome["error"].add_note(
                "The deep-stack worker also couldn't restore the recursion limit: "
                f"{outcome['cleanup_error']!r}"
            )
        raise outcome["error"]
    if "cleanup_error" in outcome:
        raise RuntimeError(
            "the deep-stack worker couldn't restore the recursion limit"
        ) from outcome["cleanup_error"]
    return outcome["value"]


def drop_excluded_benefits(parameters, removed: set[str]):
    """Drop ``NET_INCOME_EXCLUDED_BENEFITS`` from every dated benefits list.

    Filters each dated value of ``gov.household.household_benefits`` in place,
    keeping the order of the other names, and adds each name it removed to
    ``removed``. A tree without that parameter is returned unchanged.
    """

    household = getattr(getattr(parameters, "gov", None), "household", None)
    node = getattr(household, "household_benefits", None)
    for at_instant in getattr(node, "values_list", ()):
        kept = [
            name
            for name in at_instant.value
            if name not in NET_INCOME_EXCLUDED_BENEFITS
        ]
        removed.update(set(at_instant.value) - set(kept))
        at_instant.value = kept
    return parameters


def net_income_exclusion_reform(removed: set[str] | None = None):
    """Return a reform class that applies ``drop_excluded_benefits``.

    Each name the loaded engine actually listed and the reform removed is added
    to ``removed``, so a caller can record what was excluded.
    """

    from policyengine_core.reforms import Reform

    removed = set() if removed is None else removed

    class ExcludeFromHouseholdBenefits(Reform):
        def apply(self):
            self.modify_parameters(
                lambda parameters: drop_excluded_benefits(parameters, removed)
            )

    return ExcludeFromHouseholdBenefits


def listed_excluded_benefits(system) -> set[str]:
    """The ``NET_INCOME_EXCLUDED_BENEFITS`` names a tax-benefit system lists.

    Reads every dated value of ``gov.household.household_benefits``; a system
    without that parameter lists none.
    """

    parameters = getattr(system, "parameters", None)
    household = getattr(getattr(parameters, "gov", None), "household", None)
    node = getattr(household, "household_benefits", None)
    listed = {
        name
        for at_instant in getattr(node, "values_list", ())
        for name in at_instant.value
    }
    return listed & set(NET_INCOME_EXCLUDED_BENEFITS)


def parameter_override_reform(overrides: dict[str, float]):
    """A reform that sets each dotted parameter path to its value in every year.

    For sensitivity runs of a calibrated assumption, such as Medicaid's
    secondary-payer multiplier for enrollees with employer coverage
    (``calibration.gov.hhs.medicaid.secondary_payer.esi_cost_multiplier``).
    """

    from policyengine_core.reforms import Reform

    return Reform.from_dict(
        {path: {"2000-01-01.2100-12-31": value} for path, value in overrides.items()},
        country_id="us",
    )


def parse_parameter_overrides(parser, pairs):
    """``{path: value}`` from ``PATH=VALUE`` strings; each path at most once."""

    overrides = {}
    for pair in pairs:
        path, sep, value = pair.partition("=")
        path = path.strip()
        if not sep or not path:
            parser.error(f"--parameter takes PATH=VALUE, not {pair!r}")
        if path in overrides:
            parser.error(f"--parameter sets {path} twice")
        try:
            number = float(value)
        except ValueError:
            number = math.nan
        if not math.isfinite(number):
            parser.error(f"--parameter {path} needs a finite number, not {value!r}")
        overrides[path] = number
    return overrides


def parameter_value(system, path: str, instant: str):
    """The value a tax-benefit system's parameter ``path`` takes at ``instant``.

    Resolves ``path`` with policyengine-core's ``get_child``, the resolver
    ``Reform.from_dict`` uses, so bracket paths such as
    ``gov.states.ca.tax.income.rates.single[0].rate`` read back too.
    """

    return system.parameters.get_child(path)(instant)


def net_income_exclusion_system(
    removed: set[str] | None = None,
    parameter_overrides: dict[str, float] | None = None,
):
    """A policyengine-us tax-benefit system with the exclusion applied.

    Returns None when the installed engine lists none of
    ``NET_INCOME_EXCLUDED_BENEFITS`` (policyengine-us 2.x) and the caller sets
    no ``parameter_overrides``, so nothing is applied there. Otherwise the
    system is built with the exclusion reform where the engine lists an
    excluded name, and with ``parameter_override_reform(parameter_overrides)``
    where the caller sets any, and passed to the simulation as
    ``tax_benefit_system``, never as ``reform=``:
    policyengine-core's ``Simulation.__init__`` puts a simulation given
    ``reform=`` into reform mode (``simulation.baseline`` is a cloned baseline
    branch), every branch cloned from it inherits that, and policyengine-us's
    ``medicaid_slcsp_state_denominator`` then reads each scenario branch's
    denominator from the unshocked baseline branch. That would change Medicaid
    valuation in every scenario, which has nothing to do with Head Start.
    """

    from policyengine_us.system import system as default_system

    listed = listed_excluded_benefits(default_system)
    if not listed and not parameter_overrides:
        return None
    from policyengine_us import CountryTaxBenefitSystem

    reforms = []
    if listed:
        reforms.append(net_income_exclusion_reform(removed))
    if parameter_overrides:
        reforms.append(parameter_override_reform(parameter_overrides))
    return CountryTaxBenefitSystem(
        reform=reforms[0] if len(reforms) == 1 else tuple(reforms)
    )


def apply_legacy_input_renames(sim) -> dict[str, str]:
    """Set each renamed live input from the stored legacy column, every period.

    Reads the per-year person tables the dataset loaded (they keep columns the
    engine ignored), checks they line up with the simulation's persons, and
    sets the live input for every month (or year) of every dataset year.
    Returns the renames applied.
    """

    variables = sim.tax_benefit_system.variables
    datasets = getattr(getattr(sim, "dataset", None), "datasets", None)
    if not isinstance(datasets, dict):
        return {}
    applied: dict[str, str] = {}
    for legacy, live in LEGACY_INPUT_RENAMES.items():
        if legacy in variables or live not in variables:
            continue
        periods_by_year = {}
        for year, single_year in sorted(datasets.items()):
            person = getattr(single_year, "person", None)
            columns = getattr(person, "columns", ())
            if legacy not in columns or live in columns:
                continue
            periods_by_year[year] = person
        if not periods_by_year:
            continue
        definition_period = str(variables[live].definition_period)
        for year, person in periods_by_year.items():
            stored_ids = person["person_id"].to_numpy()
            simulated_ids = sim.calculate("person_id", period=year).values
            if (
                len(stored_ids) != len(simulated_ids)
                or (stored_ids != simulated_ids).any()
            ):
                raise ValueError(
                    f"Cannot map {legacy!r} onto {live!r} for {year}: the "
                    "stored person table is not in the simulation's person order."
                )
            values = person[legacy].to_numpy().astype(bool)
            if definition_period == "month":
                for month in range(1, 13):
                    sim.set_input(live, f"{year}-{month:02d}", values)
            else:
                sim.set_input(live, str(year), values)
        applied[legacy] = live
    return applied


def _fingerprint(revision: int, **data) -> dict:
    """The packages, renames and exclusions behind a run, with their digest."""

    packages = {}
    # spm-calculator owns the SPM threshold formulas under policyengine-us
    # 2.x, and policyengine-us accepts more than one version of it.
    for package in (
        "policyengine",
        "policyengine-us",
        "policyengine-core",
        "spm-calculator",
    ):
        try:
            packages[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            packages[package] = None
    fingerprint = {
        "packages": packages,
        "legacy_input_renames": dict(sorted(LEGACY_INPUT_RENAMES.items())),
        "net_income_excluded_benefits": sorted(NET_INCOME_EXCLUDED_BENEFITS),
        "runtime_revision": revision,
        **data,
    }
    fingerprint["digest"] = hashlib.sha256(
        json.dumps(fingerprint, sort_keys=True).encode()
    ).hexdigest()[:16]
    return fingerprint


def runtime_fingerprint(
    dataset_sha256: str,
    parameter_overrides: dict[str, float] | None = None,
    factory_settings=None,
) -> dict:
    """Identify the runtime and data file whose results a resume store may reuse.

    The package versions, ``RUNTIME_REVISION`` and the sha256 of the data file
    pin what a run computes. The digest is what resume stores compare. Refuses
    a missing or malformed sha256: two runs that both lack one would otherwise
    share a digest whatever files they loaded. A sensitivity run's
    ``parameter_overrides`` change the digest too, and so does what a caller's
    own simulation factory says it depends on (``factory_settings``).
    """

    data = {"dataset_sha256": checked_sha256(dataset_sha256)}
    if parameter_overrides:
        data["parameter_overrides"] = {
            path: float(value) for path, value in sorted(parameter_overrides.items())
        }
    if factory_settings is not None:
        data["factory_settings"] = factory_settings
    return _fingerprint(RUNTIME_REVISION, **data)


def fingerprint_without_data() -> dict:
    """The fingerprint of a run saved before fingerprints named the data file.

    For ``compute_windfall_scenarios`` alone, which reproduces an archived run
    and checks its data file apart from the digest.
    """

    return _fingerprint(REVISION_WITHOUT_DATA.get(RUNTIME_REVISION, RUNTIME_REVISION))


def us_dataset_file(dataset: str | None = None, allow_unmanaged: bool = False) -> str:
    """The local file ``managed_us_microsimulation`` loads for these arguments.

    Downloads a remote file the way policyengine does, so the simulation that
    follows finds it on disk.
    """

    from policyengine.provenance import manifest

    uri = manifest.resolve_managed_dataset_reference(
        "us", dataset, allow_unmanaged=allow_unmanaged
    )
    if "://" not in uri:
        return uri
    try:
        from policyengine.provenance.dataset_materialization import materialize_dataset
    except ImportError:  # policyengine 5.x
        from policyengine.provenance.dataset_sources import materialize_dataset_source

        explicit_uri = allow_unmanaged and dataset is not None and "://" in dataset
        return materialize_dataset_source(
            manifest.resolve_local_managed_dataset_source(
                "us", uri, allow_local_mirror=not explicit_uri
            )
        )
    return str(materialize_dataset("us", dataset, allow_unmanaged=allow_unmanaged).path)


def managed_us_run(
    *,
    dataset: str | None = None,
    allow_unmanaged: bool = False,
    parameter_overrides: dict[str, float] | None = None,
):
    """``(microsim_factory, fingerprint)`` for a run on one data file.

    Hashes the file first, so a resume store can be read before any simulation
    starts. Every simulation the factory builds must then load that same file.
    """

    sha256 = file_sha256(us_dataset_file(dataset, allow_unmanaged))
    factory = functools.partial(
        managed_us_microsimulation,
        dataset=dataset,
        allow_unmanaged=allow_unmanaged,
        parameter_overrides=parameter_overrides,
        expected_dataset_sha256=sha256,
    )
    return factory, runtime_fingerprint(sha256, parameter_overrides)


def managed_us_microsimulation(
    *,
    dataset: str | None = None,
    allow_unmanaged: bool = False,
    parameter_overrides: dict[str, float] | None = None,
    expected_dataset_sha256: str | None = None,
    **kwargs,
):
    """Construct a US Microsimulation pinned to the current PolicyEngine bundle.

    Stored inputs the engine has renamed are mapped onto their live names (see
    ``LEGACY_INPUT_RENAMES``), and household benefits leave out
    ``NET_INCOME_EXCLUDED_BENEFITS``. The bundle metadata that every output
    carries records the renames applied and the benefit names removed.

    ``parameter_overrides`` maps dotted parameter paths to values set in every
    year, for sensitivity runs. Each must read back from the simulation's own
    system in the analysis year, and the bundle records them as
    ``parameter_overrides``; without any, the bundle is unchanged.

    With ``expected_dataset_sha256``, refuses a simulation that loaded any
    other file, or one whose record doesn't say which file it loaded.
    """

    from policyengine.tax_benefit_models.us import managed_microsimulation

    if "reform" in kwargs or "tax_benefit_system" in kwargs:
        raise ValueError(
            "managed_us_microsimulation builds its own tax-benefit system for "
            "the net-income exclusion; compose any other reform into "
            "net_income_exclusion_system() instead of passing reform= or "
            "tax_benefit_system=."
        )
    removed: set[str] = set()
    overrides = {path: float(value) for path, value in (parameter_overrides or {}).items()}
    system = net_income_exclusion_system(removed, overrides)
    if system is not None:
        kwargs["tax_benefit_system"] = system
    sim = managed_microsimulation(
        dataset=dataset,
        allow_unmanaged=allow_unmanaged,
        **kwargs,
    )
    if getattr(sim, "baseline", None) is not None:
        raise RuntimeError(
            "managed_us_microsimulation built a simulation in reform mode "
            "(simulation.baseline is set); scenario branches would read the "
            "unshocked baseline's Medicaid denominator."
        )
    bundle = getattr(sim, "policyengine_bundle", None)
    if expected_dataset_sha256 is not None:
        loaded = dataset_sha256(bundle or {})
        if loaded != expected_dataset_sha256:
            raise RuntimeError(
                f"the simulation loaded a data file with sha256 {loaded}, not "
                f"{expected_dataset_sha256}"
            )
    # policyengine 6.x maps the same renames itself and records them in the
    # bundle; map them here only where it didn't.
    recorded = bundle.get("legacy_input_renames") if isinstance(bundle, dict) else None
    applied = dict(recorded) if recorded else apply_legacy_input_renames(sim)
    if isinstance(bundle, dict):
        bundle["legacy_input_renames"] = applied
        bundle["net_income_excluded_benefits"] = sorted(removed)
    if overrides:
        from .constants import YEAR

        instant = f"{YEAR}-01-01"
        for path, value in overrides.items():
            got = parameter_value(sim.tax_benefit_system, path, instant)
            if got != value:
                raise RuntimeError(
                    f"the simulation reads {path}={got!r} at {instant}, not the "
                    f"override {value!r}"
                )
        if isinstance(bundle, dict):
            bundle["parameter_overrides"] = dict(sorted(overrides.items()))
    return sim


def managed_uk_microsimulation(
    *,
    dataset: str | None = None,
    allow_unmanaged: bool = False,
    **kwargs,
):
    """Construct a UK Microsimulation pinned to the current PolicyEngine bundle.

    Falls back to loading `policyengine_uk.Microsimulation` directly when
    the managed runtime cannot be imported (e.g. the bundled
    policyengine-us version and HuggingFace data release manifest are out
    of sync locally). The direct path still uses the HF-hosted enhanced
    FRS dataset and HUGGING_FACE_TOKEN for authentication.
    """
    try:
        from policyengine.tax_benefit_models.uk import managed_microsimulation

        return managed_microsimulation(
            dataset=dataset,
            allow_unmanaged=allow_unmanaged,
            **kwargs,
        )
    except Exception:
        from policyengine_uk import Microsimulation

        return Microsimulation(
            dataset=dataset
            or "hf://policyengine/policyengine-uk-data/enhanced_frs_2023_24.h5"
        )


def policyengine_bundle(sim) -> dict:
    """Return a detached copy of policyengine.py release metadata when present."""

    bundle = getattr(sim, "policyengine_bundle", None)
    if not isinstance(bundle, dict):
        return {}
    return dict(bundle)
