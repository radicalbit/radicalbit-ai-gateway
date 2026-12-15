import { useEffect } from 'react';
import { useSearchParams } from 'react-router-dom';

function useResetPageWhenOutOfRange(isPageOutOfRange, selectionParams) {
  const [, setSearchParams] = useSearchParams();

  useEffect(() => {
    if (!isPageOutOfRange) {
      return;
    }

    setSearchParams((prev) => {
      selectionParams.forEach((name) => prev.delete(name));
      return prev;
    }, { replace: true });
  }, [isPageOutOfRange, selectionParams, setSearchParams]);
}

export default useResetPageWhenOutOfRange;
