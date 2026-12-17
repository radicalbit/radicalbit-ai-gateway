import InfoPopover from '@Components/info-popover';
import Lucide from '@Components/lucide';
import { useGetA2aAgentsVertical } from '@State/a2a/vertical-hooks';
import { useGetRouteByNameWithRange } from '@Src/store/state/routes/vertical-hooks';
import {
  Board, Button, SectionTitle, Skeleton, Tag, TextWithBold, Truncate, Void,
} from '@radicalbit/radicalbit-design-system';
import { Bot, TriangleAlert } from 'lucide-react';
import { useParams } from 'react-router-dom';
import { DEFAULT_A2A_MAX_HOPS } from '../../../constants';
import { routeA2aAgents } from '../../../helpers';

function A2aAgents() {
  return (
    <div className="flex flex-col gap-4">
      <MaxHops />

      <Agents />
    </div>
  );
}

function MaxHops() {
  const { name } = useParams();

  const { data } = useGetRouteByNameWithRange(name);
  const maxHops = data?.configuration?.a2aMaxHops;

  if (maxHops === null || maxHops === undefined) {
    return <TextWithBold bold={`${DEFAULT_A2A_MAX_HOPS} (default)`} size="small" text="Max hops" textProps={{ type: 'secondary' }} />;
  }

  return <TextWithBold bold={`${maxHops}`} size="small" text="Max hops" textProps={{ type: 'secondary' }} />;
}

function Agents() {
  const { name } = useParams();

  const { data: route } = useGetRouteByNameWithRange(name);
  const agentIds = route?.configuration?.a2aAgents || [];

  const {
    data, isError, isLoading, isFetching, isSuccess, refetch,
  } = useGetA2aAgentsVertical({ refetchOnMountOrArgChange: true });

  if (isLoading) {
    return <Skeleton active block paragraph={{ rows: 3 }} />;
  }

  if (isError) {
    return <IsError isFetching={isFetching} refetch={refetch} />;
  }

  if (!isSuccess) {
    return false;
  }

  return (
    <div className="grid grid-cols-2 gap-4">
      {routeA2aAgents(data, name, agentIds).map((agent) => (
        <AgentCard key={agent.agentId} agent={agent} />
      ))}
    </div>
  );
}

function AgentCard({ agent: { agentId, url, card } }) {
  const title = card?.name || agentId;

  return (
    <Board
      header={(
        <SectionTitle
          size="small"
          subtitle={title !== agentId ? agentId : undefined}
          title={title}
          titlePrefix={<Lucide icon={Bot} />}
        />
      )}
      main={<AgentCardMain card={card} url={url} />}
      mainProps={{ divider: true }}
      type="secondary"
      width="100%"
    />
  );
}

function AgentCardMain({ card, url }) {
  if (!card) {
    return (
      <div className="flex flex-col gap-2">
        <span className="opacity-70">Agent card unavailable</span>

        <AgentUrl url={url} />
      </div>
    );
  }

  const skills = card.skills ?? [];

  return (
    <div className="flex flex-col gap-2">
      <span>{card.description || 'No description'}</span>

      <div className="flex flex-wrap gap-1">
        {card.version && <Tag type="secondary-outlined-light">{`v${card.version}`}</Tag>}

        {card.streaming && <Tag type="secondary-outlined">Streaming</Tag>}

        {card.pushNotifications && <Tag type="secondary-outlined">Push notifications</Tag>}
      </div>

      {skills.length > 0 && (
        <TextWithBold bold={<Skills skills={skills} />} size="small" text="Skills" textProps={{ type: 'secondary' }} />
      )}

      <AgentUrl url={url} />
    </div>
  );
}

function AgentUrl({ url }) {
  if (!url) {
    return false;
  }

  return (
    <Truncate tooltip={{ title: url, placement: 'topLeft' }}>
      <span className="text-xs opacity-70">{url}</span>
    </Truncate>
  );
}

function Skills({ skills }) {
  return (
    <span className="inline-flex flex-wrap gap-1">
      {skills.map((skill) => (
        <InfoPopover
          key={skill.id ?? skill.name}
          content={<SkillInfo skill={skill} />}
          minWidth="250"
          title={<strong>{skill.name || skill.id}</strong>}
        >
          <Tag type="secondary">{skill.name || skill.id}</Tag>
        </InfoPopover>
      ))}
    </span>
  );
}

function SkillInfo({ skill: { id, name, description, tags = [] } }) {
  return (
    <div className="flex flex-col gap-1 max-w-80">
      {description && <span>{description}</span>}

      {id && name && id !== name && <span className="text-xs opacity-70">{`Id: ${id}`}</span>}

      {tags.length > 0 && <span className="text-xs opacity-70">{`Tags: ${tags.join(', ')}`}</span>}
    </div>
  );
}

function IsError({ isFetching, refetch }) {
  return (
    <Board
      main={(
        <Void
          actions={<Button loading={isFetching} onClick={refetch}>Retry</Button>}
          description={(
            <>
              This might be temporary
              <br />
              please retry later
            </>
          )}
          image={<Lucide icon={TriangleAlert} />}
          size="small"
          title="Unable to load the agent catalog"
        />
      )}
      width="100%"
    />
  );
}

export default A2aAgents;
