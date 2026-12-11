import Lucide from '@Components/lucide';
import { CopyToClipboard } from '@radicalbit/radicalbit-design-system';
import { Copy } from 'lucide-react';
import { shortTaskId } from '../helpers';

// The short task id; a click copies the whole id without opening the row.
function TaskId({ taskId }) {
  if (!taskId) {
    return '--';
  }

  const handleOnClick = (e) => {
    e.stopPropagation();
  };

  return (
    <span onClick={handleOnClick}>
      <CopyToClipboard link={taskId} tooltip={{ mouseEnterDelay: 0 }}>
        <span className="flex items-center gap-2 font-mono" title={taskId}>
          {shortTaskId(taskId)}

          <Lucide icon={Copy} />
        </span>
      </CopyToClipboard>
    </span>
  );
}

export default TaskId;
