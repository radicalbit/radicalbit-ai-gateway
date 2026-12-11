import { Tag } from '@radicalbit/radicalbit-design-system';
import { taskStateLabel, taskStateTagProps } from '../helpers';

function TaskStateTag({ state }) {
  if (!state) {
    return '--';
  }

  return <Tag {...taskStateTagProps(state)}>{taskStateLabel(state)}</Tag>;
}

export default TaskStateTag;
