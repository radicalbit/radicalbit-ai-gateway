import { Tag } from '@radicalbit/radicalbit-design-system';
import { taskStateLabel, taskStateTag } from './helpers';

function TaskStateTag({ state }) {
  if (!state) {
    return false;
  }

  return <Tag type={taskStateTag(state).type}>{taskStateLabel(state)}</Tag>;
}

export default TaskStateTag;
