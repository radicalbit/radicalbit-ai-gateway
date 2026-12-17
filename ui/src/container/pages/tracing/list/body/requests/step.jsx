import { Tag } from '@radicalbit/radicalbit-design-system';

function Step({ fields, title }) {
  return (
    <div className="flex flex-col gap-1.5">
      {title}

      <div className="flex flex-wrap gap-1">
        {fields.map(({ name, value }) => (
          <Tag key={name} type="secondary">
            {`${name} `}

            <strong>{value}</strong>
          </Tag>
        ))}
      </div>
    </div>
  );
}

export default Step;
