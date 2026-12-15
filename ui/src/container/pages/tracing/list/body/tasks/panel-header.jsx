import { NewHeader, SectionTitle, TextWithBold } from '@radicalbit/radicalbit-design-system';
import { CredentialLink, GroupLink } from '../requests/entity-links';

function PanelHeader({
  callerLabel, groupName, groupUuid, icon, keyName, routeName, title, titleSuffix,
}) {
  return (
    <NewHeader
      padding="none"
      title={(
        <SectionTitle
          icon={icon}
          level={2}
          subtitle={(
            <div className="flex flex-wrap gap-x-4 gap-y-1">
              <TextWithBold bold={<CredentialLink apiKeyName={keyName} />} size="small" text={callerLabel} textProps={{ type: 'secondary' }} />

              <TextWithBold bold={<GroupLink groupName={groupName} groupUuid={groupUuid} />} size="small" text="Group" textProps={{ type: 'secondary' }} />

              <TextWithBold bold={routeName} size="small" text="Route" textProps={{ type: 'secondary' }} />
            </div>
          )}
          title={title}
          titleSuffix={titleSuffix}
        />
      )}
    />
  );
}

export default PanelHeader;
