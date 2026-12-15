import { useGetProjectsQuery, useVerifyProjectQuery } from '@State/projects/api';
import { Select, Skeleton } from '@radicalbit/radicalbit-design-system';
import { useEffect } from 'react';
import { useSearchParams } from 'react-router-dom';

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
        prev.delete('taskAgent');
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
      prev.delete('taskAgent');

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
