from coliziune.api.ratelimit import RateLimiter


def test_bucket_refills_over_time():
    limiter = RateLimiter(per_minute=2)
    assert [limiter.take("a", now=0), limiter.take("a", now=0)] == [0, 0]
    assert limiter.take("a", now=0) == 30
    assert limiter.take("b", now=0) == 0
    assert limiter.take("a", now=30) == 0
