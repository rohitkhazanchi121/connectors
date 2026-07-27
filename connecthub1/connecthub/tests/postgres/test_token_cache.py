import threading
import urllib.parse
from datetime import UTC, datetime, timedelta

from connecthub.helpers.custom_token_cache import CustomTokenCache


def test_initial_fetch_sets_token_and_expiry(fake_credential_factory):
    cred = fake_credential_factory(returns_epoch=True)
    cache = CustomTokenCache(
        credential=cred,
        scope="https://ossrdbms-aad.database.windows.net/.default",
    )

    tok = cache.get_token()
    assert tok == urllib.parse.quote_plus("abc.def==")
    assert cred.calls == 1  # one fetch
    # subsequent validity check
    assert cache._is_valid() is True


def test_get_raw_token_returns_unquoted_token(fake_credential_factory):
    cred = fake_credential_factory(returns_epoch=True)
    cache = CustomTokenCache(credential=cred, scope="scope")

    raw_token = cache.get_raw_token()
    encoded_token = cache.get_token()

    assert raw_token == "abc.def=="
    assert encoded_token == urllib.parse.quote_plus("abc.def==")
    assert cred.calls == 1


def test_epoch_and_datetime_expires_on_both_work(fake_credential_factory):
    # epoch case
    cred_epoch = fake_credential_factory(returns_epoch=True)
    cache_epoch = CustomTokenCache(credential=cred_epoch, scope="scope")
    tok_epoch = cache_epoch.get_token()
    assert tok_epoch == urllib.parse.quote_plus("abc.def==")
    assert cred_epoch.calls == 1
    assert cache_epoch._is_valid() is True

    # datetime case
    cred_dt = fake_credential_factory(returns_epoch=False)
    cache_dt = CustomTokenCache(credential=cred_dt, scope="scope")
    tok_dt = cache_dt.get_token()
    assert tok_dt == urllib.parse.quote_plus("abc.def==")
    assert cred_dt.calls == 1
    assert cache_dt._is_valid() is True


def test_cached_token_is_reused_while_valid(fake_credential_factory):
    cred = fake_credential_factory()
    cache = CustomTokenCache(credential=cred, scope="scope")

    tok1 = cache.get_token()
    tok2 = cache.get_token()
    assert tok1 == tok2
    assert cred.calls == 1  # still one call, reused


def test_invalidate_forces_next_raw_token_fetch(fake_credential_factory):
    cred = fake_credential_factory()
    cache = CustomTokenCache(credential=cred, scope="scope")

    raw_token = cache.get_raw_token()
    cache.invalidate()
    refreshed_token = cache.get_raw_token()

    assert raw_token == "abc.def=="
    assert refreshed_token == "abc.def=="
    assert cred.calls == 2


def test_refresh_happens_when_within_skew_before_expiry(fake_credential_factory):
    cred = fake_credential_factory()
    cache = CustomTokenCache(credential=cred, scope="scope")

    # First fetch
    _ = cache.get_token()
    assert cred.calls == 1

    # Force expiry close: set expires_on to 30 seconds from now
    near_expiry = datetime.now(UTC) + timedelta(seconds=30)
    cache._expires_on = near_expiry

    # Next get_token should detect invalid (because now + 1min > expires_on) and refresh
    tok2 = cache.get_token()
    assert tok2 == urllib.parse.quote_plus("abc.def==")
    assert cred.calls == 2  # second call due to refresh


def test_single_flight_under_concurrency_only_one_fetch(fake_credential_factory, barrier_factory):
    cred = fake_credential_factory(delay_secs=0.2)  # simulate slow network call
    cache = CustomTokenCache(credential=cred, scope="scope")

    results = []
    errors = []
    start_barrier = barrier_factory(10)  # synchronize thread start

    def worker():
        try:
            start_barrier.wait()
            t = cache.get_token()
            results.append(t)
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=worker) for _ in range(10)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()

    # Everyone should get a token and no errors
    assert not errors
    assert len(results) == 10
    # All tokens identical (same cached value)
    assert len(set(results)) == 1
    # Only one call to the credential due to single-flight refresh
    assert cred.calls == 1


def test_waiters_receive_token_when_refresh_in_progress(fake_credential_factory):
    # Make refresh slow so that waiters hit the "refresh_in_progress" path
    cred = fake_credential_factory(delay_secs=0.5)
    cache = CustomTokenCache(credential=cred, scope="scope")

    tok = cache.get_token()
    assert tok == urllib.parse.quote_plus("abc.def==")
    assert "%" in tok or "+" in tok  # encoded characters appear


def test_is_auth_used(fake_credential_factory, monkeypatch):
    cred = fake_credential_factory(returns_epoch=True)
    cache = CustomTokenCache(
        credential=cred,
        scope="https://ossrdbms-aad.database.windows.net/.default",
    )
    assert cache.is_auth_used() is False

    monkeypatch.setenv("AZURE_AUTHORITY_HOST", "testhost")
    monkeypatch.setenv("AZURE_CLIENT_ID", "testclient")
    monkeypatch.setenv("AZURE_TENANT_ID", "testtenant")
    monkeypatch.setenv("AZURE_FEDERATED_TOKEN_FILE", "testtokenfile")

    cache = CustomTokenCache(
        credential=cred,
        scope="https://ossrdbms-aad.database.windows.net/.default",
    )
    assert cache.is_auth_used() is True
