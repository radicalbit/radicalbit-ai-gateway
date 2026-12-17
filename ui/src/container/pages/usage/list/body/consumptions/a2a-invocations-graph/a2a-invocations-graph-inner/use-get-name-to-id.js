import { useMemo } from 'react';
import { useSearchParams } from 'react-router-dom';
import { A2A_DEFAULT_GROUP_BY, A2A_GROUP_BY } from '../group-by';

const useGetNameToId = (chartData) => {
  const [searchParams] = useSearchParams();
  const groupBy = searchParams.get('a2aGroupBy') || A2A_DEFAULT_GROUP_BY;

  return useMemo(() => {
    const d = chartData || [];
    const idMap = {};

    d.forEach(({ name, uuid }) => {
      if (!name) {
        return;
      }

      if (groupBy === A2A_GROUP_BY.agents.key) {
        idMap[name] = name;
      } else {
        idMap[name] = uuid;
      }
    });

    return idMap;
  }, [chartData, groupBy]);
};

export default useGetNameToId;
