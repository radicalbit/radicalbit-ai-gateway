import { A2A_TASK_STATE_LABELS, A2aTaskStateEnum } from '@Src/constants';
import { Select } from '@radicalbit/radicalbit-design-system';
import { useSearchParams } from 'react-router-dom';
import { REFUSED_STATE_FILTER } from './tasks/constants';

const TASK_STATE_OPTIONS = [
  ...Object.values(A2aTaskStateEnum).map((value) => ({ label: A2A_TASK_STATE_LABELS[value], value })),
  { label: 'Refused (no task)', value: REFUSED_STATE_FILTER },
];

function TaskStateFilter({ id }) {
  const [searchParams, setSearchParams] = useSearchParams();

  const selectedState = searchParams.get('taskState') || undefined;

  const handleOnChange = (value) => {
    setSearchParams((prev) => {
      if (value) {
        prev.set('taskState', value);
      } else {
        prev.delete('taskState');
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
      style={{ width: 250 }}
      value={selectedState}
    />
  );
}

export default TaskStateFilter;
