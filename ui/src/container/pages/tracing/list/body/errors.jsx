import Lucide from '@Components/lucide';
import { Board, Button, Void } from '@radicalbit/radicalbit-design-system';
import { TriangleAlert } from 'lucide-react';

function ListError({ isFetching, refetch, title }) {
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
          title={title}
        />
      )}
      width="100%"
    />
  );
}

function PanelError({ isFetching, refetch, title }) {
  return (
    <Board
      main={(
        <Void
          actions={<Button loading={isFetching} onClick={refetch}>Retry</Button>}
          description="This might be temporary, please retry later"
          image={<Lucide icon={TriangleAlert} />}
          size="small"
          title={title}
        />
      )}
      width="100%"
    />
  );
}

export { ListError, PanelError };
