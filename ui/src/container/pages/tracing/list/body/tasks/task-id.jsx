import Lucide from '@Components/lucide';
import { CopyToClipboard, Truncate } from '@radicalbit/radicalbit-design-system';
import { Copy } from 'lucide-react';

function TaskId({ taskId }) {
  const handleOnClick = (e) => {
    e.stopPropagation();
  };

  return (
    <span onClick={handleOnClick} role="presentation">
      <CopyToClipboard link={taskId} modifier="flex gap-2 items-center" tooltip={{ mouseEnterDelay: 0 }}>
        <Truncate width="6rem">
          <span className="font-mono">{taskId}</span>
        </Truncate>

        <Lucide icon={Copy} />
      </CopyToClipboard>
    </span>
  );
}

export default TaskId;
