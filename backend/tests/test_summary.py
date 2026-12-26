from datetime import UTC, datetime, timedelta

from localops.domain.contracts import SUPPORTING_CONTRACTS
from localops.domain.enums import Decision, Intent, RiskLevel, Theme
from localops.reviews.classify import Analysis
from localops.reviews.summary import summarise
from tests.factories import AS_OF, location, review

NOON = datetime(AS_OF.year, AS_OF.month, AS_OF.day, 6, 30, tzinfo=UTC)  # midday in India


def make(days_ago: list[int], rating=5, theme=Theme.SERVICE, decision=Decision.AUTO_APPROVE, prefix="r"):
    reviews = [
        review(review_id=f"{prefix}{n}-{d}", rating=rating, posted_at=NOON - timedelta(days=d))
        for n, d in enumerate(days_ago)
    ]
    return reviews, {
        r.review_id: Analysis(decision, RiskLevel.LOW, theme, [Intent.PRAISE], "x", "rules") for r in reviews
    }


def summary(*groups):
    reviews = [r for group in groups for r in group[0]]
    analyses = {key: value for group in groups for key, value in group[1].items()}
    return summarise(location(), reviews, analyses, AS_OF)


def test_the_week_is_the_seven_days_before_the_run():
    row = summary(make([0, 1, 7, 8]))
    assert row["reviews_this_week"] == 2
    assert (row["week_start"], row["week_end"]) == (AS_OF - timedelta(days=7), AS_OF - timedelta(days=1))


def test_days_are_counted_in_indian_time():
    late_evening_utc = datetime(2026, 12, 16, 20, tzinfo=UTC)  # already 17 December in India
    row = summarise(location(), [review(posted_at=late_evening_utc)], {}, AS_OF)
    assert row["reviews_this_week"] == 1


def test_trend_compares_two_28_day_windows():
    now, before = [1, 2, 3, 4, 5], [30, 31, 32, 33, 34]
    assert summary(make(now, 5), make(before, 3, prefix="p"))["rating_trend"] == "up"
    assert summary(make(now, 2), make(before, 3, prefix="p"))["rating_trend"] == "down"
    assert summary(make(now, 4), make(before, 4, prefix="p"))["rating_trend"] == "steady"
    # Five reviews are needed on both sides. The averages are still shown.
    for few, many in ((now[:4], before), (now, before[:4])):
        row = summary(make(few, 5), make(many, 3, prefix="p"))
        assert row["rating_trend"] == "not enough reviews"
        assert (row["avg_rating_last_28_days"], row["avg_rating_prior_28_days"]) == (5, 3)


def test_top_themes_leave_out_fakes_and_break_ties_by_name():
    row = summary(
        make([1, 2], theme=Theme.STAFF),
        make([3, 4], theme=Theme.AMBIENCE, prefix="a"),
        make([5], theme=Theme.PRICE, prefix="b"),
        make([6, 7, 8], theme=Theme.SPAM, decision=Decision.FLAG_FAKE, prefix="c"),
    )
    themes = [(row[f"theme_{n}"], row[f"theme_{n}_count"]) for n in (1, 2, 3)]
    assert themes == [("ambience", 2), ("staff", 2), ("price", 1)]
    assert "3 suspected fakes left out of the themes, but still in the rating" in row["summary"]


def test_a_week_with_only_a_fake_says_why_there_are_no_themes():
    row = summary(make([1], rating=1, theme=Theme.SPAM, decision=Decision.FLAG_FAKE))
    assert row["theme_1"] is None
    assert "1 suspected fake left out of the themes" in row["summary"]


def test_a_location_without_reviews_still_gets_a_row():
    row = summarise(location(), [], {}, AS_OF)
    assert row["reviews_this_week"] == 0
    assert row["avg_rating_this_week"] is None
    assert "No reviews" in row["summary"]


def test_columns_match_the_export_contract():
    row = summary(make([1]))
    assert tuple(row) == SUPPORTING_CONTRACTS["weekly_summary.csv"]
