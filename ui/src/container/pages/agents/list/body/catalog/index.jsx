import Lucide from '@Components/lucide';
import { useGetA2aAgentsVertical } from '@State/a2a/vertical-hooks';
import {
  Board, Button, Pin, SectionTitle, Skeleton, Tag, Void,
} from '@radicalbit/radicalbit-design-system';
import { Bot, TriangleAlert } from 'lucide-react';

function Catalog() {
  const { data = [], isError, isLoading, isFetching, refetch } = useGetA2aAgentsVertical({ refetchOnMountOrArgChange: true });

  if (isLoading) {
    return (
      <div className="flex flex-col gap-4 p-4">
        <Skeleton active paragraph={{ rows: 3 }} />

        <Skeleton active paragraph={{ rows: 3 }} />
      </div>
    );
  }

  if (isError) {
    return <IsError isFetching={isFetching} refetch={refetch} />;
  }

  const routes = data.filter(({ agents = [] }) => agents.length > 0);

  if (routes.length === 0) {
    return <IsEmpty />;
  }

  return (
    <div className="flex flex-col gap-4 p-4">
      {routes.map(({ routeName, agents }) => (
        <RouteAgents key={routeName} agents={agents} routeName={routeName} />
      ))}
    </div>
  );
}

function RouteAgents({ routeName, agents }) {
  const count = agents.length === 1 ? '1 agent' : `${agents.length} agents`;

  return (
    <Board
      header={<SectionTitle modifier="pl-4" size="medium" subtitle={count} title={routeName} />}
      main={(
        <div className="grid gap-4 grid-cols-[repeat(auto-fill,minmax(20rem,1fr))]">
          {agents.map((agent) => (
            <AgentCard key={agent.alias} agent={agent} />
          ))}
        </div>
      )}
      width="100%"
    />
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
    <div className="p-4">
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
            title="Unable to load the agent catalog"
          />
        )}
        width="100%"
      />
    </div>
  );
}

function IsEmpty() {
  return (
    <div className="p-4">
      <Board
        main={(
          <Void
            description="No route of the served configuration exposes A2A agents. Add a2a_agents to a route to see them here."
            image={<Lucide icon={Bot} />}
            title="No agents"
          />
        )}
        width="100%"
      />
    </div>
  );
}

export default Catalog;
