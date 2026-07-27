import asyncio

import pytest

from connecthub.helpers.azure_token_provider import AsyncAzureTokenProvider
from connecthub.helpers.custom_token_cache import CustomTokenCache


@pytest.mark.asyncio
async def test_get_token_returns_raw_azure_token(fake_credential_factory):
    cred = fake_credential_factory(token_str="raw-token")
    provider = AsyncAzureTokenProvider(credential=cred, scope="scope")

    token = await provider.get_token()

    assert token == "raw-token"
    assert cred.calls == 1


@pytest.mark.asyncio
async def test_get_auth_headers_returns_bearer_header(fake_credential_factory):
    cred = fake_credential_factory(token_str="raw-token")
    provider = AsyncAzureTokenProvider(credential=cred, scope="scope")

    headers = await provider.get_auth_headers()

    assert headers == {"Authorization": "Bearer raw-token"}
    assert cred.calls == 1


@pytest.mark.asyncio
async def test_invalidate_forces_next_provider_fetch(fake_credential_factory):
    cred = fake_credential_factory(token_str="raw-token")
    provider = AsyncAzureTokenProvider(credential=cred, scope="scope")

    assert await provider.get_token() == "raw-token"
    provider.invalidate()
    assert await provider.get_token() == "raw-token"

    assert cred.calls == 2


@pytest.mark.asyncio
async def test_concurrent_get_token_calls_share_one_refresh(fake_credential_factory):
    cred = fake_credential_factory(delay_secs=0.2, token_str="shared-token")
    provider = AsyncAzureTokenProvider(credential=cred, scope="scope")

    tokens = await asyncio.gather(*(provider.get_token() for _ in range(10)))

    assert tokens == ["shared-token"] * 10
    assert cred.calls == 1


@pytest.mark.asyncio
async def test_provider_instances_are_isolated(fake_credential_factory):
    cred_one = fake_credential_factory(token_str="token-one")
    cred_two = fake_credential_factory(token_str="token-two")
    provider_one = AsyncAzureTokenProvider(credential=cred_one, scope="scope")
    provider_two = AsyncAzureTokenProvider(credential=cred_two, scope="scope")

    assert await provider_one.get_token() == "token-one"
    assert await provider_two.get_token() == "token-two"

    provider_one.invalidate()

    assert await provider_one.get_token() == "token-one"
    assert await provider_two.get_token() == "token-two"
    assert cred_one.calls == 2
    assert cred_two.calls == 1


@pytest.mark.asyncio
async def test_provider_uses_supplied_token_cache(fake_credential_factory):
    cred = fake_credential_factory(token_str="cache-token")
    cache = CustomTokenCache(credential=cred, scope="scope")
    provider = AsyncAzureTokenProvider(
        credential=fake_credential_factory(token_str="ignored"),
        scope="ignored",
        token_cache=cache,
    )

    assert await provider.get_token() == "cache-token"
    assert cred.calls == 1
