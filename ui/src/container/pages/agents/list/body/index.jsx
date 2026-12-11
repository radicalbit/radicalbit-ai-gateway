import Lucide from '@Components/lucide';
import { DETAIL_LAYOUT_CONFIGURATION, WIDE_MAIN_LAYOUT_CONFIGURATION } from '@Container/layout/layout-provider/layout-provider-configuration';
import usePersistProjectUuid from '@Hooks/use-persist-project-uuid';
import { PathsEnum } from '@Src/constants';
import { A2A_SEARCH_PARAMS } from '@State/a2a/vertical-hooks';
import { Tabs, Void } from '@radicalbit/radicalbit-design-system';
import { FolderOpen } from 'lucide-react';
import { useEffect, useId } from 'react';
import { useDispatch } from 'react-redux';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import Catalog from './catalog';
import ProjectFilter from './project-filter';
import Tasks from './tasks';

const AGENTS_TABS = {
  tasks: {
    key: 'tasks',
    label: 'Tasks',
  },
  catalog: {
    key: 'catalog',
    label: 'Catalog',
  },
};

const TAB_KEYS = Object.keys(AGENTS_TABS);

function AgentsList() {
  useInitLayoutConfigurations();

  usePersistProjectUuid();

  const [searchParams] = useSearchParams();
  const projectUuid = searchParams.get('projectUuid');

  if (!projectUuid) {
    return <NoProjectSelected />;
  }

  return <ProjectSelected />;
}

function NoProjectSelected() {
  const projectId = useId();

  return (
    <div className="flex justify-center items-center h-full">
      <Void
        actions={<ProjectFilter id={projectId} />}
        description="Select a project to view its agents and A2A tasks"
        image={<Lucide icon={FolderOpen} />}
        title="No project selected"
      />
    </div>
  );
}

function ProjectSelected() {
  const navigate = useNavigate();
  const { taskId } = useParams();
  const [searchParams] = useSearchParams();
  const tab = searchParams.get(A2A_SEARCH_PARAMS.tab);
  const activeKey = taskId || !TAB_KEYS.includes(tab) ? AGENTS_TABS.tasks.key : tab;

  // Leaving the Tasks tab closes the task detail.
  const handleOnChange = (key) => {
    searchParams.set(A2A_SEARCH_PARAMS.tab, key);
    navigate({ pathname: `/${PathsEnum.AGENTS}`, search: searchParams.toString() });
  };

  return (
    <Tabs
      activeKey={activeKey}
      className="custom-tabs"
      items={[
        {
          key: AGENTS_TABS.tasks.key,
          label: AGENTS_TABS.tasks.label,
          children: <Tasks />,
        },
        {
          key: AGENTS_TABS.catalog.key,
          label: AGENTS_TABS.catalog.label,
          children: <Catalog />,
        },
      ]}
      onChange={handleOnChange}
      sticky
    />
  );
}

const useInitLayoutConfigurations = () => {
  const dispatch = useDispatch();
  const { taskId } = useParams();

  useEffect(() => {
    if (!taskId) {
      WIDE_MAIN_LAYOUT_CONFIGURATION.forEach((action) => dispatch(action()));
    } else {
      DETAIL_LAYOUT_CONFIGURATION.forEach((action) => dispatch(action()));
    }
  }, [dispatch, taskId]);
};

export default AgentsList;
