import InfoPopover from '@Components/info-popover';
import { routeA2aAgentAliases, routeA2aMaxHops } from '../../../../helpers';

function Agents({ configuration }) {
  const aliases = routeA2aAgentAliases(configuration);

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

          <div className="text-xs opacity-70">{`Max hops: ${routeA2aMaxHops(configuration)}`}</div>
        </div>
      )}
      minWidth="200"
    >
      {aliases.length}
    </InfoPopover>
  );
}

export default Agents;
