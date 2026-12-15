import InfoPopover from '@Components/info-popover';
import { DEFAULT_A2A_MAX_HOPS } from '../../../../constants';

function Agents({ configuration }) {
  const aliases = configuration?.a2aAgents || [];
  const maxHops = configuration?.a2aMaxHops ?? DEFAULT_A2A_MAX_HOPS;

  if (aliases.length === 0) {
    return '--';
  }

  return (
    <InfoPopover
      content={(
        <div className="flex flex-col justify-center w-full gap-1">
          <strong>A2A agents</strong>

          <div className="flex flex-col">
            {aliases.map((alias) => (
              <div key={alias}>{alias}</div>
            ))}
          </div>

          <div className="text-xs opacity-70">{`Max hops: ${maxHops}`}</div>
        </div>
      )}
      minWidth="200"
    >
      {aliases.length}
    </InfoPopover>
  );
}

export default Agents;
