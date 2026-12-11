// `key` is the `group_by` value of the A2A agents stream.
const A2A_GROUP_BY = {
  groups: { key: 'groups', label: 'Groups' },
  credentials: { key: 'keys', label: 'Credentials' },
  agents: { key: 'agents', label: 'Agents' },
};

const A2A_DEFAULT_GROUP_BY = A2A_GROUP_BY.agents.key;

export { A2A_GROUP_BY, A2A_DEFAULT_GROUP_BY };
