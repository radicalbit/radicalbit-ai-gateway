import { useEffect, useRef } from 'react';
import { useNavigationType, useSearchParams } from 'react-router-dom';

function useClearSelectionOnFilterChange(filterParams, selectionParams) {
  const navigationType = useNavigationType();
  const [searchParams, setSearchParams] = useSearchParams();
  const filtersKey = filterParams.map((name) => searchParams.getAll(name).join(',')).join('|');

  const previousFiltersKey = useRef(filtersKey);

  useEffect(() => {
    if (previousFiltersKey.current === filtersKey) {
      return;
    }

    previousFiltersKey.current = filtersKey;

    if (navigationType !== 'PUSH') {
      return;
    }

    setSearchParams((prev) => {
      selectionParams.forEach((name) => prev.delete(name));
      return prev;
    }, { replace: true });
  }, [filtersKey, navigationType, selectionParams, setSearchParams]);
}

export default useClearSelectionOnFilterChange;
