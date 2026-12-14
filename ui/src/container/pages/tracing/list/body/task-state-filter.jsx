import { A2A_SEARCH_PARAMS, useA2aTaskFilters } from '@State/a2a/vertical-hooks';
import { Select } from '@radicalbit/radicalbit-design-system';
import { useSearchParams } from 'react-router-dom';
import { TASK_STATE_OPTIONS } from './tasks/helpers';

function TaskStateFilter({ id }) {
  const [, setSearchParams] = useSearchParams();
  const { state } = useA2aTaskFilters();

  const handleOnChange = (value) => {
    setSearchParams((prev) => {
      if (value) {
        prev.set(A2A_SEARCH_PARAMS.state, value);
      } else {
        prev.delete(A2A_SEARCH_PARAMS.state);
      }
      return prev;
    });
  };

  return (
    <Select
      allowClear
      id={id}
      onChange={handleOnChange}
      options={TASK_STATE_OPTIONS}
      placeholder="All states"
      style={{ width: 180 }}
      value={state ?? undefined}
    />
  );
}

export default TaskStateFilter;
