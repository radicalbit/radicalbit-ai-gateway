import { Popover } from '@radicalbit/radicalbit-design-system';
import classNames from 'classnames';

const TRIGGER = ['hover', 'focus'];

function InfoPopover({ children, triggerClassName, ...rest }) {
  return (
    <Popover trigger={TRIGGER} {...rest}>
      <span
        className={classNames('inline-flex rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--coo-fg-black)]', triggerClassName)}
        role="button"
        tabIndex={0}
      >
        {children}
      </span>
    </Popover>
  );
}

export default InfoPopover;
