"""Default locations of the files inside a GCwerks directory.

Subclass :class:`GCWerksPaths` to add the files of a specific application
(e.g. ``r1.paths.R1Paths``).
"""

from dataclasses import dataclass
from pathlib import Path


def absolute_path(path: str | Path, base: str | Path | None = None) -> Path:
    """Return ``path`` as a normalized absolute path.

    :param path: The path. ``~`` is expanded.
    :param base: Directory of relative paths (default: current directory).
    """
    path = Path(path).expanduser()
    if not path.is_absolute():
        path = Path(base).expanduser() / path if base is not None else path
    return path.resolve()


@dataclass(frozen=True)
class GCWerksPaths:
    """Resolve the standard file locations of one GCwerks directory.

    :param root: The GCwerks directory. ``~`` is expanded and a relative
        directory is made absolute from the current directory, so the paths
        stay valid if the current directory changes later.
    """

    root: Path

    def __post_init__(self) -> None:
        object.__setattr__(self, "root", absolute_path(self.root))

    def path(self, relative: str | Path) -> Path:
        """Return ``relative`` inside the directory."""
        return self.root / relative

    def resolve(self, path: str | Path) -> Path:
        """Return an absolute ``path``, taking relative paths from the root.

        Use it for paths written in the GCwerks files (e.g. in
        ``gcwerks.conf``), which the C programs opened from the GCwerks
        directory.
        """
        return absolute_path(path, base=self.root)

    @property
    def config_dir(self) -> Path:
        return self.root / "config"

    @property
    def peak_list(self) -> Path:
        return self.config_dir / "peak.list"

    @property
    def site_codes(self) -> Path:
        return self.config_dir / "site.codes"

    @property
    def gcwerks_conf(self) -> Path:
        return self.config_dir / "gcwerks.conf"

    @property
    def standards(self) -> Path:
        return self.config_dir / "standards"

    @property
    def standards_factors(self) -> Path:
        return self.config_dir / "standards.factors"

    @property
    def standards_drift(self) -> Path:
        return self.config_dir / "standards.drift"

    @property
    def ports_log(self) -> Path:
        """Folder of the ports log files (see :mod:`gcwerks.io.ports`)."""
        return self.root / "logs" / "ports.log"

    @property
    def calc_dir(self) -> Path:
        """Folder of the results files ``calc.<yyyy>`` (see :mod:`gcwerks.io.calc`)."""
        return self.root / "results" / "calc"

    def calc(self, year: int) -> Path:
        """The results file of a year."""
        return self.calc_dir / f"calc.{year}"

    @property
    def flags(self) -> Path:
        """Folder of the flags of single runs (see :mod:`gcwerks.io.flags`)."""
        return self.root / "data" / "flags"

    @property
    def range_flags(self) -> Path:
        """Folder of the flags of periods (see :mod:`gcwerks.io.flags`)."""
        return self.root / "data" / "flags-range"

    def year_dir(self, year: int) -> Path:
        """The folder of a year (``<yy>``) with its runs."""
        return self.root / f"{year % 100:02d}"

    def run_log_dir(self, year: int) -> Path:
        """The folder listing the runs of a year (see :mod:`gcwerks.io.runs`)."""
        return self.year_dir(year) / "run.log"

    @property
    def integrator_dir(self) -> Path:
        return self.root / "integrator"

    def peakid_dir(self, channel: str = "channel0") -> Path:
        """The peak identification files of a channel (see :mod:`gcwerks.io.peakid`)."""
        return self.integrator_dir / channel / "peakid"
