from coliziune.bench.charts import Bar, Group, grouped_bars
from coliziune.bench.gpu import summarise
from coliziune.bench.report import METRICS, Counts, bootstrap


def counts(tp, fp, fn) -> Counts:
    return Counts(tp=tp, fp=fp, fn=fn)


def test_bootstrap_interval_contains_the_point_estimate():
    cases = [{"x": counts(1, 0, 0)}] * 6 + [{"x": counts(0, 1, 1)}] * 4
    est = bootstrap(cases, METRICS["f1"], resamples=500)
    assert est.value == 12 / 20
    assert est.low <= est.value <= est.high
    assert est.low > 0 and est.high < 1


def test_paired_difference_of_identical_sides_is_zero():
    cases = [{"a": counts(1, 0, 0), "b": counts(1, 0, 0)}, {"a": counts(0, 1, 1), "b": counts(0, 1, 1)}]
    est = bootstrap(cases, METRICS["f1"], lambda v: v[0] - v[1], resamples=200)
    assert (est.value, est.low, est.high) == (0.0, 0.0, 0.0)


def test_energy_integrates_power_over_time():
    m = summarise([(0.0, 60.0, 1000), (30.0, 60.0, 1200), (60.0, 120.0, 1100)])
    assert m is not None
    assert m.energy_wh == round((30 * 60 + 30 * 90) / 3600, 4)
    assert m.peak_memory_mib == 1200
    assert summarise([(0.0, 1.0, 1)]) is None


def test_chart_is_deterministic_svg_with_every_series():
    groups = [
        Group("bare", [Bar("a", 0.2, 0.1, 0.3), Bar("b", None)]),
        Group("harness", [Bar("a", 0.8), Bar("b", 0.7)]),
    ]
    svg = grouped_bars(groups, "Title", "Sub", percent=True)
    assert svg == grouped_bars(groups, "Title", "Sub", percent=True)
    assert svg.startswith("<svg") and "80%" in svg and "n/a" in svg and ">b<" in svg
