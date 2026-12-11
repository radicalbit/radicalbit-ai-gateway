import { a2aKeysPageSize, mcpKeysPageSize } from '@Src/constants';
import { useGetProjectBudgetQuery } from '@State/projects/api';
import { useGetRoutesQuery } from '@State/routes/api';
import { parseTagsFromTagsKey } from '@State/tags-query-params-factory';
import {
  useGetA2aAgentsChartSseQuery,
  useGetA2aInvocationsByAgentStreamQuery,
  useGetA2aInvocationsByGroupStreamQuery,
  useGetA2aInvocationsByKeyStreamQuery,
  useGetA2aKeyUsageQuery,
  useGetCostsByGroupStreamQuery,
  useGetCostsByKeyStreamQuery,
  useGetCostsByModelStreamQuery,
  useGetCostsChartStreamQuery,
  useGetCostsSummaryStreamQuery,
  useGetInvocationsChartStreamQuery,
  useGetLimitsStreamQuery,
  useGetMcpInvocationsByGroupStreamQuery,
  useGetMcpInvocationsByKeyStreamQuery,
  useGetMcpInvocationsByServiceStreamQuery,
  useGetMcpKeyUsageQuery,
  useGetMcpServersChartSseQuery,
  useGetTokensChartStreamQuery,
} from '@State/usage/api';
import { useMemo } from 'react';
import { useSearchParams } from 'react-router-dom';

const useQueryRangeParams = () => {
  const [searchParams] = useSearchParams();
  const gte = searchParams.get('gte') || null;
  const from = searchParams.get('from') || null;
  const to = searchParams.get('to') || null;
  const projectUuid = searchParams.get('projectUuid') || null;

  const tagsKey = searchParams.getAll('tags').join('&');
  const tags = useMemo(() => parseTagsFromTagsKey(tagsKey), [tagsKey]);

  return { gte, from, to, tags, projectUuid };
};

const useGetProjectRoutesWithRange = (options) => {
  const { gte, from, to, projectUuid } = useQueryRangeParams();

  return useGetRoutesQuery({ projectUuid, gte, from, to }, { skip: !projectUuid, ...options });
};

const useGetProjectBudgetWithRange = (options) => {
  const { projectUuid } = useQueryRangeParams();

  return useGetProjectBudgetQuery(projectUuid, { skip: !projectUuid, ...options });
};

const useGetCostsSummaryStreamWithRange = ({ routes, withSavedTokens }, options) => {
  const { gte, from, to, tags, projectUuid } = useQueryRangeParams();

  return useGetCostsSummaryStreamQuery({
    projectUuid, routes, tags, withSavedTokens, gte, from, to,
  }, options);
};

const useGetTokensChartStreamWithRange = ({ routes }, options) => {
  const { gte, from, to, tags, projectUuid } = useQueryRangeParams();

  return useGetTokensChartStreamQuery({
    projectUuid, routes, tags, gte, from, to,
  }, options);
};

const useGetInvocationsChartStreamWithRange = ({ routes }, options) => {
  const { gte, from, to, tags, projectUuid } = useQueryRangeParams();

  return useGetInvocationsChartStreamQuery({
    projectUuid, routes, tags, gte, from, to,
  }, options);
};

const useGetCostsChartStreamWithRange = ({ routes, groupBy }, options) => {
  const { gte, from, to, tags, projectUuid } = useQueryRangeParams();

  return useGetCostsChartStreamQuery({
    projectUuid, routes, tags, groupBy, gte, from, to,
  }, options);
};

const useGetMcpKeyUsageWithRange = ({ routes, page }, options) => {
  const { gte, from, to, tags, projectUuid } = useQueryRangeParams();

  return useGetMcpKeyUsageQuery({
    projectUuid, routes, tags, gte, from, to, page, limit: mcpKeysPageSize,
  }, { skip: !projectUuid, ...options });
};

const useGetMcpServersChartSseWithRange = ({ routes, groupBy, retryNonce }, options) => {
  const { gte, from, to, tags, projectUuid } = useQueryRangeParams();

  return useGetMcpServersChartSseQuery({
    projectUuid, routes, tags, groupBy, gte, from, to, retryNonce,
  }, options);
};

const useGetMcpInvocationsByServiceStreamWithRange = ({ serviceAlias, routes, retryNonce }, options) => {
  const { gte, from, to, tags, projectUuid } = useQueryRangeParams();

  return useGetMcpInvocationsByServiceStreamQuery({
    projectUuid, serviceAlias, routes, tags, gte, from, to, retryNonce,
  }, options);
};

const useGetMcpInvocationsByGroupStreamWithRange = ({ groupUuid, routes, retryNonce }, options) => {
  const { gte, from, to, tags, projectUuid } = useQueryRangeParams();

  return useGetMcpInvocationsByGroupStreamQuery({
    projectUuid, groupUuid, routes, tags, gte, from, to, retryNonce,
  }, options);
};

const useGetMcpInvocationsByKeyStreamWithRange = ({ keyUuid, routes, retryNonce }, options) => {
  const { gte, from, to, tags, projectUuid } = useQueryRangeParams();

  return useGetMcpInvocationsByKeyStreamQuery({
    projectUuid, keyUuid, routes, tags, gte, from, to, retryNonce,
  }, options);
};

const useGetA2aKeyUsageWithRange = ({ routes, page }, options) => {
  const { gte, from, to, tags, projectUuid } = useQueryRangeParams();

  return useGetA2aKeyUsageQuery({
    projectUuid, routes, tags, gte, from, to, page, limit: a2aKeysPageSize,
  }, { skip: !projectUuid, ...options });
};

const useGetA2aAgentsChartSseWithRange = ({ routes, groupBy, retryNonce }, options) => {
  const { gte, from, to, tags, projectUuid } = useQueryRangeParams();

  return useGetA2aAgentsChartSseQuery({
    projectUuid, routes, tags, groupBy, gte, from, to, retryNonce,
  }, options);
};

const useGetA2aInvocationsByAgentStreamWithRange = ({ agentAlias, routes, retryNonce }, options) => {
  const { gte, from, to, tags, projectUuid } = useQueryRangeParams();

  return useGetA2aInvocationsByAgentStreamQuery({
    projectUuid, agentAlias, routes, tags, gte, from, to, retryNonce,
  }, options);
};

const useGetA2aInvocationsByGroupStreamWithRange = ({ groupUuid, routes, retryNonce }, options) => {
  const { gte, from, to, tags, projectUuid } = useQueryRangeParams();

  return useGetA2aInvocationsByGroupStreamQuery({
    projectUuid, groupUuid, routes, tags, gte, from, to, retryNonce,
  }, options);
};

const useGetA2aInvocationsByKeyStreamWithRange = ({ keyUuid, routes, retryNonce }, options) => {
  const { gte, from, to, tags, projectUuid } = useQueryRangeParams();

  return useGetA2aInvocationsByKeyStreamQuery({
    projectUuid, keyUuid, routes, tags, gte, from, to, retryNonce,
  }, options);
};

const useGetCostsByModelStreamWithRange = ({ modelId, routes }, options) => {
  const { gte, from, to, tags, projectUuid } = useQueryRangeParams();

  return useGetCostsByModelStreamQuery({
    projectUuid, modelId, routes, tags, gte, from, to,
  }, options);
};

const useGetCostsByGroupStreamWithRange = ({ groupUuid, routes }, options) => {
  const { gte, from, to, tags, projectUuid } = useQueryRangeParams();

  return useGetCostsByGroupStreamQuery({
    projectUuid, groupUuid, routes, tags, gte, from, to,
  }, options);
};

const useGetCostsByKeyStreamWithRange = ({ keyUuid, routes }, options) => {
  const { gte, from, to, tags, projectUuid } = useQueryRangeParams();

  return useGetCostsByKeyStreamQuery({
    projectUuid, keyUuid, routes, tags, gte, from, to,
  }, options);
};

const useGetLimitsStreamWithRange = ({ routes, windowStatuses }, options) => {
  const { projectUuid } = useQueryRangeParams();

  return useGetLimitsStreamQuery({
    projectUuid, routes, windowStatuses,
  }, options);
};

export {
  useGetA2aAgentsChartSseWithRange,
  useGetA2aInvocationsByAgentStreamWithRange,
  useGetA2aInvocationsByGroupStreamWithRange,
  useGetA2aInvocationsByKeyStreamWithRange,
  useGetA2aKeyUsageWithRange,
  useGetCostsByGroupStreamWithRange,
  useGetCostsByKeyStreamWithRange,
  useGetCostsByModelStreamWithRange,
  useGetCostsChartStreamWithRange,
  useGetCostsSummaryStreamWithRange,
  useGetInvocationsChartStreamWithRange,
  useGetLimitsStreamWithRange,
  useGetMcpInvocationsByGroupStreamWithRange,
  useGetMcpInvocationsByKeyStreamWithRange,
  useGetMcpInvocationsByServiceStreamWithRange,
  useGetMcpKeyUsageWithRange,
  useGetMcpServersChartSseWithRange,
  useGetProjectBudgetWithRange,
  useGetProjectRoutesWithRange,
  useGetTokensChartStreamWithRange,
};
