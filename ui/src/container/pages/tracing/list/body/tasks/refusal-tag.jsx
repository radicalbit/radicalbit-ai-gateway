import { Tag } from '@radicalbit/radicalbit-design-system';
import { refusalLabel } from './helpers';

function RefusalTag({ denied }) {
  if (!denied) {
    return false;
  }

  return <Tag type="error-outlined">{refusalLabel(denied)}</Tag>;
}

export default RefusalTag;
