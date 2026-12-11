import AgentsListHeader from '@Container/pages/agents/list/header';
import AlertsListHeader from '@Container/pages/alerts/list/header';
import ConfigurationsListHeader from '@Container/pages/configurations/list/header';
import GroupsListHeader from '@Container/pages/groups/list/header/';
import KeysListHeader from '@Container/pages/keys/list/header';
import ProjectsListHeader from '@Container/pages/projects/list/header';
import RoutesListHeader from '@Container/pages/routes/list/header';
import SecretsListHeader from '@Container/pages/secrets/list/header';
import TracingListHeader from '@Container/pages/tracing/list/header';
import UsageListHeader from '@Container/pages/usage/list/header';
import { PathsEnum } from '@Src/constants';
import { Route, Routes } from 'react-router-dom';
import useAuthBootstrapReady from './use-auth-bootstrap-ready';

export default function MainHeaderContentSwitch() {
  const isReady = useAuthBootstrapReady();

  if (!isReady) {
    return null;
  }

  return (
    <Routes>
      <Route element={<RoutesListHeader />} path={`/${PathsEnum.ROUTES}`} />

      <Route element={<RoutesListHeader />} path={`/${PathsEnum.ROUTES}/:name`} />

      <Route element={<KeysListHeader />} path={`/${PathsEnum.CREDENTIALS}`} />

      <Route element={<GroupsListHeader />} path={`/${PathsEnum.GROUPS}`} />

      <Route element={<GroupsListHeader />} path={`/${PathsEnum.GROUPS}/:uuid`} />

      <Route element={<TracingListHeader />} path={`/${PathsEnum.OBSERVABILITY}`} />

      <Route element={<UsageListHeader />} path={`/${PathsEnum.USAGE}`} />

      <Route element={<AgentsListHeader />} path={`/${PathsEnum.AGENTS}`} />

      <Route element={<AgentsListHeader />} path={`/${PathsEnum.AGENTS}/tasks/:route/:agent/:taskId`} />

      <Route element={<ProjectsListHeader />} path={`/${PathsEnum.PROJECTS}`} />

      <Route element={<ConfigurationsListHeader />} path={`/${PathsEnum.CONFIGURATIONS}`} />

      <Route element={<SecretsListHeader />} path={`/${PathsEnum.SECRETS}`} />

      <Route element={<AlertsListHeader />} path={`/${PathsEnum.ALERTS}`} />

      <Route element={<AlertsListHeader />} path={`/${PathsEnum.ALERTS}/:uuid`} />
    </Routes>
  );
}
