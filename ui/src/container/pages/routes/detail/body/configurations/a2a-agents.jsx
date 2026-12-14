import Lucide from '@Components/lucide';
import { useGetA2aAgentsQuery } from '@State/a2a/api';
import { useGetRouteByNameWithRange } from '@Src/store/state/routes/vertical-hooks';
import {
  Board, Button, Pin, SectionTitle, Skeleton, Tag, Void,
} from '@radicalbit/radicalbit-design-system';
import { Bot, TriangleAlert } from 'lucide-react';
import { useParams, useSearchParams } from 'react-router-dom';
import { routeA2aAgentAliases, routeA2aAgents, routeA2aMaxHops } from '../../../helpers';

function A2aAgents() {
  const { name } = useParams();
  const [searchParams] = useSearchParams();
  const projectUuid = searchParams.get('projectUuid') || null;

  const { data: route } = useGetRouteByNameWithRange(name);
  const aliases = routeA2aAgentAliases(route?.configuration);
  const maxHops = routeA2aMaxHops(route?.configuration);

  // The catalog reads every agent card: fetched only when this section is opened.
  const { data, isError, isLoading, isFetching, refetch } = useGetA2aAgentsQuery(
    { projectUuid },
    { skip: !projectUuid, refetchOnMountOrArgChange: true },
  );

  return (
    <div className="flex flex-col gap-4">
      <MaxHops configured={route?.configuration?.a2aMaxHops} maxHops={maxHops} />

      <Agents
        agents={routeA2aAgents(data, name, aliases)}
        isError={isError}
        isFetching={isFetching}
        isLoading={isLoading}
        refetch={refetch}
      />
    </div>
  );
}

function MaxHops({ configured, maxHops }) {
  return (
    <div className="flex items-center gap-2">
      <strong>Max hops</strong>

      <Tag type="secondary-outlined-light">{maxHops}</Tag>

      {(configured === null || configured === undefined) && <span className="text-xs opacity-70">default</span>}
    </div>
  );
}

function Agents({ agents, isError, isFetching, isLoading, refetch }) {
  if (isLoading) {
    return <Skeleton active paragraph={{ rows: 3 }} />;
  }

  if (isError) {
    return <IsError isFetching={isFetching} refetch={refetch} />;
  }

  return (
    <div className="grid gap-4 grid-cols-[repeat(auto-fill,minmax(20rem,1fr))]">
      {agents.map((agent) => (
        <AgentCard key={agent.alias} agent={agent} />
      ))}
    </div>
  );
}

function AgentCard({ agent }) {
  const { alias, url, reachable, card } = agent;
  const name = card?.name || alias;
  const skills = card?.skills ?? [];

  return (
    <Board
      header={(
        <SectionTitle
          size="small"
          subtitle={name !== alias ? alias : undefined}
          title={name}
          titlePrefix={<Lucide icon={Bot} />}
          titleSuffix={<Reachability reachable={reachable} />}
        />
      )}
      main={(
        <div className="flex flex-col gap-3">
          <div>{card?.description || (card ? 'No description' : 'Agent card unavailable')}</div>

          <div className="flex flex-wrap gap-1">
            {card?.version && <Tag type="secondary-outlined-light">{`v${card.version}`}</Tag>}

            {card?.streaming && <Tag type="primary-outlined">Streaming</Tag>}

            {card?.pushNotifications && <Tag type="primary-outlined">Push notifications</Tag>}
          </div>

          <Skills skills={skills} />

          {url && <div className="text-xs break-all opacity-70">{url}</div>}
        </div>
      )}
      size="small"
      type="secondary"
    />
  );
}

function Reachability({ reachable }) {
  // null: the catalog does not list the agent
  if (reachable === null || reachable === undefined) {
    return false;
  }

  if (reachable) {
    return (
      <span aria-label="Reachable" className="flex items-center gap-1 text-xs" role="img">
        <Pin noMargins size="micro" type="filled-success" />
        reachable
      </span>
    );
  }

  return (
    <span aria-label="Unreachable" className="flex items-center gap-1 text-xs" role="img">
      <Pin noMargins size="micro" type="filled-error" />
      unreachable
    </span>
  );
}

function Skills({ skills }) {
  if (skills.length === 0) {
    return false;
  }

  return (
    <div className="flex flex-col gap-1">
      <strong className="text-xs">Skills</strong>

      <div className="flex flex-wrap gap-1">
        {skills.map(({ id, name, description, tags = [] }) => (
          <Tag key={id ?? name} title={[description, tags.join(', ')].filter(Boolean).join(' · ')} type="secondary">
            {name || id}
          </Tag>
        ))}
      </div>
    </div>
  );
}

function IsError({ isFetching, refetch }) {
  return (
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
      title="Unable to load the agent catalog"
    />
  );
}

export default A2aAgents;
