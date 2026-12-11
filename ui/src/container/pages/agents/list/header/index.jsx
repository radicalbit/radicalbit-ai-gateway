import Lucide from '@Components/lucide';
import { Helmet, NewHeader, SectionTitle } from '@radicalbit/radicalbit-design-system';
import { Bot } from 'lucide-react';

function AgentsListHeader() {
  return (
    <>
      <Helmet title="Agents – Radicalbit Platform" />

      <NewHeader
        title={(
          <SectionTitle
            level={1}
            subtitle="Follow the A2A tasks your agents run through the gateway, and the agents each route exposes."
            title="Agents"
            titlePrefix={<Lucide icon={Bot} />}
          />
        )}
      />
    </>
  );
}

export default AgentsListHeader;
