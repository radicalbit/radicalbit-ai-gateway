import InfoPopover from '@Components/info-popover';
import { DEFAULT_A2A_MAX_HOPS } from '../../../../constants';

function Agents({ configuration }) {
  const agentIds = configuration?.a2aAgents || [];
  const maxHops = configuration?.a2aMaxHops ?? DEFAULT_A2A_MAX_HOPS;

  if (agentIds.length === 0) {
    return '--';
  }

  return (
    <InfoPopover
      content={(
        <div className="flex flex-col justify-center w-full gap-1">
          <strong>A2A agents</strong>

          <div className="flex flex-col">
            {agentIds.map((agentId) => (
              <div key={agentId}>{agentId}</div>
            ))}
          </div>

          <div className="text-xs opacity-70">{`Max hops: ${maxHops}`}</div>
        </div>
      )}
      minWidth="200"
    >
      {agentIds.length}
    </InfoPopover>
  );
}

export default Agents;
