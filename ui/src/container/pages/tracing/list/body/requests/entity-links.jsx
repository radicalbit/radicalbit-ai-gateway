import HtmlAnchor from '@Components/html-anchor';
import useModals, { modals } from '@Hooks/use-modals';
import { PathsEnum, SEARCH_PARAMS } from '@Src/constants';
import { useNavigate } from 'react-router-dom';

function CredentialLink({ apiKeyName }) {
  const navigate = useNavigate();

  const handleOnClick = (e) => {
    e.stopPropagation();
    navigate(`/${PathsEnum.CREDENTIALS}?${SEARCH_PARAMS.credentials}=${encodeURIComponent(apiKeyName)}`);
  };

  if (!apiKeyName) {
    return '--';
  }

  return <HtmlAnchor onClick={handleOnClick}>{apiKeyName}</HtmlAnchor>;
}

function GroupLink({ groupName, groupUuid }) {
  const navigate = useNavigate();

  const handleOnClick = (e) => {
    e.stopPropagation();
    navigate(`/${PathsEnum.GROUPS}/${groupUuid}?${SEARCH_PARAMS.groups}=${encodeURIComponent(groupName)}`);
  };

  if (!groupName || !groupUuid) {
    return '--';
  }

  return <HtmlAnchor onClick={handleOnClick}>{groupName}</HtmlAnchor>;
}

function RequestLink({ requestUuid }) {
  const { showModal } = useModals();

  const handleOnClick = (e) => {
    e.stopPropagation();
    showModal(modals.TRACE_DETAIL, { requestUuid });
  };

  if (!requestUuid) {
    return false;
  }

  return <HtmlAnchor onClick={handleOnClick}>Open request</HtmlAnchor>;
}

export { CredentialLink, GroupLink, RequestLink };
