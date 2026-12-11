import { RightColumnResizer } from '@radicalbit/radicalbit-design-system';
import { useParams } from 'react-router-dom';

function VerticalResizableDivider() {
  const { taskId } = useParams();

  if (!taskId) {
    return false;
  }

  return <RightColumnResizer />;
}

export default VerticalResizableDivider;
