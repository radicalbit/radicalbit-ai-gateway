import { A2A_SEARCH_PARAMS } from '@State/a2a/vertical-hooks';
import { useGetProjectsQuery, useVerifyProjectQuery } from '@State/projects/api';
import { Select, Skeleton } from '@radicalbit/radicalbit-design-system';
import { useEffect } from 'react';
import { useSearchParams } from 'react-router-dom';

// The agent, page and selected task of the A2A Tasks tab belong to the project.
const PROJECT_SCOPED_TASK_PARAMS = [A2A_SEARCH_PARAMS.agent, A2A_SEARCH_PARAMS.page, A2A_SEARCH_PARAMS.task];

const dropProjectScopedTaskParams = (prev) => {
  PROJECT_SCOPED_TASK_PARAMS.forEach((param) => prev.delete(param));
};

function ProjectFilter({ id }) {
  const [searchParams, setSearchParams] = useSearchParams();
  const projectUuid = searchParams.get('projectUuid') || undefined;

  const { data = [], isError, isLoading } = useGetProjectsQuery();

  const { error: verifyError } = useVerifyProjectQuery(projectUuid, { skip: !projectUuid });
  const isStaleProject = verifyError?.status === 404;

  const options = data.map((p) => ({ label: p.name, value: p.uuid }));

  useEffect(() => {
    if (isStaleProject) {
      setSearchParams((prev) => {
        prev.delete('projectUuid');
        prev.delete('routes');
        prev.delete('tags');
        dropProjectScopedTaskParams(prev);
        return prev;
      }, { replace: true });
    }
  }, [isStaleProject, setSearchParams]);

  const placeholder = isError ? 'Unable to load projects' : 'Please select';

  const handleOnChange = (value) => {
    setSearchParams((prev) => {
      if (value) {
        prev.set('projectUuid', value);
      } else {
        prev.delete('projectUuid');
      }

      prev.delete('routes');
      prev.delete('tags');
      dropProjectScopedTaskParams(prev);

      return prev;
    });
  };

  if (isLoading) {
    return <Skeleton.Input active block />;
  }

  return (
    <Select
      allowClear
      disabled={isError}
      id={id}
      onChange={handleOnChange}
      optionFilterProp="label"
      options={options}
      placeholder={placeholder}
      showSearch
      style={{ width: 250 }}
      value={projectUuid}
    />
  );
}

export default ProjectFilter;
