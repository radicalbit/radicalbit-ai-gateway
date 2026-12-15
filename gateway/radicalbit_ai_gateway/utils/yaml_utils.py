from collections.abc import Iterator
from dataclasses import dataclass
import difflib
from importlib.resources import files
import re
from typing import Any, get_args

from pydantic import BaseModel, ValidationError
from pydantic_core import ErrorDetails
import yaml

from radicalbit_ai_gateway.models.gateway_config import GatewayConfig
from radicalbit_ai_gateway.utils.exceptions import ProjectConfigValidationError
from radicalbit_ai_gateway.utils.secrets import get_secret_provider


def _config_field_names(
    model: type[BaseModel], seen: set[type[BaseModel]] | None = None
) -> set[str]:
    """Field names of `model` and of every model nested in its fields."""
    seen = seen if seen is not None else set()
    if model in seen:
        return set()
    seen.add(model)
    names: set[str] = set(model.model_fields)
    for field in model.model_fields.values():
        for tp in _nested_types(field.annotation):
            if isinstance(tp, type) and issubclass(tp, BaseModel):
                names |= _config_field_names(tp, seen)
    return names


def _nested_types(tp) -> Iterator[Any]:
    yield tp
    for arg in get_args(tp):
        yield from _nested_types(arg)


_KNOWN_CONFIG_FIELDS = sorted(_config_field_names(GatewayConfig))


def _suggest_field(field: str) -> str | None:
    # difflib compares characters in order, so a field with the same words in
    # another order loses to a shorter field sharing the same tail.
    words = sorted(field.split('_'))
    for known in _KNOWN_CONFIG_FIELDS:
        if sorted(known.split('_')) == words:
            return known
    matches = difflib.get_close_matches(field, _KNOWN_CONFIG_FIELDS, n=1, cutoff=0.6)
    return matches[0] if matches else None


def _find_key_line(yaml_str: str, key: str) -> int | None:
    """Best-effort line number of a mapping key in the YAML.

    Returns the line only when the key is unambiguous (a single occurrence),
    to avoid pointing at the wrong place when a name appears more than once.
    """
    matches = list(
        re.finditer(rf'^[ \t]*{re.escape(key)}[ \t]*:', yaml_str, re.MULTILINE)
    )
    if len(matches) == 1:
        return yaml_str[: matches[0].start()].count('\n') + 1
    return None


def _format_validation_error(err: ErrorDetails, yaml_str: str) -> str:
    loc = '.'.join(str(p) for p in err['loc'])
    msg = err['msg']
    if err['type'] == 'extra_forbidden' and err['loc']:
        suggestion = _suggest_field(str(err['loc'][-1]))
        if suggestion:
            msg = f"{msg} (did you mean '{suggestion}'?)"
    string_keys = [p for p in err['loc'] if isinstance(p, str)]
    line = _find_key_line(yaml_str, string_keys[-1]) if string_keys else None
    location = f' (line {line})' if line else ''
    return f"'{loc}'{location}: {msg}"


# [ \t]* rather than \s* before the key, and \S to start the value: with \s*
# on both sides of what follows, a run of newlines after "api_key:" made the
# match time grow with the square of its length (a crafted config could hold
# a worker). Same violations: a value that is only whitespace never was one.
SENSITIVE_FIELD_PATTERN = re.compile(
    r'^[ \t]*(?:api_key|azure_ad_token):\s*(\S.*)$',
    re.MULTILINE,
)
SECRET_REF_PATTERN = re.compile(r'^!secret\s+\S+$')

SECRET_PLACEHOLDER = '__secret_placeholder__'

# Keys under mcp_servers[].headers / mcp_servers[].env / a2a_agents[].headers
# whose values look sensitive and therefore must be !secret references.
_SENSITIVE_KEY_PATTERN = re.compile(
    r'(?i)(authorization|api[-_]?key|token|secret|password|cookie|credential)'
)


def check_no_literal_secrets(yaml_content: str) -> list[str]:
    violations = []
    for match in SENSITIVE_FIELD_PATTERN.finditer(yaml_content):
        value = match.group(1).strip()
        if value and not SECRET_REF_PATTERN.match(value):
            line_no = yaml_content[: match.start()].count('\n') + 1
            violations.append(f'line {line_no}: {match.group(0).strip()}')
    return violations


def check_no_literal_secrets_in_mcp_servers(
    parsed: dict[str, Any], yaml_str: str
) -> list[str]:
    """Reject literal values for sensitive-looking keys under
    ``mcp_servers[].headers`` and ``mcp_servers[].env``.

    ``parsed`` must come from :func:`_parse_yaml_with_secrets`, where every
    ``!secret`` value is already replaced by :data:`SECRET_PLACEHOLDER`.
    """
    return _literal_secrets_in(
        parsed, yaml_str, 'mcp_servers', 'alias', ('headers', 'env')
    )


def check_no_literal_secrets_in_a2a_agents(
    parsed: dict[str, Any], yaml_str: str
) -> list[str]:
    """Reject literal values for sensitive-looking keys under
    ``a2a_agents[].headers``. ``parsed`` as for
    :func:`check_no_literal_secrets_in_mcp_servers`.
    """
    return _literal_secrets_in(parsed, yaml_str, 'a2a_agents', 'agent_id', ('headers',))


def _literal_secrets_in(
    parsed: dict[str, Any],
    yaml_str: str,
    section: str,
    id_key: str,
    block_names: tuple[str, ...],
) -> list[str]:
    violations: list[str] = []
    entries = parsed.get(section) or []
    if not isinstance(entries, list):
        return violations
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        entry_id = entry.get(id_key, '<unknown>')
        for block_name in block_names:
            block = entry.get(block_name) or {}
            if not isinstance(block, dict):
                continue
            for key, value in block.items():
                if not isinstance(key, str):
                    continue
                if not _SENSITIVE_KEY_PATTERN.search(key):
                    continue
                if value == SECRET_PLACEHOLDER:
                    continue
                line = _find_key_line(yaml_str, key)
                loc = f' (line {line})' if line else ''
                violations.append(
                    f'{section}[{entry_id}].{block_name}.{key}{loc}: '
                    'literal value for a sensitive key; use a !secret reference'
                )
    return violations


def _parse_yaml_with_secrets(
    yaml_content: str,
) -> tuple[object, list[tuple[str, int | None]]]:
    """Parse *yaml_content*, replacing ``!secret`` tags with placeholders.

    Returns ``(parsed, secret_refs)`` where *parsed* is whatever the YAML
    holds (not always a mapping) and *secret_refs* is a list of
    ``(key, line_number)`` for every ``!secret`` reference found.
    """
    refs: list[tuple[str, int | None]] = []
    loader = yaml.SafeLoader(yaml_content)

    def secret_constructor(loader, node):
        key = loader.construct_scalar(node)
        line = node.start_mark.line + 1 if node.start_mark else None
        refs.append((key, line))
        return SECRET_PLACEHOLDER

    loader.add_constructor('!secret', secret_constructor)
    try:
        data = loader.get_single_data()
    finally:
        loader.dispose()
    return data, refs


def extract_secret_references(yaml_content: str) -> list[tuple[str, int | None]]:
    """Return ``(key, line_number)`` for every ``!secret KEY`` in *yaml_content*."""
    _, refs = _parse_yaml_with_secrets(yaml_content)
    return refs


def check_secret_references(
    yaml_content: str,
    *,
    _refs: list[tuple[str, int | None]] | None = None,
) -> list[str]:
    """Validate that every ``!secret`` reference points to an existing,
    non-empty key in ``secrets.yaml``.

    Returns a (possibly empty) list of human-readable violation strings.
    """
    refs = _refs if _refs is not None else extract_secret_references(yaml_content)
    if not refs:
        return []

    provider = get_secret_provider()
    violations: list[str] = []
    try:
        for key, line in refs:
            error = provider.validate_secret(key)
            if error:
                loc = f'line {line}: ' if line else ''
                violations.append(f'{loc}!secret {key} - {error}')
    except OSError as e:
        return [f'Cannot read secrets file: {e}']
    return violations


def parse_yaml_with_secret_placeholders(yaml_content: str) -> object:
    data, _ = _parse_yaml_with_secrets(yaml_content)
    return data


def _detail(loc: list[str | int], msg: str, type_: str) -> dict[str, Any]:
    """One entry of ProjectConfigValidationError.details."""
    return {'loc': loc, 'msg': msg, 'type': type_}


def validate_gateway_config(yaml_str: str, *, check_secrets: bool) -> str:
    try:
        parsed, secret_refs = _parse_yaml_with_secrets(yaml_str)
    except yaml.YAMLError as e:
        mark = getattr(e, 'problem_mark', None)
        location = f' (line {mark.line + 1}, column {mark.column + 1})' if mark else ''
        problem = getattr(e, 'problem', None) or str(e)
        message = f'Invalid YAML{location}: {problem}'
        raise ProjectConfigValidationError(
            message, details=[_detail([], message, 'yaml_syntax_error')]
        ) from e
    if check_secrets:
        violations = check_no_literal_secrets(yaml_str)
        if isinstance(parsed, dict):
            violations += check_no_literal_secrets_in_mcp_servers(parsed, yaml_str)
            violations += check_no_literal_secrets_in_a2a_agents(parsed, yaml_str)
        if violations:
            raise ProjectConfigValidationError(
                f'Config contains literal secrets: {violations}. Use !secret references instead.',
                details=[_detail([], v, 'literal_secret') for v in violations],
            )
        secret_violations = check_secret_references(yaml_str, _refs=secret_refs)
        if secret_violations:
            raise ProjectConfigValidationError(
                f'Config references invalid secrets: {"; ".join(secret_violations)}. '
                'Ensure all !secret keys exist and have non-empty values.',
                details=[
                    _detail([], v, 'invalid_secret_reference')
                    for v in secret_violations
                ],
            )
    try:
        GatewayConfig.model_validate(parsed)
    except (ValidationError, KeyError, TypeError) as e:
        if isinstance(e, ValidationError):
            details = '; '.join(
                _format_validation_error(err, yaml_str) for err in e.errors()
            )
            raise ProjectConfigValidationError(
                f'Invalid gateway configuration - {len(e.errors())} error(s): {details}',
                details=[
                    _detail(list(err['loc']), err['msg'], err['type'])
                    for err in e.errors()
                ],
            ) from e
        message = f'Invalid gateway configuration: {e}'
        raise ProjectConfigValidationError(
            message, details=[_detail([], message, 'invalid_config')]
        ) from e
    return yaml_str


@dataclass(frozen=True)
class RouteBudgets:
    """The routes of a configuration that have a budget of their own."""

    budget_limiting: list[str]
    # The subset that routes by budget: their budget can't simply be removed
    budget_routing: list[str]


def find_route_budgets(yaml_str: str) -> RouteBudgets:
    """Name the routes in *yaml_str* that have a budget of their own.

    Assumes *yaml_str* already passed :func:`validate_gateway_config`.
    """
    parsed = parse_yaml_with_secret_placeholders(yaml_str)
    config = GatewayConfig.model_validate(parsed)
    budget_limiting = [
        name
        for name, route in config.routes.items()
        if route.budget_limiting is not None
    ]
    budget_routing = [
        name
        for name in budget_limiting
        if config.uses_budget_routing(config.routes[name])
    ]
    return RouteBudgets(budget_limiting=budget_limiting, budget_routing=budget_routing)


def get_default_config_template() -> str:
    return (
        files('radicalbit_ai_gateway.resources')
        .joinpath('default_config.yaml')
        .read_text()
    )
