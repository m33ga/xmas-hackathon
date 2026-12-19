from datetime import date

from coliziune.ops.backfill import DEFAULT_LIST, backfill_schedule, load_list


def test_the_list_covers_the_laws_since_the_republication():
    listed = load_list(DEFAULT_LIST)
    assert listed.act == "cp"
    assert len(listed.amendments) == 83
    days = {a.published_on for a in listed.amendments}
    assert min(days) > date(2009, 4, 14) and max(days) < listed.listed_until


def test_one_gazette_step_per_day_then_the_gap_then_rebuild_and_index():
    listed = load_list(DEFAULT_LIST)
    steps = backfill_schedule(listed, gap_until=date(2022, 9, 15)).steps
    days = len({a.published_on for a in listed.amendments})
    assert [s.name for s in steps[days:]] == ["gazette-gap", "corpus", "index"]
    assert steps[0].run == "gazette sync --laws-only --since 2010-02-12 --until 2010-02-12"
    assert steps[days].run == "gazette sync --laws-only --since 2019-01-12 --until 2022-09-15"
    assert steps[-1].needs == ["corpus"]


def test_without_the_gap():
    steps = backfill_schedule(load_list(DEFAULT_LIST), gap=False).steps
    assert "gazette-gap" not in [s.name for s in steps]
