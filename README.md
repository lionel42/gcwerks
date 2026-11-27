# GCwerks

Python package with utilites for GCwerks https://www.gcwerks.com/

* directory structure
* text files
* binary strip-chart and chromatogram files
* command line tools


```
pip install gcwerks
```

## Development

```
pip install -e ".[dev]"     # pytest and ruff
pytest
ruff check . && ruff format --check .   # also run by the CI on every push and pull request
```

To release, set `__version__` in `src/gcwerks/__init__.py`, commit, and push
a tag with the same version:

```
git tag v0.1.0 && git push origin v0.1.0
```

The [publish workflow](.github/workflows/publish.yml) then runs the tests and
publishes the package to PyPI. Running that workflow by hand from the
Actions tab publishes to TestPyPI instead.

## Contents

```
src/gcwerks/
├── paths.py        GCWerksPaths: locations of the config/ files (subclass to add more)
├── config.py       GCWerksConfig: peak list, aliases, site codes, gcwerks.conf
├── species.py      gas aliases from openghg-defs, alias resolution
├── io/
│   ├── text.py     whitespace-table reader, yymmdd dates, pad()
│   ├── peaks.py    peak.list
│   ├── peakid.py   integrator/<channel>/peakid: rt, window and ions of each compound, by version
│   ├── conf.py     gcwerks.conf, site.codes, instrument → site code
│   ├── standards.py standards, standards.factors and *.drift files
│   ├── runs.py     run names (yymmdd.hhmm.type.port), <yy>/run.log listing
│   ├── ports.py    logs/ports.log: the tank on each port over time
│   ├── calc.py     results/calc/calc.<yyyy>: the results of each run (binary)
│   ├── flags.py    data/flags and data/flags-range: flags set by hand, by run and gas
│   ├── export.py   gcexport output (values and flags per gas), gcexport command
│   ├── compress.py chromatogram_uncompress (port of chromatogram_compress.c)
│   ├── stripchart.py strip-chart files (port of stripchart_read.c)
│   ├── chromatogram.py mass-spectrometer chromatogram files (*.cm)
│   └── read.py     gcwerks-read: print a strip-chart or chromatogram file
├── standards.py    Standards: tank values per gas, with drift
├── stats.py        mean with a 2σ filter (port of libfilter's StdevFilter)
└── cli.py          argparse helpers
```

Next to the package, `data/` has example files (also used by the tests) and
`original_files/` the GCwerks C sources that `io/compress.py` and
`io/stripchart.py` port.

## Strip charts and chromatograms

```python
from gcwerks.io.stripchart import read_stripchart
from gcwerks.io.chromatogram import read_chromatogram

fields = read_stripchart("data/261027.0657.air.1.sc")   # {name: StripChartField}
fields["trapAT1"].to_series()                           # values indexed by time (s)

chromatogram = read_chromatogram("data/261004.1054.air.7.cm")
chromatogram.start, chromatogram.times, chromatogram.tic
chromatogram.channels()["43"]                           # an ion, indexed by time (s)
```

The layouts of the `*.cm` files were worked out from the files; see the docstring
of `io/chromatogram.py`. The SIM runs before 2012-04 are stored by time windows
(`chromatogram.windows`), a mass measured in several windows being one ion per window.

```
gcwerks-read FILE                  # list the fields (or ions) of the file
gcwerks-read FILE -f trapAT1       # time and values of a field, tab-separated
gcwerks-read FILE.cm -f tic -f 43  # TIC and an ion; -f all for every field
```

The format is detected from the content of the file, not its name
(`--format stripchart|chromatogram` to force it).

## Peak identification

```python
from gcwerks.io.peakid import peakid_versions, read_peakid, read_peakid_versions
from gcwerks.paths import GCWerksPaths

paths = GCWerksPaths("/agage/jungfraujoch-medusa")
peakid_versions(paths.peakid_dir())           # files indexed by the time they apply from
read_peakid_versions(paths.peakid_dir())      # all versions: valid_from, file, name, rt, window, ions
```

## Runs, tanks and gcexport

```python
from gcwerks.io.export import gcexport_columns, gcexport_command, read_gcexport, run_gcexport
from gcwerks.io.ports import read_ports_log, tanks_on_ports
from gcwerks.io.runs import list_runs
from gcwerks.paths import GCWerksPaths

paths = GCWerksPaths("/agage/jungfraujoch-medusa")
runs = list_runs(paths, [2025])                    # name, time, type, port
ports = read_ports_log(paths.ports_log)            # time, port, tank, regulator, ..., comment
runs["tank"] = tanks_on_ports(ports, runs["time"], runs["port"])

command = gcexport_command(paths.root, gcexport_columns(["CFC-12"], ["area", "C"]))
export = read_gcexport(run_gcexport(command, "export.txt"))
export.meta                  # time, type, sample
export.values["CFC-12"]      # area, C (floats)
export.flags["CFC-12"]       # "", "H", "*", "F", ...
export.long()                # one row per run, gas and variable
```

Times are GMT, as naive timestamps. Values flagged `*` or `F`
(`gcwerks.io.export.INVALID_FLAGS`) should not be used.

## Results and flags, without gcexport

`results/calc/calc.<yyyy>` holds what gcexport prints: one binary record per
run, with the peak values, the calculated results and the flags of each gas
of `peak.list`.

```python
from gcwerks.io.calc import read_calc
from gcwerks.io.flags import read_flags, read_range_flags, run_flags
from gcwerks.io.peaks import read_peak_list

gases = read_peak_list(paths.peak_list)["name"].tolist()
calc = read_calc(paths.calc(2026), gases)   # about 1.5 s for a year
calc.meta                     # time, sample_time, run ("std.3"), type, port, tank, stdtank, regulator, volume, ...
calc.values["CFC-12"]         # rt, w, ht, area, ..., C_ht, C_a, C, ..., Cstd (floats)
calc.flags["CFC-12"]          # flag_ht, flag_a, flag, flag_pollution ("" if not set)

# The flags set by hand that apply to each run, with their comments
lines = run_flags(
    calc.meta["time"], calc.meta["type"], calc.meta["port"],
    read_flags(paths.flags), read_range_flags(paths.range_flags),
)                             # run, gas ("all": the whole run), flag, comment, source
```

`C` is the reported concentration: from the height (`C_ht`) when `flag` is
`H`, else from the area (`C_a`). `F` in `flag_ht` and `flag_a` is a flag of
`data/flags` or `data/flags-range`; `*` and `B` come from GCwerks itself.

## Configuration

```python
import pandas as pd
from gcwerks import GCWerksConfig, Standards

config = GCWerksConfig.from_dir("/agage/R1/medusa")
config.gases                        # ["CFC-12", "N2O", ...]
config.reference_tank("CFC-12")     # the scale column of peak.list
config.resolve_gas("CFC12")         # peak.list name of an alias
config.conf_path("R1-standards-path")

standards = Standards.from_files(
    config.paths.standards, [config.paths.standards_drift], config.aliases
)
standards.get_values(["J-102"], "CFC-12", [pd.Timestamp("2024-07-01")])
```

To add the files of an application, subclass `GCWerksPaths` and point
`GCWerksConfig.paths_class` at the subclass, as `r1.paths.R1Paths` and
`r1.io.config.R1Config` do.

## Command line helpers

`gcwerks.cli` builds tools that take the GCwerks directory as an argument.
Every tool then handles the directory, logging and gas options the same way.

```python
import argparse
from gcwerks import GCWerksConfig
from gcwerks.cli import add_gas_argument, run_commands

def add_parser(subparsers):
    parser = subparsers.add_parser("show", help="show the reference tank of a gas")
    add_gas_argument(parser, required=True)
    parser.set_defaults(run=run)

def run(args):
    config = GCWerksConfig.from_dir(args.gcdir)
    print(config.reference_tank(config.resolve_gas(args.gas)))

show = argparse.Namespace(add_parser=add_parser, run=run)  # usually a module

def main(argv=None):
    run_commands("mytool", "My GCwerks tool.", [show], argv)
```

```
mytool -C /agage/R1/medusa -v show --gas CFC-12
```

| Helper | Adds |
|---|---|
| `add_gcdir_argument(parser)` | `-C` / `--gcdir` / `-gcdir` → `args.gcdir`, an existing directory, `.` by default |
| `add_verbose_argument(parser)` | `-v` (info), `-vv` (debug) → `args.verbose` |
| `add_gas_argument(parser)` | `--gas` → `args.gas` |
| `setup_logging(verbose)` | logging configured for that verbosity |
| `build_parser(prog, description, commands)` | the directory and verbosity options plus the subcommands. The options are accepted before or after the subcommand; after wins when given twice |
| `run_commands(prog, description, commands, argv)` | parses the arguments, sets up logging and runs the subcommand |

## Gas aliases

Gases keep the name written in `peak.list`. The other names of a gas are
taken from the species of
[openghg-defs](https://github.com/openghg/openghg_defs/blob/main/openghg_defs/data/species_info.json)
(the key and the `alt` names), ignoring case: `CFC12`, `cfc-12` and `CFC-12`
all resolve to the `peak.list` name `CFC-12`. GCwerks' `peak.aliases` is not
read.

## Assumptions

The GCwerks C library sources were not available, so these formats were
inferred from how the R1 programs use them. Check them against real files.

| File | Format assumed |
|---|---|
| `config/peak.list` | `name [scale ...]`: the 2nd column, if any, is the reference tank; `#` comments out a gas |
| `integrator/<channel>/peakid/<yymmdd[.hhmm]>` | applies from the date of its name (`yymm`: the 1st); `name rt window target_ion qualifier_ion_1 qualifier_ion_2` (s, full window width, ion 0 = none), then 6 undocumented numbers in the newer files |
| `config/gcwerks.conf` | `key value` |
| `config/site.codes` | `site code`: `site` is an instrument-name prefix |
| `config/standards` | header `tank gas1 gas2 ...`, 0 = no value |
| `config/standards.factors` | `gas factor` |
| `*.drift` | `tank gas fit date0 r0 p0 date1 r1 p1`. `fit` 1 is linear. `fit` 0 is logarithmic in the pressure, as in the header of the drift files: `r0 + (r1 - r0) * ln(p / p0) / ln(p1 / p0)`, with `p` falling linearly from `p0` to `p1` (linear if the pressures are missing or equal). Values are held constant outside `[date0, date1]`. Several segments of one tank are joined linearly. `R0` is the base value: the meaning of `use_drift_r0` (set to 0 in `R1calc2`) is unknown |
| `chromatograms/<channel>/*` (`*.cm`) | two layouts, see `io/chromatogram.py`. Layout A (from 2012-04, and the scans before): times in ms, or scan indices times the time between scans (offset 36) when the time scale (offset 20) is 0. Layout B (SIM runs before 2012-04: time scale 0, kind 0 at offset 16): one time window after the other, each with its start, time between scans, TIC and masses (`Chromatogram.windows`: first scan of each); checked on the Medusa files, the TIC being the sum of the masses. The kind of run (offset 16: 0 SIM of layout B, 1 scan, 2 tune, 3 TOF, 4 SIM, 5 scan) is `Chromatogram.kind`; `Chromatogram.is_scan` for 1 and 5, checked against the `.scan` names: each scan keeps one centroided peak per unit mass above a threshold (100 counts in the Medusa scans), at its measured mass |
| `results/calc/calc.<yyyy>` | little endian, one record per run: a header of 248 bytes, then 128 bytes per gas of `peak.list`, in its order. The fields follow `config/Old/gcwerks-results.key`. The header has one more int32 at offset 100, always 0. A gas block has 31 float32 (`blank_ratio` of the key is missing; `C_blank` is the field mostly NaN) and the 4 flag characters. Checked on the Jungfraujoch files 2007–2026 (each size is a multiple of the record size), against the peaks files (same 18 peak values) and the flag files. A gas listed twice in `peak.list` (`PFTEA`) has two blocks; the second is named `PFTEA~2` |
| `data/flags/<yymm>` | `date time gas flag comment`; the gas `all` flags the run. The comment may start with `#` |
| `data/flags-range/<yyyy>`, `multiyear_periods` | `start_date start_time end_date end_time type gas flag # comment`; an end of `- -` is the start; `type` is a run type, a port number or `all`; both ends inclusive |
| dates | `yymmdd`: years starting with 9 are in the 1900s |
| `StdevFilter` | mean ± 2 sample σ of all values, one rejection pass, only with ≥ 3 values |

## Tests

```
pytest
```

The tests use a small GCwerks directory in `tests/data/gcdir/`.
