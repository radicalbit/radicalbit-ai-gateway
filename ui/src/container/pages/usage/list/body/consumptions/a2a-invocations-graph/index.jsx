import { useSearchParams } from 'react-router-dom';
import A2aInvocationsGraphDrillDown from './a2a-invocations-graph-drill-down';
import A2aInvocationsGraphInner from './a2a-invocations-graph-inner';

function A2aInvocationsGraph() {
  const [searchParams] = useSearchParams();
  const a2aDrillDownEntity = searchParams.get('a2aDrillDownEntity');
  const a2aDrillDownId = searchParams.get('a2aDrillDownId');

  const isDrillDown = a2aDrillDownEntity && a2aDrillDownId;

  if (isDrillDown) {
    return <A2aInvocationsGraphDrillDown />;
  }

  return <A2aInvocationsGraphInner />;
}

export default A2aInvocationsGraph;
