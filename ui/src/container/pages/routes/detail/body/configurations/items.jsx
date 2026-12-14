import IconBadge from '@Components/icon-badge';
import Lucide from '@Components/lucide';
import InfoPopover from '@Components/info-popover';
import { useGetRouteByNameWithRange } from '@Src/store/state/routes/vertical-hooks';
import { Json } from '@radicalbit/radicalbit-design-system';
import isEmpty from 'lodash/isEmpty';
import {
  Bot, CircleCheck, CornerDownRight, Hourglass, Network, Plug, Route, Shield, TableColumnsSplit, Timer,
} from 'lucide-react';
import { useParams } from 'react-router-dom';
import { routeA2aAgentAliases } from '../../../helpers';

// *** Models ***
export function useGetModelItem() {
  const { name } = useParams();

  const { data } = useGetRouteByNameWithRange(name);
  const chatModels = data?.configuration?.chatModels;
  const embeddingModels = data?.configuration?.embeddingModels;
  const transcriptionModels = data?.configuration?.transcriptionModels;
  const decisionModels = data?.configuration?.decisionModels;

  if (isEmpty(chatModels) && isEmpty(embeddingModels) && isEmpty(transcriptionModels) && isEmpty(decisionModels)) {
    return {
      collapsible: 'disabled',
      showArrow: false,
      label: (
        <InfoPopover content="Configure this section into your configuration file" placement="top">
          <div className="flex justify-start items-center gap-4">
            <IconBadge aria-label="Models" type="text"><Lucide icon={Bot} /></IconBadge>

            <div>Models</div>
          </div>
        </InfoPopover>
      ),
    };
  }

  return {
    label: (
      <div className="flex justify-start items-center gap-4">
        <IconBadge aria-label="Models" type="text"><Lucide icon={Bot} /></IconBadge>

        <div>Models</div>
      </div>
    ),
  };
}

export function Models() {
  const { name } = useParams();

  const { data } = useGetRouteByNameWithRange(name);
  const chatModels = data?.configuration?.chatModels || [];
  const embeddingModels = data?.configuration?.embeddingModels || [];
  const transcriptionModels = data?.configuration?.transcriptionModels || [];
  const decisionModels = data?.configuration?.decisionModels || [];

  const models = {
    chatModels, embeddingModels, transcriptionModels, decisionModels,
  };

  return <Json data={models} />;
}

// *** Fallback ***
export function useGetFallbackItem() {
  const { name } = useParams();

  const { data } = useGetRouteByNameWithRange(name);
  const fallback = data?.configuration?.fallback;

  if (isEmpty(fallback)) {
    return {
      collapsible: 'disabled',
      showArrow: false,
      label: (
        <InfoPopover content="Configure this section into your configuration file" placement="top">
          <div className="flex justify-start items-center gap-4">
            <IconBadge aria-label="Fallback" disabled type="secondary-light"><Lucide icon={CornerDownRight} /></IconBadge>

            <div>Fallback</div>
          </div>
        </InfoPopover>
      ),
    };
  }

  const value = data?.metrics?.fallbacks?.value;

  const type = (function getType() {
    if (value > 0) {
      return { type: 'primary' };
    }
    if (value === 0) {
      return { type: 'primary-light' };
    }
    return { disabled: true };
  }());

  return {
    label: (
      <div className="flex justify-start items-center gap-4">
        <IconBadge aria-label="Fallback" {...type}><Lucide icon={CornerDownRight} /></IconBadge>

        <div>Fallback</div>
      </div>
    ),
  };
}

export function Fallback() {
  const { name } = useParams();

  const { data } = useGetRouteByNameWithRange(name);
  const fallback = data?.configuration?.fallback;

  return <Json data={fallback} />;
}

// *** Guardrails ***
export function useGetGuardrailsItem() {
  const { name } = useParams();

  const { data } = useGetRouteByNameWithRange(name);
  const guardrails = data?.configuration?.guardrails;

  if (isEmpty(guardrails)) {
    return {
      collapsible: 'disabled',
      showArrow: false,
      label: (
        <InfoPopover content="Configure this section into your configuration file" placement="top">
          <div className="flex justify-start items-center gap-4">
            <IconBadge aria-label="Guardrails" disabled type="secondary-light"><Lucide icon={Shield} /></IconBadge>

            <div>Guardrails</div>
          </div>
        </InfoPopover>
      ),
    };
  }

  const value = data?.metrics?.guardrails?.value;
  const type = (function getType() {
    if (value > 0) {
      return { type: 'primary' };
    }
    if (value === 0) {
      return { type: 'primary-light' };
    }
    return { disabled: true };
  }());

  return {
    label: (
      <div className="flex justify-start items-center gap-4">
        <IconBadge aria-label="Guardrails" {...type}><Lucide icon={Shield} /></IconBadge>

        <div>Guardrails</div>
      </div>
    ),
  };
}

export function Guardrails() {
  const { name } = useParams();

  const { data } = useGetRouteByNameWithRange(name);
  const guardrails = data?.configuration?.guardrails;

  return <Json data={guardrails} />;
}

// *** RateLimiting ***
export function useGetRateLimitingItem() {
  const { name } = useParams();

  const { data } = useGetRouteByNameWithRange(name);
  const rateLimiting = data?.configuration?.rateLimiting;

  if (isEmpty(rateLimiting)) {
    return {
      collapsible: 'disabled',
      showArrow: false,
      label: (
        <InfoPopover content="Configure this section into your configuration file" placement="top">
          <div className="flex justify-start items-center gap-4">
            <IconBadge aria-label="Rate Limiting" disabled><Lucide icon={Timer} /></IconBadge>

            <div>Rate Limiting</div>
          </div>
        </InfoPopover>
      ),
    };
  }

  const rateLimitTriggered = data?.metrics?.rateLimitTriggered;
  const type = (function getType() {
    if (rateLimitTriggered > 0) {
      return { type: 'primary' };
    } if (!rateLimitTriggered) {
      return { type: 'primary-light' };
    }
    return { disabled: true };
  }());

  return {
    label: (
      <div className="flex justify-start items-center gap-4">
        <IconBadge aria-label="Rate Limiting" {...type}><Lucide icon={Timer} /></IconBadge>

        <div>Rate Limiting</div>
      </div>
    ),
  };
}

export function RateLimiting() {
  const { name } = useParams();

  const { data } = useGetRouteByNameWithRange(name);
  const rateLimiting = data?.configuration?.rateLimiting;

  return <Json data={rateLimiting} />;
}

// *** TokenLimiting ***
export function useGetTokenLimitingItem() {
  const { name } = useParams();

  const { data } = useGetRouteByNameWithRange(name);
  const tokenLimiting = data?.configuration?.tokenLimiting;
  const tokenInputLimitTriggered = data?.metrics?.tokenInputLimitTriggered;
  const tokenOutputLimitTriggered = data?.metrics?.tokenOutputLimitTriggered;
  const chatModels = data?.configuration?.chatModels;
  const embeddingModels = data?.configuration?.embeddingModels;
  const decisionModels = data?.configuration?.decisionModels;

  if (isEmpty(tokenLimiting)) {
    const tooltip = isEmpty(chatModels) && isEmpty(embeddingModels) && isEmpty(decisionModels)
      ? 'Requires a chat, embedding or decision model on this route'
      : 'Configure this section into your configuration file';

    return {
      collapsible: 'disabled',
      showArrow: false,
      label: (
        <InfoPopover content={tooltip} placement="top">
          <div className="flex justify-start items-center gap-4">
            <IconBadge aria-label="Token Limiting" disabled type="secondary-light"><Lucide icon={TableColumnsSplit} /></IconBadge>

            <div>Token Limiting</div>
          </div>
        </InfoPopover>
      ),
    };
  }

  const type = (function getType() {
    if (tokenInputLimitTriggered > 0 || tokenOutputLimitTriggered > 0) {
      return { type: 'primary' };
    } if (!tokenInputLimitTriggered && !tokenOutputLimitTriggered) {
      return { type: 'primary-light' };
    }
    return { disabled: true };
  }());

  return {
    label: (
      <div className="flex justify-start items-center gap-4">
        <IconBadge aria-label="Token Limiting" {...type}><Lucide icon={TableColumnsSplit} /></IconBadge>

        <div>Token Limiting</div>
      </div>
    ),
  };
}

export function TokenLimit() {
  const { name } = useParams();

  const { data } = useGetRouteByNameWithRange(name);
  const tokenLimiting = data?.configuration?.tokenLimiting;

  return <Json data={tokenLimiting} />;
}

// *** DurationLimiting ***
export function useGetDurationLimitingItem() {
  const { name } = useParams();

  const { data } = useGetRouteByNameWithRange(name);
  const durationLimiting = data?.configuration?.durationLimiting;
  const transcriptionModels = data?.configuration?.transcriptionModels;

  if (isEmpty(durationLimiting)) {
    const tooltip = isEmpty(transcriptionModels)
      ? 'Requires a transcription model on this route'
      : 'Configure this section into your configuration file';

    return {
      collapsible: 'disabled',
      showArrow: false,
      label: (
        <InfoPopover content={tooltip} placement="top">
          <div className="flex justify-start items-center gap-4">
            <IconBadge aria-label="Duration Limiting" disabled><Lucide icon={Hourglass} /></IconBadge>

            <div>Duration Limiting</div>
          </div>
        </InfoPopover>
      ),
    };
  }

  const durationLimitTriggered = data?.metrics?.durationLimitTriggered;
  const type = (function getType() {
    if (durationLimitTriggered > 0) {
      return { type: 'primary' };
    } if (!durationLimitTriggered) {
      return { type: 'primary-light' };
    }
    return { disabled: true };
  }());

  return {
    label: (
      <div className="flex justify-start items-center gap-4">
        <IconBadge aria-label="Duration Limiting" {...type}><Lucide icon={Hourglass} /></IconBadge>

        <div>Duration Limiting</div>
      </div>
    ),
  };
}

export function DurationLimiting() {
  const { name } = useParams();

  const { data } = useGetRouteByNameWithRange(name);
  const durationLimiting = data?.configuration?.durationLimiting;

  return <Json data={durationLimiting} />;
}

// *** Caching ***
export function useGetCacheItem() {
  const { name } = useParams();

  const { data } = useGetRouteByNameWithRange(name);
  const caching = data?.configuration?.caching;
  const cacheTriggered = data?.metrics?.cacheTriggered;

  const type = (function getType() {
    if (cacheTriggered > 0) {
      return { type: 'primary' };
    }
    if (cacheTriggered === 0) {
      return { type: 'primary-light' };
    }
    return { disabled: true };
  }());

  if (isEmpty(caching)) {
    return {
      collapsible: 'disabled',
      showArrow: false,
      label: (
        <InfoPopover content="Configure this section into your configuration file" placement="top">
          <div className="flex justify-start items-center gap-4">
            <IconBadge aria-label="Caching" {...type}>
              <Lucide icon={CircleCheck} />
            </IconBadge>

            <div>Caching</div>
          </div>
        </InfoPopover>
      ),
    };
  }

  return {
    label: (
      <div className="flex justify-start items-center gap-4">
        <IconBadge aria-label="Caching" {...type}>
          <Lucide icon={CircleCheck} />
        </IconBadge>

        <div>Caching</div>
      </div>
    ),
  };
}

export function Cache() {
  const { name } = useParams();

  const { data } = useGetRouteByNameWithRange(name);
  const cache = data?.configuration?.caching;

  return <Json data={cache} />;
}

// *** Advanced Routing ***
export function useGetAdvancedRoutingItem() {
  const { name } = useParams();

  const { data } = useGetRouteByNameWithRange(name);
  const routing = data?.configuration?.routing;

  if (isEmpty(routing)) {
    return {
      collapsible: 'disabled',
      showArrow: false,
      label: (
        <InfoPopover content="Configure this section into your configuration file" placement="top">
          <div className="flex justify-start items-center gap-4">
            <IconBadge aria-label="Advanced Routing" disabled type="secondary-light"><Lucide icon={Route} /></IconBadge>

            <div>Advanced Routing</div>
          </div>
        </InfoPopover>
      ),
    };
  }

  return {
    label: (
      <div className="flex justify-start items-center gap-4">
        <IconBadge aria-label="Advanced Routing" type="text"><Lucide icon={Route} /></IconBadge>

        <div>Advanced Routing</div>
      </div>
    ),
  };
}

export function AdvancedRouting() {
  const { name } = useParams();

  const { data } = useGetRouteByNameWithRange(name);
  const routing = data?.configuration?.routing;

  return <Json data={routing} />;
}

// *** MCP Servers ***
export function useGetMcpServersItem() {
  const { name } = useParams();

  const { data } = useGetRouteByNameWithRange(name);
  const mcpServers = data?.configuration?.mcpServers;

  if (isEmpty(mcpServers)) {
    return {
      collapsible: 'disabled',
      showArrow: false,
      label: (
        <InfoPopover content="Configure this section into your configuration file" placement="top">
          <div className="flex justify-start items-center gap-4">
            <IconBadge aria-label="MCP Servers" disabled type="secondary-light"><Lucide icon={Plug} /></IconBadge>

            <div>MCP Servers</div>
          </div>
        </InfoPopover>
      ),
    };
  }

  return {
    label: (
      <div className="flex justify-start items-center gap-4">
        <IconBadge aria-label="MCP Servers" type="text"><Lucide icon={Plug} /></IconBadge>

        <div>MCP Servers</div>
      </div>
    ),
  };
}

export function McpServers() {
  const { name } = useParams();

  const { data } = useGetRouteByNameWithRange(name);
  const mcpServers = data?.configuration?.mcpServers;

  return <Json data={mcpServers} />;
}

// *** A2A Agents ***
export function useGetA2aAgentsItem() {
  const { name } = useParams();

  const { data } = useGetRouteByNameWithRange(name);
  const a2aAgents = routeA2aAgentAliases(data?.configuration);

  if (isEmpty(a2aAgents)) {
    return {
      collapsible: 'disabled',
      showArrow: false,
      label: (
        <InfoPopover content="Configure this section into your configuration file" placement="top">
          <div className="flex justify-start items-center gap-4">
            <IconBadge aria-label="A2A Agents" disabled type="secondary-light"><Lucide icon={Network} /></IconBadge>

            <div>A2A Agents</div>
          </div>
        </InfoPopover>
      ),
    };
  }

  return {
    label: (
      <div className="flex justify-start items-center gap-4">
        <IconBadge aria-label="A2A Agents" type="text"><Lucide icon={Network} /></IconBadge>

        <div>A2A Agents</div>
      </div>
    ),
  };
}
