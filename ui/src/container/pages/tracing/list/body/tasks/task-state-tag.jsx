import { Tag } from '@radicalbit/radicalbit-design-system';
import { refusalLabel, taskStateLabel, taskStateTagProps } from './helpers';

// A refused call has no state: its tag says why the gateway refused it.
function TaskStateTag({ denied, state }) {
  if (denied) {
    return <Tag type="error-outlined">{refusalLabel(denied)}</Tag>;
  }

  if (!state) {
    return '--';
  }

  return <Tag {...taskStateTagProps(state)}>{taskStateLabel(state)}</Tag>;
}

export default TaskStateTag;
