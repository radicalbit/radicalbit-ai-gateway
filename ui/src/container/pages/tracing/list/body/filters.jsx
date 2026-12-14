import TagsFilter from '@Components/tags-filter';
import CustomRange from '@Components/time-filter/custom-range';
import { FormField } from '@radicalbit/radicalbit-design-system';
import { useId } from 'react';
import { useSearchParams } from 'react-router-dom';
import ProjectFilter from './project-filter';
import RequestTypeFilter from './request-type-filter';
import RoutesFilter from './routes-filter';
import TaskAgentFilter from './task-agent-filter';
import TaskStateFilter from './task-state-filter';

function Filters() {
  const projectId = useId();
  const tagsId = useId();
  const requestTypeId = useId();
  const routesId = useId();
  const timeRangeId = useId();
  const taskAgentId = useId();
  const taskStateId = useId();

  const [searchParams] = useSearchParams();
  const isRequestsTab = searchParams.get('tab') === 'requests';
  // A2A tasks carry no tags and the tasks API takes no time range: they filter by agent and state instead.
  const isTasksTab = searchParams.get('tab') === 'tasks';

  return (
    <div className="flex flex-row flex-wrap items-end gap-4">
      <FormField htmlFor={projectId} label="Project">
        <ProjectFilter id={projectId} />
      </FormField>

      {!isTasksTab && (
        <FormField htmlFor={tagsId} label="Tags">
          <TagsFilter id={tagsId} />
        </FormField>
      )}

      {isRequestsTab && (
        <FormField htmlFor={requestTypeId} label="Type">
          <RequestTypeFilter id={requestTypeId} />
        </FormField>
      )}

      <FormField htmlFor={routesId} label="Routes">
        <RoutesFilter id={routesId} />
      </FormField>

      {isTasksTab && (
        <FormField htmlFor={taskAgentId} label="Agent">
          <TaskAgentFilter id={taskAgentId} />
        </FormField>
      )}

      {isTasksTab && (
        <FormField htmlFor={taskStateId} label="State">
          <TaskStateFilter id={taskStateId} />
        </FormField>
      )}

      {!isTasksTab && (
        <FormField htmlFor={timeRangeId} label="Time range">
          <CustomRange id={timeRangeId} />
        </FormField>
      )}
    </div>
  );
}

export default Filters;
