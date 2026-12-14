import Lucide from '@Components/lucide';
import { CredentialLink, GroupLink } from '@Container/pages/tracing/list/body/requests/entity-links';
import { PathsEnum } from '@Src/constants';
import { useGetA2aTaskVertical } from '@State/a2a/vertical-hooks';
import {
  CopyToClipboard, NewHeader, SectionTitle, Skeleton, TextWithBold,
} from '@radicalbit/radicalbit-design-system';
import { ArrowLeft } from 'lucide-react';
import { useNavigate, useParams } from 'react-router-dom';
import TaskStateTag from '../../components/task-state-tag';
import { shortTaskId } from '../../helpers';

const useBackToTasks = () => {
  const navigate = useNavigate();

  return () => {
    const { search } = window.location;
    navigate(`/${PathsEnum.AGENTS}${search}`);
  };
};

function AgentTaskDetailHeader() {
  const handleOnBack = useBackToTasks();
  const { agent, taskId } = useParams();

  const { data, isLoading, isError } = useGetA2aTaskVertical();
  const task = data?.task;

  const back = <Lucide aria-label="Back" icon={ArrowLeft} onClick={handleOnBack} />;

  if (isLoading) {
    return <NewHeader prefix={back} title={<Skeleton active block paragraph={0} />} />;
  }

  if (isError || !task) {
    return (
      <NewHeader
        prefix={back}
        title={<SectionTitle level={2} subtitle="--" title={`${agent} · ${shortTaskId(taskId)}`} />}
      />
    );
  }

  return (
    <NewHeader
      prefix={back}
      title={(
        <SectionTitle
          icon={<CopyToClipboard link={task.taskId} tooltip={{ mouseEnterDelay: 0 }} />}
          level={2}
          subtitle={<Subtitle task={task} />}
          title={`${task.agentAlias} · ${shortTaskId(task.taskId)}`}
          titleSuffix={<TaskStateTag state={task.state} />}
        />
      )}
    />
  );
}

function Subtitle({ task }) {
  const { ownerGroupName, ownerGroupUuid, ownerKeyName, routeName } = task;

  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1">
      <TextWithBold bold={<CredentialLink apiKeyName={ownerKeyName} />} size="small" text="Created by" textProps={{ type: 'secondary' }} />

      <TextWithBold bold={<GroupLink groupName={ownerGroupName} groupUuid={ownerGroupUuid} />} size="small" text="Group" textProps={{ type: 'secondary' }} />

      <TextWithBold bold={routeName} size="small" text="Route" textProps={{ type: 'secondary' }} />
    </div>
  );
}

export default AgentTaskDetailHeader;
