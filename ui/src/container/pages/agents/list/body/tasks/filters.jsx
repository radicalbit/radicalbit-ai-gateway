import { A2A_SEARCH_PARAMS, useA2aTaskFilters, useGetA2aAgentsVertical } from '@State/a2a/vertical-hooks';
import { FormField, Select } from '@radicalbit/radicalbit-design-system';
import { useId } from 'react';
import { useSearchParams } from 'react-router-dom';
import { agentFilterOptions, routeFilterOptions, TASK_STATE_OPTIONS } from '../../../helpers';
import ProjectFilter from '../project-filter';

// Sets (or clears) one filter and goes back to the first page of tasks.
const useSetFilter = () => {
  const [, setSearchParams] = useSearchParams();

  return (param, value) => {
    setSearchParams((prev) => {
      if (value) {
        prev.set(param, value);
      } else {
        prev.delete(param);
      }

      prev.delete(A2A_SEARCH_PARAMS.page);

      return prev;
    });
  };
};

function Filters() {
  const projectId = useId();
  const routesId = useId();
  const agentId = useId();
  const stateId = useId();

  return (
    <div className="flex flex-row flex-wrap items-center gap-4">
      <FormField htmlFor={projectId} label="Project">
        <ProjectFilter id={projectId} />
      </FormField>

      <FormField htmlFor={routesId} label="Routes">
        <RoutesFilter id={routesId} />
      </FormField>

      <FormField htmlFor={agentId} label="Agent">
        <AgentFilter id={agentId} />
      </FormField>

      <FormField htmlFor={stateId} label="State">
        <StateFilter id={stateId} />
      </FormField>
    </div>
  );
}

function RoutesFilter({ id }) {
  const { routes } = useA2aTaskFilters();
  const setFilter = useSetFilter();

  const { data = [], isError, isLoading } = useGetA2aAgentsVertical();

  const handleOnChange = (values) => {
    setFilter(A2A_SEARCH_PARAMS.routes, values.join(','));
  };

  return (
    <Select
      allowClear
      disabled={isError}
      id={id}
      loading={isLoading}
      maxTagCount={2}
      maxTagTextLength={8}
      mode="multiple"
      onChange={handleOnChange}
      options={routeFilterOptions(data)}
      placeholder={isError ? 'Unable to load routes' : 'All routes'}
      showSearch
      style={{ minWidth: 240, maxWidth: 300 }}
      value={routes}
    />
  );
}

function AgentFilter({ id }) {
  const { agent, routes } = useA2aTaskFilters();
  const setFilter = useSetFilter();

  const { data = [], isError, isLoading } = useGetA2aAgentsVertical();

  const handleOnChange = (value) => {
    setFilter(A2A_SEARCH_PARAMS.agent, value);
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

function StateFilter({ id }) {
  const { state } = useA2aTaskFilters();
  const setFilter = useSetFilter();

  const handleOnChange = (value) => {
    setFilter(A2A_SEARCH_PARAMS.state, value);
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

export default Filters;
