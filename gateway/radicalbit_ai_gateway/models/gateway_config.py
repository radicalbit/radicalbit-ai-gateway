from collections import Counter
from decimal import Decimal
from typing import Any, NamedTuple

from radicalbit_ai_gateway.models.model import Model

try:
    from typing import Self
except ImportError:
    from typing_extensions import Self

from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

from radicalbit_ai_gateway.models.a2a_agent import A2aAgent
from radicalbit_ai_gateway.models.caching import CacheConfig, SemanticCaching
from radicalbit_ai_gateway.models.fallback import FallbackModelType
from radicalbit_ai_gateway.models.gateway_route_config import GatewayRouteConfig
from radicalbit_ai_gateway.models.guardrails import (
    DecisionJudgeGuardrail,
    Guardrail,
    GuardrailType,
    GuardrailWhereType,
    JudgeGuardrail,
)
from radicalbit_ai_gateway.models.mcp_server import AnyMcpServer
from radicalbit_ai_gateway.models.routing import (
    AnyRoutingConfig,
    BudgetRoutingConfig,
    DecisionRoutingConfig,
    LLMRoutingConfig,
    SemanticRoutingConfig,
)
from radicalbit_ai_gateway.utils.config_hooks import (
    build_route_plugins_model,
    get_known_plugin_keys,
    get_plugins_validators,
)

DECISION_MODEL_PROVIDER = 'typesafe'


class RouteModelIds(NamedTuple):
    """The model ids a route uses, per category."""

    chat: list[str]
    embedding: list[str]
    transcription: list[str]
    decision: list[str]


def get_model_from_model_id(
    models_by_id: dict[str, Model],
    route_name: str,
    model_id: str,
) -> Model:
    model = models_by_id.get(model_id)
    if model:
        return model

    raise ValueError(f'Model {model_id} not found for route {route_name}')


def _check_unique_ids(ids: list[str], label: str, scope: str = '') -> None:
    """Raise ValueError if `ids` contains duplicates."""
    if len(ids) != len(set(ids)):
        raise ValueError(f'{scope}All {label} must have unique model_id.')


def _check_disjoint_ids(groups: list[tuple[str, list[str]]], scope: str = '') -> None:
    """Raise ValueError if any two (label, ids) groups share a model_id."""
    for i, (label_a, ids_a) in enumerate(groups):
        for label_b, ids_b in groups[i + 1 :]:
            if set(ids_a) & set(ids_b):
                raise ValueError(
                    f'{scope}{label_a} and {label_b} must have globally unique model_id.'
                )


def _check_missing_references(
    ids: list[str], defined: set[str], label: str, scope: str = ''
) -> None:
    """Raise ValueError if any of `ids` isn't in the top-level `defined` set."""
    missing = sorted(mid for mid in ids if mid not in defined)
    if missing:
        raise ValueError(
            f'{scope}{label} not declared in top-level {label}: {", ".join(missing)}'
        )


class GatewayConfig(BaseModel):
    model_config = ConfigDict(extra='forbid')

    routes: dict[str, GatewayRouteConfig] = {}
    chat_models: list[Model] | None = None
    embedding_models: list[Model] | None = None
    transcription_models: list[Model] | None = None
    decision_models: list[Model] | None = None
    cache: CacheConfig | None = None
    guardrails: list[Guardrail] | None = None
    routing: list[AnyRoutingConfig] | None = None
    mcp_servers: list[AnyMcpServer] | None = None
    a2a_agents: list[A2aAgent] | None = None

    @property
    def chat_models_by_id(self) -> dict[str, Model]:
        return {m.model_id: m for m in (self.chat_models or [])}

    @property
    def embedding_models_by_id(self) -> dict[str, Model]:
        return {m.model_id: m for m in (self.embedding_models or [])}

    @property
    def transcription_models_by_id(self) -> dict[str, Model]:
        return {m.model_id: m for m in (self.transcription_models or [])}

    @property
    def decision_models_by_id(self) -> dict[str, Model]:
        return {m.model_id: m for m in (self.decision_models or [])}

    @property
    def routing_by_name(self) -> dict[str, AnyRoutingConfig]:
        return {r.name: r for r in (self.routing or [])}

    @property
    def mcp_servers_by_alias(self) -> dict[str, AnyMcpServer]:
        return {s.alias: s for s in (self.mcp_servers or [])}

    def get_route_mcp_servers(self, route_name: str) -> list[AnyMcpServer]:
        """Resolve a route's MCP server aliases to their top-level definitions."""
        route = self.routes.get(route_name)
        if route is None or not route.mcp_servers:
            return []
        servers_by_alias = self.mcp_servers_by_alias
        return [servers_by_alias[alias] for alias in route.mcp_servers]

    @property
    def a2a_agents_by_id(self) -> dict[str, A2aAgent]:
        return {a.agent_id: a for a in (self.a2a_agents or [])}

    def get_route_a2a_agents(self, route_name: str) -> list[A2aAgent]:
        """Resolve a route's A2A agent ids to their top-level definitions."""
        route = self.routes.get(route_name)
        if route is None or not route.a2a_agents:
            return []
        agents_by_id = self.a2a_agents_by_id
        return [agents_by_id[agent_id] for agent_id in route.a2a_agents]

    @property
    def is_semantic_caching_enable(self) -> bool:
        return any(
            route.caching is not None and route.caching.type == 'semantic'
            for route in self.routes.values()
        )

    def has_judge_guardrail(self, route_config: GatewayRouteConfig) -> bool:
        """Check if the route has any guardrails with type JUDGE."""
        if not self.guardrails or not route_config.guardrails:
            return False
        guardrail_names = set(route_config.guardrails)
        return any(
            g.name in guardrail_names and g.type == GuardrailType.JUDGE
            for g in self.guardrails
        )

    def route_model_ids(self, route_config: GatewayRouteConfig) -> RouteModelIds:
        """Every model a route uses, per category, in order, without repeats.

        Besides its own model lists, a route uses the models its guardrails
        and its routing call: LLM judge and LLM routing (chat), semantic
        routing (embedding), decision judge and decision routing (decision).
        Their fallback models count too. Route fallbacks and the semantic
        cache's embedding model must already be on the route's own lists.
        """
        chat: list[str | None] = list(route_config.chat_models or [])
        embedding: list[str | None] = list(route_config.embedding_models or [])
        decision: list[str | None] = list(route_config.decision_models or [])

        guardrails_by_name = {g.name: g for g in self.guardrails or []}
        for name in route_config.guardrails or []:
            guardrail = guardrails_by_name.get(name)
            if isinstance(guardrail, JudgeGuardrail):
                params = guardrail.parameters
                chat += [params.model_id, params.fallback_model_id]
            elif isinstance(guardrail, DecisionJudgeGuardrail):
                params = guardrail.parameters
                decision += [params.model_id, params.fallback_model_id]

        routing = (
            self.routing_by_name.get(route_config.routing)
            if route_config.routing
            else None
        )
        if isinstance(routing, LLMRoutingConfig):
            chat += [routing.router_model_id, routing.fallback_model_id]
        elif isinstance(routing, SemanticRoutingConfig):
            embedding.append(routing.embedding_model_id)
        elif isinstance(routing, DecisionRoutingConfig):
            decision += [routing.decision_model_id, routing.fallback_model_id]

        def unique(ids: list[str | None]) -> list[str]:
            return list(dict.fromkeys(i for i in ids if i is not None))

        return RouteModelIds(
            chat=unique(chat),
            embedding=unique(embedding),
            transcription=unique(list(route_config.transcription_models or [])),
            decision=unique(decision),
        )

    def get_route_feature_flags(
        self, route_config: GatewayRouteConfig
    ) -> tuple[bool, bool, bool, bool, bool, bool]:
        """Detect route feature flags based on configuration.

        Returns:
            Tuple of (has_chat_models, has_judges, has_embedding_models,
            has_semantic_cache, has_transcription_models, has_decision_models)

        """
        model_ids = self.route_model_ids(route_config)
        has_chat_models = bool(route_config.chat_models)
        has_judges = self.has_judge_guardrail(route_config)
        # Semantic routing bills embedding cost too, not only served models.
        has_embedding_models = bool(model_ids.embedding)
        has_semantic_cache = isinstance(route_config.caching, SemanticCaching)
        has_transcription_models = bool(route_config.transcription_models)
        # Judges and routing bill decision cost too, not only served models.
        has_decision_models = bool(model_ids.decision)
        return (
            has_chat_models,
            has_judges,
            has_embedding_models,
            has_semantic_cache,
            has_transcription_models,
            has_decision_models,
        )

    @model_validator(mode='before')
    @classmethod
    def inject_route_name(cls, data: Any) -> Any:
        """Inject route name in GatewayRouteConfig from dict of gateway config"""
        if isinstance(data, dict):
            for key in data.get('routes', {}):
                if isinstance(data['routes'][key], dict):
                    data['routes'][key]['route_name'] = key
        return data

    @model_validator(mode='after')
    def validate_models_and_routes(self) -> Self:
        chat_ids = [m.model_id for m in (self.chat_models or [])]
        emb_ids = [m.model_id for m in (self.embedding_models or [])]
        transcription_ids = [m.model_id for m in (self.transcription_models or [])]
        decision_ids = [m.model_id for m in (self.decision_models or [])]

        _check_unique_ids(chat_ids, 'chat_models')
        _check_unique_ids(emb_ids, 'embedding_models')
        _check_unique_ids(transcription_ids, 'transcription_models')
        _check_unique_ids(decision_ids, 'decision_models')
        _check_disjoint_ids(
            [
                ('chat_models', chat_ids),
                ('embedding_models', emb_ids),
                ('transcription_models', transcription_ids),
                ('decision_models', decision_ids),
            ]
        )

        chat_defined = set(self.chat_models_by_id.keys())
        emb_defined = set(self.embedding_models_by_id.keys())
        transcription_defined = set(self.transcription_models_by_id.keys())
        decision_defined = set(self.decision_models_by_id.keys())

        # Route-level reference validation
        for route_name, route in self.routes.items():
            route_chat_ids = list(route.chat_models or [])
            route_emb_ids = list(route.embedding_models or [])
            route_transcription_ids = list(route.transcription_models or [])
            route_decision_ids = list(route.decision_models or [])
            scope = f'Route {route_name}: '

            if not (
                route_chat_ids
                or route_emb_ids
                or route_transcription_ids
                or route_decision_ids
                or route.a2a_agents
            ):
                raise ValueError(
                    f'{scope}must reference at least one of chat_models, '
                    'embedding_models, transcription_models, decision_models, '
                    'or a2a_agents.'
                )

            _check_unique_ids(route_chat_ids, 'chat_models', scope)
            _check_unique_ids(route_emb_ids, 'embedding_models', scope)
            _check_unique_ids(route_transcription_ids, 'transcription_models', scope)
            _check_unique_ids(route_decision_ids, 'decision_models', scope)
            _check_disjoint_ids(
                [
                    ('chat_models', route_chat_ids),
                    ('embedding_models', route_emb_ids),
                    ('transcription_models', route_transcription_ids),
                    ('decision_models', route_decision_ids),
                ],
                scope,
            )
            _check_missing_references(
                route_chat_ids, chat_defined, 'chat_models', scope
            )
            _check_missing_references(
                route_emb_ids, emb_defined, 'embedding_models', scope
            )
            _check_missing_references(
                route_transcription_ids,
                transcription_defined,
                'transcription_models',
                scope,
            )
            _check_missing_references(
                route_decision_ids, decision_defined, 'decision_models', scope
            )

            # Fallback validation
            if route.fallback:
                for fb in route.fallback:
                    if fb.type == FallbackModelType.CHAT:
                        valid_ids = set(route_chat_ids)
                        label = 'chat'
                    elif fb.type == FallbackModelType.EMBEDDING:
                        valid_ids = set(route_emb_ids)
                        label = 'embedding'
                    elif fb.type == FallbackModelType.TRANSCRIPTION:
                        valid_ids = set(route_transcription_ids)
                        label = 'transcription'
                    elif fb.type == FallbackModelType.DECISION:
                        valid_ids = set(route_decision_ids)
                        label = 'decision'
                    else:
                        raise ValueError(
                            f'Route {route_name}: Unknown fallback type {fb.type.value}'
                        )

                    if fb.target not in valid_ids:
                        raise ValueError(
                            f'Route {route_name}: Target model {fb.target} in fallback must be present in the {label} models.'
                        )
                    if not set(fb.fallbacks).issubset(valid_ids):
                        raise ValueError(
                            f'Route {route_name}: All fallback models for target {fb.target} must be present in the {label} models.'
                        )

            decision_only = route_decision_ids and not (
                route_chat_ids or route_emb_ids or route_transcription_ids
            )

            # Semantic caching validation
            if isinstance(route.caching, SemanticCaching):
                if decision_only:
                    raise ValueError(
                        f'Route {route_name}: semantic caching is not allowed on a '
                        'route with only decision models. Decision requests are '
                        'never served from a semantic cache. Use exact caching.'
                    )
                if not route_emb_ids:
                    raise ValueError(
                        f'Route {route_name}: Semantic caching requires at least one embedding model to be referenced.'
                    )
                if route.caching.embedding_model_id not in set(route_emb_ids):
                    raise ValueError(
                        f'Route {route_name}: Embedding model {route.caching.embedding_model_id} is not referenced in route embedding_models'
                    )
                if route.caching.embedding_model_id not in emb_defined:
                    raise ValueError(
                        f'Route {route_name}: Embedding model {route.caching.embedding_model_id} is not defined in top-level embedding_models.'
                    )

            # Limiting-type/model-type compatibility validation
            if route.token_limiting is not None and not (
                route_chat_ids or route_emb_ids or route_decision_ids
            ):
                raise ValueError(
                    f'Route {route_name}: token_limiting requires at least one '
                    'chat, embedding or decision model to be referenced.'
                )
            if (
                decision_only
                and route.token_limiting is not None
                and route.token_limiting.output is not None
            ):
                raise ValueError(
                    f'Route {route_name}: token_limiting.output is not allowed on '
                    'a route with only decision models. Decision models produce no '
                    'output tokens. The limit would never be reached.'
                )
            if route.duration_limiting is not None and not route_transcription_ids:
                raise ValueError(
                    f'Route {route_name}: duration_limiting requires at least one '
                    'transcription model to be referenced.'
                )

        return self

    @model_validator(mode='after')
    def validate_decision_models(self) -> Self:
        """Decision models are Typesafe models, billed on input tokens only."""
        for model in self.decision_models or []:
            provider = model.model.split('/', 1)[0]
            if provider != DECISION_MODEL_PROVIDER:
                raise ValueError(
                    f"decision model '{model.model_id}': provider '{provider}' is "
                    f"not supported, use '{DECISION_MODEL_PROVIDER}/<model>'."
                )
            # Typesafe bills input only, so any configured output price is ignored.
            model.output_cost_per_million_tokens = Decimal()
        return self

    @model_validator(mode='after')
    def validate_cache_if_configured(self) -> Self:
        """Validate if cache is configured if enabled in routes"""
        if not self.cache:
            for route in self.routes.values():
                if route.caching and route.caching.enabled:
                    raise ValueError(
                        'Configure cache of the gateway if caching for a route is enabled'
                    )
        return self

    @model_validator(mode='after')
    def validate_guardrail_names_unique(self) -> Self:
        """Ensure global guardrail names are unique (case-insensitive, trimmed)"""
        if not self.guardrails:
            return self

        norm = lambda s: s.strip().casefold()
        normalized = [norm(g.name) for g in self.guardrails]
        counts = Counter(normalized)
        dups_norm = {n for n, c in counts.items() if c > 1}

        if dups_norm:
            # Show original names that collide after normalization
            dup_originals = sorted(
                {g.name.strip() for g in self.guardrails if norm(g.name) in dups_norm}
            )
            raise ValueError(
                f'Guardrail names must be unique. Duplicates found: {", ".join(dup_originals)}'
            )
        return self

    @model_validator(mode='after')
    def validate_route_guardrails(self) -> Self:
        """Post-resolution:
        - no duplicates within a single route (explicit, redundant check)
        - consistency with global guardrails (should be guaranteed by the 'before' validator; here we assert defensively)
        - no output guardrail on a route without chat models (it would never run)
        """
        if not self.routes:
            return self

        def norm(s: str) -> str:
            return s.strip().casefold()

        global_names = {g.name for g in (self.guardrails or [])}

        for r_name, route in self.routes.items():
            names = route.guardrails or []
            counts = Counter(norm(n) for n in names)
            dups = [n for n, c in counts.items() if c > 1]
            if dups:
                dup_originals = sorted({n for n in names if norm(n) in set(dups)})
                raise ValueError(
                    f"Route '{r_name}': duplicate guardrails: {', '.join(dup_originals)}"
                )

            # Guardrails are looked up by exact name at runtime.
            unknown = [n for n in names if n not in global_names]
            if unknown:
                raise ValueError(
                    f"Route '{r_name}': guardrails not declared in top-level config "
                    f'(names are case-sensitive): {", ".join(sorted(unknown))}'
                )

            # Only chat requests have an output phase. An io guardrail still runs on input.
            if not route.chat_models:
                for g in self.guardrails or []:
                    if g.name in names and g.where == GuardrailWhereType.OUTPUT:
                        raise ValueError(
                            f"Route '{r_name}': guardrail '{g.name}' has where: "
                            'output, but the route has no chat_models. The '
                            'guardrail would never run.'
                        )

        return self

    @model_validator(mode='after')
    def validate_judge_models(self) -> Self:
        """Judges call models by id, so each id must be a top-level model."""
        for guardrail in self.guardrails or []:
            if isinstance(guardrail, JudgeGuardrail):
                params = guardrail.parameters
                for model_id in (params.model_id, params.fallback_model_id):
                    if model_id is not None and model_id not in self.chat_models_by_id:
                        raise ValueError(
                            f"Guardrail '{guardrail.name}': judge model '{model_id}' "
                            'not declared in top-level chat_models.'
                        )
            elif isinstance(guardrail, DecisionJudgeGuardrail):
                params = guardrail.parameters
                # Any decision model of the project, not only those on the route.
                for label, model_id in (
                    ('model', params.model_id),
                    ('fallback model', params.fallback_model_id),
                ):
                    if (
                        model_id is not None
                        and model_id not in self.decision_models_by_id
                    ):
                        raise ValueError(
                            f"Guardrail '{guardrail.name}': decision judge {label} "
                            f"'{model_id}' not declared in top-level decision_models."
                        )
                if params.fallback_model_id == params.model_id:
                    raise ValueError(
                        f"Guardrail '{guardrail.name}': decision judge fallback model "
                        f"'{params.fallback_model_id}' must differ from its model."
                    )
        return self

    def uses_budget_routing(self, route: GatewayRouteConfig) -> bool:
        """Whether *route* picks its model by how much of its budget is used."""
        routing_config = self.routing_by_name.get(route.routing)
        return isinstance(routing_config, BudgetRoutingConfig)

    @model_validator(mode='after')
    def validate_routing(self) -> Self:
        """Validate routing configurations and their references."""
        if not self.routing:
            return self

        # Routing names must be unique
        names = [r.name for r in self.routing]
        if len(names) != len(set(names)):
            raise ValueError('All routing configs must have unique names.')

        routing_by_name = self.routing_by_name

        # Checked for every routing, used or not, as decision judges are.
        for routing_config in self.routing:
            if isinstance(routing_config, DecisionRoutingConfig):
                self._validate_decision_routing_models(routing_config)
            elif isinstance(routing_config, SemanticRoutingConfig):
                self._validate_semantic_routing_models(routing_config)
            elif isinstance(routing_config, LLMRoutingConfig):
                self._validate_llm_routing_models(routing_config)

        for route_name, route in self.routes.items():
            if not route.routing:
                continue

            if route.routing not in routing_by_name:
                raise ValueError(
                    f"Route '{route_name}': routing '{route.routing}' not declared in top-level routing configs."
                )

            routing_config = routing_by_name[route.routing]
            route_model_ids = set(route.chat_models or [])

            # Routing sends chat requests: never to a decision model.
            referenced_ids = [routing_config.default_model_id] + [
                entry.model_id for entry in routing_config.output_mapping
            ]
            for model_id in referenced_ids:
                if model_id in self.decision_models_by_id:
                    raise ValueError(
                        f"Route '{route_name}': routing cannot reference decision "
                        f"model '{model_id}'. Routing supports chat models only."
                    )

            # default_model_id must be in route's chat_models
            if routing_config.default_model_id not in route_model_ids:
                raise ValueError(
                    f"Route '{route_name}': routing default_model_id '{routing_config.default_model_id}' "
                    f'not in route chat_models.'
                )

            # output_mapping model_ids must reference route chat_models
            for entry in routing_config.output_mapping:
                if entry.model_id not in route_model_ids:
                    raise ValueError(
                        f"Route '{route_name}': routing, "
                        f"model_id '{entry.model_id}' not in route chat_models."
                    )

            # budget routing requires budget_limiting to be configured on the route
            if self.uses_budget_routing(route) and route.budget_limiting is None:
                raise ValueError(
                    f"Route '{route_name}': budget routing requires budget_limiting to be configured."
                )

        return self

    def _validate_decision_routing_models(
        self, routing_config: DecisionRoutingConfig
    ) -> None:
        """Any decision model of the project can answer, not only those on the route."""
        for label, model_id in (
            ('decision model', routing_config.decision_model_id),
            ('fallback model', routing_config.fallback_model_id),
        ):
            if model_id is not None and model_id not in self.decision_models_by_id:
                raise ValueError(
                    f"Decision routing '{routing_config.name}': {label} "
                    f"'{model_id}' not declared in top-level decision_models."
                )

    def _validate_semantic_routing_models(
        self, routing_config: SemanticRoutingConfig
    ) -> None:
        """Any embedding model of the project can embed, not only those on the route."""
        model_id = routing_config.embedding_model_id
        if model_id not in self.embedding_models_by_id:
            raise ValueError(
                f"Semantic routing '{routing_config.name}': embedding model "
                f"'{model_id}' not declared in top-level embedding_models."
            )

    def _validate_llm_routing_models(self, routing_config: LLMRoutingConfig) -> None:
        """Any chat model of the project can route, not only those on the route."""
        for label, model_id in (
            ('router model', routing_config.router_model_id),
            ('fallback model', routing_config.fallback_model_id),
        ):
            if model_id is not None and model_id not in self.chat_models_by_id:
                raise ValueError(
                    f"LLM routing '{routing_config.name}': {label} "
                    f"'{model_id}' not declared in top-level chat_models."
                )

    @model_validator(mode='after')
    def validate_mcp_servers(self) -> Self:
        """Validate top-level MCP server definitions and route references."""
        aliases = [s.alias for s in (self.mcp_servers or [])]
        lowered = [a.lower() for a in aliases]
        if len(lowered) != len(set(lowered)):
            dup_lower = {a for a in lowered if lowered.count(a) > 1}
            duplicates = sorted({a for a in aliases if a.lower() in dup_lower})
            raise ValueError(
                'All mcp_servers must have unique aliases (case-insensitively). '
                f'Duplicates found: {", ".join(duplicates)}'
            )

        defined = set(aliases)
        for route_name, route in self.routes.items():
            route_aliases = route.mcp_servers or []
            if len(route_aliases) != len(set(route_aliases)):
                dups = sorted({a for a in route_aliases if route_aliases.count(a) > 1})
                raise ValueError(
                    f"Route '{route_name}': duplicate mcp_servers: {', '.join(dups)}"
                )
            missing = sorted([a for a in route_aliases if a not in defined])
            if missing:
                raise ValueError(
                    f"Route '{route_name}': mcp_servers not declared in top-level mcp_servers: {', '.join(missing)}"
                )
        return self

    @model_validator(mode='after')
    def validate_a2a_agents(self) -> Self:
        """Validate top-level A2A agent definitions and route references."""
        agent_ids = [a.agent_id for a in (self.a2a_agents or [])]
        lowered = [a.lower() for a in agent_ids]
        if len(lowered) != len(set(lowered)):
            dup_lower = {a for a in lowered if lowered.count(a) > 1}
            duplicates = sorted({a for a in agent_ids if a.lower() in dup_lower})
            raise ValueError(
                'All a2a_agents must have unique agent_id (case-insensitively). '
                f'Duplicates found: {", ".join(duplicates)}'
            )

        defined = set(agent_ids)
        for route_name, route in self.routes.items():
            route_agent_ids = route.a2a_agents or []
            if len(route_agent_ids) != len(set(route_agent_ids)):
                dups = sorted(
                    {a for a in route_agent_ids if route_agent_ids.count(a) > 1}
                )
                raise ValueError(
                    f"Route '{route_name}': duplicate a2a_agents: {', '.join(dups)}"
                )
            missing = sorted([a for a in route_agent_ids if a not in defined])
            if missing:
                raise ValueError(
                    f"Route '{route_name}': a2a_agents not declared in top-level a2a_agents: {', '.join(missing)}"
                )
        return self

    @model_validator(mode='after')
    def validate_route_plugins(self) -> Self:
        """Validate each route's ``plugins`` against the registered plugins.

        ``plugins`` is typed ``dict`` in the route model because its allowed
        keys are only known once plugins register. Here, at config-load time, we
        build a model whose fields are exactly the keys plugins claimed
        (``extra='forbid'``) so a ``plugins`` key no plugin claims — a typo'd
        or stale plugin name — is rejected instead of being silently ignored.
        Each plugin's per-slice validator (registered via
        ``register_plugin_config_validator``) then validates its slice's
        contents. Validation runs once here rather than on every
        ``GatewayRouteConfig`` construction.
        """
        validators = get_plugins_validators()
        if not validators:
            return self
        known_keys = get_known_plugin_keys()
        # Gate unknown keys only when some plugin declared one. With only raw,
        # whole-``plugins`` validators (no declared key) there is nothing to
        # gate against, so those keep validating the dict themselves.
        plugins_model = build_route_plugins_model(known_keys) if known_keys else None
        for route_name, route in self.routes.items():
            if not route.plugins:
                continue
            if plugins_model is not None:
                try:
                    plugins_model.model_validate(route.plugins)
                except ValidationError as exc:
                    unknown = sorted(str(e['loc'][0]) for e in exc.errors())
                    raise ValueError(
                        f"Route '{route_name}': unknown 'plugins' key(s) "
                        f'{unknown}; valid keys: {sorted(known_keys)}'
                    ) from exc
            for validate in validators:
                validate(route.plugins)
        return self
