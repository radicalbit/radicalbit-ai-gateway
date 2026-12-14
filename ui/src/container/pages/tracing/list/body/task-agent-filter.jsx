import { A2A_SEARCH_PARAMS, useA2aTaskFilters, useGetA2aAgentsVertical } from '@State/a2a/vertical-hooks';
import { Select } from '@radicalbit/radicalbit-design-system';
import { useSearchParams } from 'react-router-dom';
import { agentFilterOptions } from './tasks/helpers';

function TaskAgentFilter({ id }) {
  const [, setSearchParams] = useSearchParams();
  const { agent, routes } = useA2aTaskFilters();

  const { data = [], isError, isLoading } = useGetA2aAgentsVertical();

  const handleOnChange = (value) => {
    setSearchParams((prev) => {
      if (value) {
        prev.set(A2A_SEARCH_PARAMS.agent, value);
      } else {
        prev.delete(A2A_SEARCH_PARAMS.agent);
      }
      return prev;
    });
  };

  return (
    <Select
      allowClear
      disabled={isError}
      id={id}
      loading={isLoading}
      onChange={handleOnChange}
      options={agentFilterOptions(data, routes)}
      placeholder={isError ? 'Unable to load agents' : 'All agents'}
      showSearch
      style={{ width: 200 }}
      value={agent ?? undefined}
    />
  );
}

export default TaskAgentFilter;
