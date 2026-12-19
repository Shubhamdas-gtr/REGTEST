"""Provider registry: map a provider name (``mock``, ``ollama``) to a class.

Dependency direction is one-way on purpose: this module imports the
concrete providers and registers them; provider modules only import
the base class. That avoids circular imports and hidden side effects
(registering a provider by merely importing its module).
"""

from collections.abc import Callable

from promptgress.config import SuiteConfig
from promptgress.providers.anthropic import AnthropicProvider
from promptgress.providers.base import Provider, ProviderError
from promptgress.providers.mock import MockProvider
from promptgress.providers.ollama import OllamaProvider
from promptgress.providers.openai import OpenAIProvider

_PROVIDER_TYPES: dict[str, type[Provider]] = {}


def register_provider(
    name: str,
) -> Callable[[type[Provider]], type[Provider]]:
    """Register a provider class under ``name`` (usable as a decorator).

    Example:
        @register_provider("dummy")
        class DummyProvider(Provider): ...

    Raises:
        ValueError: If ``name`` is blank or already registered.
    """
    if not name.strip():
        raise ValueError("provider name must not be empty")

    def decorator(provider_cls: type[Provider]) -> type[Provider]:
        if name in _PROVIDER_TYPES:
            raise ValueError(f"provider {name!r} is already registered")
        _PROVIDER_TYPES[name] = provider_cls
        return provider_cls

    return decorator


# Built-in providers. Calling the decorator directly (instead of putting
# it on classes in their own modules) keeps registration explicit here.
register_provider("mock")(MockProvider)
register_provider("ollama")(OllamaProvider)
register_provider("openai")(OpenAIProvider)
register_provider("anthropic")(AnthropicProvider)


def available_providers() -> tuple[str, ...]:
    """Return the registered provider names, sorted."""
    return tuple(sorted(_PROVIDER_TYPES))


def get_provider_class(name: str) -> type[Provider]:
    """Return the provider class registered under ``name``.

    Raises:
        ProviderError: If no provider is registered under ``name``.
    """
    try:
        return _PROVIDER_TYPES[name]
    except KeyError:
        raise ProviderError(
            f"Unknown provider {name!r}. "
            f"Available providers: {', '.join(available_providers())}"
        ) from None


def get_provider(suite: SuiteConfig) -> Provider:
    """Build the provider instance described by a suite's config.

    Uses the suite's ``provider`` (``mock/echo`` -> mock + echo model)
    and suite ``params``.
    """
    provider_cls = get_provider_class(suite.provider_name)
    return provider_cls(model=suite.model_name, params=suite.params)
