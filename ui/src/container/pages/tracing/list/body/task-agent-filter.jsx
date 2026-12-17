import { useGetA2aAgentsVertical } from '@State/a2a/vertical-hooks';
import { Select } from '@radicalbit/radicalbit-design-system';
import { useSearchParams } from 'react-router-dom';
import { agentFilterOptions } from './tasks/helpers';

function TaskAgentFilter({ id }) {
  const [searchParams, setSearchParams] = useSearchParams();

  const { data = [], isError } = useGetA2aAgentsVertical();

  const selectedAgent = searchParams.get('taskAgent') || undefined;
  const selectedRoutes = searchParams.get('routes')
    ? searchParams.get('routes').split(',')
    : [];

  const handleOnChange = (value) => {
    setSearchParams((prev) => {
      if (value) {
        prev.set('taskAgent', value);
      } else {
        prev.delete('taskAgent');
      }
      return prev;
    });
  };

  if (isError) {
    return (
      <Select
        disabled
        id={id}
        placeholder="Unable to load agents"
        style={{ width: 250 }}
      />
    );
  }

  return (
    <Select
      allowClear
      id={id}
      onChange={handleOnChange}
      options={agentFilterOptions(data, selectedRoutes)}
      placeholder="All agents"
      showSearch
      style={{ width: 250 }}
      value={selectedAgent}
    />
  );
}

export default TaskAgentFilter;
