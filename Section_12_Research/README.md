# Research

Offline studies, reproducible report sources and research dashboards live here.
The chart and live runner remain in Sections 1–11.

- `cli/`: study, export and analysis commands.
- `reports/`: research results, configurations and reproducibility scripts.
- `ui/`: strategy analyzer browser assets.
- `fixes/`: archived research fixes and notes.
- `docs/`: research methods and study documentation.
- `launchers/`: optional research dashboard launcher.

From the repository root:

```sh
python3 -m Section_12_Research.cli.open_strategy_study --help
python3 -m Section_12_Research.cli.study_btc_hour_sequences --help
```

Runtime features that the app's research views consume remain in their owning
runtime sections. Moving files does not retire those features or replay history.

## DI indicator comparison

Open [the ENAUSDT 5-minute study](reports/di_ratio/ENAUSDT_5m_30days_20261203/comparison.html)
in a browser. The report embeds its 8,640 candles and JavaScript, so it needs no
server or Python. It compares raw DI, log ratio, normalized balance and
spread-weighted ratio, with synchronized charts and a 30 November example.

[Results and limitations](reports/di_ratio/ENAUSDT_5m_30days_20261203/VARIANT_RESULTS.md)
and the study's README explain the sample and calculations. These are descriptive
research results, not evidence of a profitable trading strategy.

## Copy verification

This checkout includes the research artifacts tracked in Git, including frozen
compressed datasets and offline reports. It does not include uncommitted studies
that may exist on another laptop. Before removing an old installation, inventory
its local research separately.

From the repository root on macOS, verify the research copy with:

```sh
shasum -a 256 -c Section_12_Research/RESEARCH_FILES.sha256
```

Keep this source checkout separate from `TradingIndicatorData` and the installed
application. Opening research reports does not start another live runner.
