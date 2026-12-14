import Lucide from '@Components/lucide';
import { Helmet, NewHeader, SectionTitle } from '@radicalbit/radicalbit-design-system';
import { Route } from 'lucide-react';

function TracingListHeader() {
  return (
    <>
      <Helmet title="Observability – Radicalbit Platform" />

      <NewHeader
        title={(
          <SectionTitle
            level={1}
            subtitle="Inspect individual requests and A2A tasks processed by the gateway."
            title="Observability"
            titlePrefix={<Lucide icon={Route} />}
          />
        )}
      />
    </>
  );
}

export default TracingListHeader;
