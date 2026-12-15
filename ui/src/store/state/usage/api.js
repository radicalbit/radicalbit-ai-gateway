import { API_BASE_URL } from '@Api/config';
import { apiService } from '@Src/store/apis';
import eventSourceWithBackoff from '@State/event-source-with-backoff';
import { appendTagsToParams } from '@State/tags-query-params-factory';
import timeFiltersQueryParamFactory from '@State/time-filter-query-params-factory';

const DEFAULT_MCP_SERVERS_CHART_STATE = {
  chart: null,
  isSseLoading: true,
  isSseError: false,
  isSseSuccess: false,
  sseErrorMessage: null,
};

const DEFAULT_MCP_BY_SERVICE_STATE = {
  chart: null,
  isSseLoading: true,
  isSseError: false,
  isSseSuccess: false,
  sseErrorMessage: null,
};

const DEFAULT_MCP_BY_GROUP_STATE = {
  chart: null,
  isSseLoading: true,
  isSseError: false,
  isSseSuccess: false,
  sseErrorMessage: null,
};

const DEFAULT_MCP_BY_KEY_STATE = {
  chart: null,
  isSseLoading: true,
  isSseError: false,
  isSseSuccess: false,
  sseErrorMessage: null,
};

const DEFAULT_A2A_AGENTS_CHART_STATE = {
  chart: null,
  isSseLoading: true,
  isSseError: false,
  isSseSuccess: false,
  sseErrorMessage: null,
};

const DEFAULT_A2A_BY_AGENT_STATE = {
  chart: null,
  isSseLoading: true,
  isSseError: false,
  isSseSuccess: false,
  sseErrorMessage: null,
};

const DEFAULT_A2A_BY_GROUP_STATE = {
  chart: null,
  isSseLoading: true,
  isSseError: false,
  isSseSuccess: false,
  sseErrorMessage: null,
};

const DEFAULT_A2A_BY_KEY_STATE = {
  chart: null,
  isSseLoading: true,
  isSseError: false,
  isSseSuccess: false,
  sseErrorMessage: null,
};

const DEFAULT_COSTS_SUMMARY_STATE = {
  summary: null,
  isSseLoading: true,
  isSseError: false,
  isSseSuccess: false,
  sseErrorMessage: null,
};

const DEFAULT_LIMITS_STATE = {
  limits: null,
  isSseLoading: true,
  isSseError: false,
  isSseSuccess: false,
  sseErrorMessage: null,
};

const DEFAULT_TOKENS_CHART_STATE = {
  chart: null,
  isSseLoading: true,
  isSseError: false,
  isSseSuccess: false,
  sseErrorMessage: null,
};

const DEFAULT_INVOCATIONS_CHART_STATE = {
  chart: null,
  isSseLoading: true,
  isSseError: false,
  isSseSuccess: false,
  sseErrorMessage: null,
};

const DEFAULT_COSTS_BY_MODEL_STATE = {
  chart: null,
  isSseLoading: true,
  isSseError: false,
  isSseSuccess: false,
  sseErrorMessage: null,
};

const DEFAULT_COSTS_BY_GROUP_STATE = {
  chart: null,
  isSseLoading: true,
  isSseError: false,
  isSseSuccess: false,
  sseErrorMessage: null,
};

const DEFAULT_COSTS_BY_KEY_STATE = {
  chart: null,
  isSseLoading: true,
  isSseError: false,
  isSseSuccess: false,
  sseErrorMessage: null,
};

const DEFAULT_COSTS_CHART_STATE = {
  chart: null,
  isSseLoading: true,
  isSseError: false,
  isSseSuccess: false,
  sseErrorMessage: null,
};

export const usageApiSlice = apiService.injectEndpoints({
  endpoints: (builder) => ({
    getCostsSummaryStream: builder.query({
      keepUnusedDataFor: 0,
      queryFn: () => ({ data: DEFAULT_COSTS_SUMMARY_STATE }),
      async onCacheEntryAdded(
        {
          projectUuid, routes, tags, withSavedTokens, from, to, gte,
        },
        { cacheDataLoaded, cacheEntryRemoved, updateCachedData },
      ) {
        try {
          await cacheDataLoaded;

          const init = {};

          if (withSavedTokens) {
            init._with_saved_tokens = 'true';
          }

          const params = timeFiltersQueryParamFactory({ from, to, gte, init });

          if (routes && routes.length > 0) {
            routes.forEach((route) => { params.append('routes', route); });
          }

          appendTagsToParams(params, tags);

          const url = `${API_BASE_URL}/projects/${projectUuid}/routes/costs/summary/stream?${params.toString()}`;
          const subscription = eventSourceWithBackoff({
            url,
            onMessage: (parsed) => {
              updateCachedData(() => ({
                summary: parsed,
                isSseLoading: false,
                isSseError: false,
                isSseSuccess: true,
                sseErrorMessage: null,
              }));
            },
            onStreamError: () => {
              updateCachedData((draft) => {
                draft.isSseLoading = false;
                draft.isSseError = true;
                draft.isSseSuccess = false;
                draft.sseErrorMessage = 'Unable to stream costs summary';
              });
            },
          });

          await cacheEntryRemoved;
          subscription.close();
        } catch (error) {
          console.error(error);

          updateCachedData((draft) => {
            draft.isSseLoading = false;
            draft.isSseError = true;
            draft.isSseSuccess = false;
            draft.sseErrorMessage = error?.message ?? null;
          });
        }
      },
    }),

    getLimitsStream: builder.query({
      keepUnusedDataFor: 0,
      queryFn: () => ({ data: DEFAULT_LIMITS_STATE }),
      async onCacheEntryAdded(
        { projectUuid, routes, windowStatuses },
        { cacheDataLoaded, cacheEntryRemoved, updateCachedData },
      ) {
        try {
          await cacheDataLoaded;

          const init = {};
          const params = new URLSearchParams(init);

          if (routes && routes.length > 0) {
            routes.forEach((route) => { params.append('routes', route); });
          }

          if (windowStatuses && windowStatuses.length > 0) {
            windowStatuses.forEach((status) => { params.append('window_statuses', status); });
          }

          const url = `${API_BASE_URL}/projects/${projectUuid}/routes/limits/stream?${params.toString()}`;
          const subscription = eventSourceWithBackoff({
            url,
            onMessage: (parsed) => {
              updateCachedData(() => ({
                limits: parsed,
                isSseLoading: false,
                isSseError: false,
                isSseSuccess: true,
                sseErrorMessage: null,
              }));
            },
            onStreamError: () => {
              updateCachedData((draft) => {
                draft.isSseLoading = false;
                draft.isSseError = true;
                draft.isSseSuccess = false;
                draft.sseErrorMessage = 'Unable to stream limits';
              });
            },
          });

          await cacheEntryRemoved;
          subscription.close();
        } catch (error) {
          console.error(error);

          updateCachedData((draft) => {
            draft.isSseLoading = false;
            draft.isSseError = true;
            draft.isSseSuccess = false;
            draft.sseErrorMessage = error?.message ?? null;
          });
        }
      },
    }),

    getTokensChartStream: builder.query({
      keepUnusedDataFor: 0,
      queryFn: () => ({ data: DEFAULT_TOKENS_CHART_STATE }),
      async onCacheEntryAdded(
        {
          projectUuid, routes, tags, from, to, gte,
        },
        { cacheDataLoaded, cacheEntryRemoved, updateCachedData },
      ) {
        try {
          await cacheDataLoaded;

          const init = {};

          const params = timeFiltersQueryParamFactory({ from, to, gte, init });

          if (routes && routes.length > 0) {
            routes.forEach((route) => { params.append('routes', route); });
          }

          appendTagsToParams(params, tags);

          const url = `${API_BASE_URL}/projects/${projectUuid}/routes/tokens/stream?${params.toString()}`;
          const subscription = eventSourceWithBackoff({
            url,
            onMessage: (parsed) => {
              updateCachedData(() => ({
                chart: parsed,
                isSseLoading: false,
                isSseError: false,
                isSseSuccess: true,
                sseErrorMessage: null,
              }));
            },
            onStreamError: () => {
              updateCachedData((draft) => {
                draft.isSseLoading = false;
                draft.isSseError = true;
                draft.isSseSuccess = false;
                draft.sseErrorMessage = 'Unable to stream tokens';
              });
            },
          });

          await cacheEntryRemoved;
          subscription.close();
        } catch (error) {
          console.error(error);

          updateCachedData((draft) => {
            draft.isSseLoading = false;
            draft.isSseError = true;
            draft.isSseSuccess = false;
            draft.sseErrorMessage = error?.message ?? null;
          });
        }
      },
    }),

    getInvocationsChartStream: builder.query({
      keepUnusedDataFor: 0,
      queryFn: () => ({ data: DEFAULT_INVOCATIONS_CHART_STATE }),
      async onCacheEntryAdded(
        {
          projectUuid, routes, tags, from, to, gte,
        },
        { cacheDataLoaded, cacheEntryRemoved, updateCachedData },
      ) {
        try {
          await cacheDataLoaded;

          const init = {};

          const params = timeFiltersQueryParamFactory({ from, to, gte, init });

          if (routes && routes.length > 0) {
            routes.forEach((route) => { params.append('routes', route); });
          }

          appendTagsToParams(params, tags);

          const url = `${API_BASE_URL}/projects/${projectUuid}/routes/invocations/stream?${params.toString()}`;
          const subscription = eventSourceWithBackoff({
            url,
            onMessage: (parsed) => {
              updateCachedData(() => ({
                chart: parsed,
                isSseLoading: false,
                isSseError: false,
                isSseSuccess: true,
                sseErrorMessage: null,
              }));
            },
            onStreamError: () => {
              updateCachedData((draft) => {
                draft.isSseLoading = false;
                draft.isSseError = true;
                draft.isSseSuccess = false;
                draft.sseErrorMessage = 'Unable to stream invocations';
              });
            },
          });

          await cacheEntryRemoved;
          subscription.close();
        } catch (error) {
          console.error(error);

          updateCachedData((draft) => {
            draft.isSseLoading = false;
            draft.isSseError = true;
            draft.isSseSuccess = false;
            draft.sseErrorMessage = error?.message ?? null;
          });
        }
      },
    }),

    getCostsChartStream: builder.query({
      keepUnusedDataFor: 0,
      queryFn: () => ({ data: DEFAULT_COSTS_CHART_STATE }),
      async onCacheEntryAdded(
        {
          projectUuid, routes, tags, groupBy, from, to, gte,
        },
        { cacheDataLoaded, cacheEntryRemoved, updateCachedData },
      ) {
        try {
          await cacheDataLoaded;

          const init = { group_by: groupBy };

          const params = timeFiltersQueryParamFactory({ from, to, gte, init });

          if (routes && routes.length > 0) {
            routes.forEach((route) => { params.append('routes', route); });
          }

          appendTagsToParams(params, tags);

          const url = `${API_BASE_URL}/projects/${projectUuid}/routes/costs/stream?${params.toString()}`;
          const subscription = eventSourceWithBackoff({
            url,
            onMessage: (parsed) => {
              updateCachedData(() => ({
                chart: parsed,
                isSseLoading: false,
                isSseError: false,
                isSseSuccess: true,
                sseErrorMessage: null,
              }));
            },
            onStreamError: () => {
              updateCachedData((draft) => {
                draft.isSseLoading = false;
                draft.isSseError = true;
                draft.isSseSuccess = false;
                draft.sseErrorMessage = 'Unable to stream costs';
              });
            },
          });

          await cacheEntryRemoved;
          subscription.close();
        } catch (error) {
          console.error(error);

          updateCachedData((draft) => {
            draft.isSseLoading = false;
            draft.isSseError = true;
            draft.isSseSuccess = false;
            draft.sseErrorMessage = error?.message ?? null;
          });
        }
      },
    }),

    getMcpServersChartSse: builder.query({
      keepUnusedDataFor: 0,
      queryFn: () => ({ data: DEFAULT_MCP_SERVERS_CHART_STATE }),
      async onCacheEntryAdded(
        {
          projectUuid, routes, tags, groupBy, from, to, gte,
        },
        { cacheDataLoaded, cacheEntryRemoved, updateCachedData },
      ) {
        try {
          await cacheDataLoaded;

          const init = { group_by: groupBy };

          const params = timeFiltersQueryParamFactory({ from, to, gte, init });

          if (routes && routes.length > 0) {
            routes.forEach((route) => { params.append('routes', route); });
          }

          appendTagsToParams(params, tags);

          const url = `${API_BASE_URL}/projects/${projectUuid}/routes/mcp/servers/stream?${params.toString()}`;
          const subscription = eventSourceWithBackoff({
            url,
            onMessage: (parsed) => {
              updateCachedData(() => ({
                chart: parsed,
                isSseLoading: false,
                isSseError: false,
                isSseSuccess: true,
                sseErrorMessage: null,
              }));
            },
            onStreamError: () => {
              updateCachedData((draft) => {
                draft.isSseLoading = false;
                draft.isSseError = true;
                draft.isSseSuccess = false;
                draft.sseErrorMessage = 'Unable to stream MCP server invocations';
              });
            },
          });

          await cacheEntryRemoved;
          subscription.close();
        } catch (error) {
          console.error(error);

          updateCachedData((draft) => {
            draft.isSseLoading = false;
            draft.isSseError = true;
            draft.isSseSuccess = false;
            draft.sseErrorMessage = error?.message ?? null;
          });
        }
      },
    }),

    getMcpInvocationsByServiceStream: builder.query({
      keepUnusedDataFor: 0,
      queryFn: () => ({ data: DEFAULT_MCP_BY_SERVICE_STATE }),
      async onCacheEntryAdded(
        {
          projectUuid, serviceAlias, routes, tags, from, to, gte,
        },
        { cacheDataLoaded, cacheEntryRemoved, updateCachedData },
      ) {
        try {
          await cacheDataLoaded;

          const params = timeFiltersQueryParamFactory({ from, to, gte, init: {} });

          if (routes && routes.length > 0) {
            routes.forEach((route) => { params.append('routes', route); });
          }

          appendTagsToParams(params, tags);

          const url = `${API_BASE_URL}/projects/${projectUuid}/routes/mcp/servers/service/${encodeURIComponent(serviceAlias)}/stream?${params.toString()}`;
          const subscription = eventSourceWithBackoff({
            url,
            onMessage: (parsed) => {
              updateCachedData(() => ({
                chart: parsed,
                isSseLoading: false,
                isSseError: false,
                isSseSuccess: true,
                sseErrorMessage: null,
              }));
            },
            onStreamError: () => {
              updateCachedData((draft) => {
                draft.isSseLoading = false;
                draft.isSseError = true;
                draft.isSseSuccess = false;
                draft.sseErrorMessage = 'Unable to stream MCP invocations by service';
              });
            },
          });

          await cacheEntryRemoved;
          subscription.close();
        } catch (error) {
          console.error(error);

          updateCachedData((draft) => {
            draft.isSseLoading = false;
            draft.isSseError = true;
            draft.isSseSuccess = false;
            draft.sseErrorMessage = error?.message ?? null;
          });
        }
      },
    }),

    getMcpInvocationsByGroupStream: builder.query({
      keepUnusedDataFor: 0,
      queryFn: () => ({ data: DEFAULT_MCP_BY_GROUP_STATE }),
      async onCacheEntryAdded(
        {
          projectUuid, groupUuid, routes, tags, from, to, gte,
        },
        { cacheDataLoaded, cacheEntryRemoved, updateCachedData },
      ) {
        try {
          await cacheDataLoaded;

          const params = timeFiltersQueryParamFactory({ from, to, gte, init: {} });

          if (routes && routes.length > 0) {
            routes.forEach((route) => { params.append('routes', route); });
          }

          appendTagsToParams(params, tags);

          const url = `${API_BASE_URL}/projects/${projectUuid}/routes/mcp/servers/group/${encodeURIComponent(groupUuid)}/stream?${params.toString()}`;
          const subscription = eventSourceWithBackoff({
            url,
            onMessage: (parsed) => {
              updateCachedData(() => ({
                chart: parsed,
                isSseLoading: false,
                isSseError: false,
                isSseSuccess: true,
                sseErrorMessage: null,
              }));
            },
            onStreamError: () => {
              updateCachedData((draft) => {
                draft.isSseLoading = false;
                draft.isSseError = true;
                draft.isSseSuccess = false;
                draft.sseErrorMessage = 'Unable to stream MCP invocations by group';
              });
            },
          });

          await cacheEntryRemoved;
          subscription.close();
        } catch (error) {
          console.error(error);

          updateCachedData((draft) => {
            draft.isSseLoading = false;
            draft.isSseError = true;
            draft.isSseSuccess = false;
            draft.sseErrorMessage = error?.message ?? null;
          });
        }
      },
    }),

    getMcpInvocationsByKeyStream: builder.query({
      keepUnusedDataFor: 0,
      queryFn: () => ({ data: DEFAULT_MCP_BY_KEY_STATE }),
      async onCacheEntryAdded(
        {
          projectUuid, keyUuid, routes, tags, from, to, gte,
        },
        { cacheDataLoaded, cacheEntryRemoved, updateCachedData },
      ) {
        try {
          await cacheDataLoaded;

          const params = timeFiltersQueryParamFactory({ from, to, gte, init: {} });

          if (routes && routes.length > 0) {
            routes.forEach((route) => { params.append('routes', route); });
          }

          appendTagsToParams(params, tags);

          const url = `${API_BASE_URL}/projects/${projectUuid}/routes/mcp/servers/key/${encodeURIComponent(keyUuid)}/stream?${params.toString()}`;
          const subscription = eventSourceWithBackoff({
            url,
            onMessage: (parsed) => {
              updateCachedData(() => ({
                chart: parsed,
                isSseLoading: false,
                isSseError: false,
                isSseSuccess: true,
                sseErrorMessage: null,
              }));
            },
            onStreamError: () => {
              updateCachedData((draft) => {
                draft.isSseLoading = false;
                draft.isSseError = true;
                draft.isSseSuccess = false;
                draft.sseErrorMessage = 'Unable to stream MCP invocations by key';
              });
            },
          });

          await cacheEntryRemoved;
          subscription.close();
        } catch (error) {
          console.error(error);

          updateCachedData((draft) => {
            draft.isSseLoading = false;
            draft.isSseError = true;
            draft.isSseSuccess = false;
            draft.sseErrorMessage = error?.message ?? null;
          });
        }
      },
    }),

    getCostsByModelStream: builder.query({
      keepUnusedDataFor: 0,
      queryFn: () => ({ data: DEFAULT_COSTS_BY_MODEL_STATE }),
      async onCacheEntryAdded(
        {
          projectUuid, modelId, routes, tags, from, to, gte,
        },
        { cacheDataLoaded, cacheEntryRemoved, updateCachedData },
      ) {
        try {
          await cacheDataLoaded;

          const params = timeFiltersQueryParamFactory({ from, to, gte, init: {} });

          if (routes && routes.length > 0) {
            routes.forEach((route) => { params.append('routes', route); });
          }

          appendTagsToParams(params, tags);

          const url = `${API_BASE_URL}/projects/${projectUuid}/routes/costs/model/${encodeURIComponent(modelId)}/stream?${params.toString()}`;
          const subscription = eventSourceWithBackoff({
            url,
            onMessage: (parsed) => {
              updateCachedData(() => ({
                chart: parsed,
                isSseLoading: false,
                isSseError: false,
                isSseSuccess: true,
                sseErrorMessage: null,
              }));
            },
            onStreamError: () => {
              updateCachedData((draft) => {
                draft.isSseLoading = false;
                draft.isSseError = true;
                draft.isSseSuccess = false;
                draft.sseErrorMessage = 'Unable to stream costs by model';
              });
            },
          });

          await cacheEntryRemoved;
          subscription.close();
        } catch (error) {
          console.error(error);

          updateCachedData((draft) => {
            draft.isSseLoading = false;
            draft.isSseError = true;
            draft.isSseSuccess = false;
            draft.sseErrorMessage = error?.message ?? null;
          });
        }
      },
    }),

    getCostsByGroupStream: builder.query({
      keepUnusedDataFor: 0,
      queryFn: () => ({ data: DEFAULT_COSTS_BY_GROUP_STATE }),
      async onCacheEntryAdded(
        {
          projectUuid, groupUuid, routes, tags, from, to, gte,
        },
        { cacheDataLoaded, cacheEntryRemoved, updateCachedData },
      ) {
        try {
          await cacheDataLoaded;

          const params = timeFiltersQueryParamFactory({ from, to, gte, init: {} });

          if (routes && routes.length > 0) {
            routes.forEach((route) => { params.append('routes', route); });
          }

          appendTagsToParams(params, tags);

          const url = `${API_BASE_URL}/projects/${projectUuid}/routes/costs/group/${encodeURIComponent(groupUuid)}/stream?${params.toString()}`;
          const subscription = eventSourceWithBackoff({
            url,
            onMessage: (parsed) => {
              updateCachedData(() => ({
                chart: parsed,
                isSseLoading: false,
                isSseError: false,
                isSseSuccess: true,
                sseErrorMessage: null,
              }));
            },
            onStreamError: () => {
              updateCachedData((draft) => {
                draft.isSseLoading = false;
                draft.isSseError = true;
                draft.isSseSuccess = false;
                draft.sseErrorMessage = 'Unable to stream costs by group';
              });
            },
          });

          await cacheEntryRemoved;
          subscription.close();
        } catch (error) {
          console.error(error);

          updateCachedData((draft) => {
            draft.isSseLoading = false;
            draft.isSseError = true;
            draft.isSseSuccess = false;
            draft.sseErrorMessage = error?.message ?? null;
          });
        }
      },
    }),

    getCostsByKeyStream: builder.query({
      keepUnusedDataFor: 0,
      queryFn: () => ({ data: DEFAULT_COSTS_BY_KEY_STATE }),
      async onCacheEntryAdded(
        {
          projectUuid, keyUuid, routes, tags, from, to, gte,
        },
        { cacheDataLoaded, cacheEntryRemoved, updateCachedData },
      ) {
        try {
          await cacheDataLoaded;

          const params = timeFiltersQueryParamFactory({ from, to, gte, init: {} });

          if (routes && routes.length > 0) {
            routes.forEach((route) => { params.append('routes', route); });
          }

          appendTagsToParams(params, tags);

          const url = `${API_BASE_URL}/projects/${projectUuid}/routes/costs/key/${encodeURIComponent(keyUuid)}/stream?${params.toString()}`;
          const subscription = eventSourceWithBackoff({
            url,
            onMessage: (parsed) => {
              updateCachedData(() => ({
                chart: parsed,
                isSseLoading: false,
                isSseError: false,
                isSseSuccess: true,
                sseErrorMessage: null,
              }));
            },
            onStreamError: () => {
              updateCachedData((draft) => {
                draft.isSseLoading = false;
                draft.isSseError = true;
                draft.isSseSuccess = false;
                draft.sseErrorMessage = 'Unable to stream costs by key';
              });
            },
          });

          await cacheEntryRemoved;
          subscription.close();
        } catch (error) {
          console.error(error);

          updateCachedData((draft) => {
            draft.isSseLoading = false;
            draft.isSseError = true;
            draft.isSseSuccess = false;
            draft.sseErrorMessage = error?.message ?? null;
          });
        }
      },
    }),

    getMcpKeyUsage: builder.query({
      query: ({
        projectUuid, routes, tags, from, to, gte, page, limit,
      }) => {
        const init = {};

        const params = timeFiltersQueryParamFactory({ from, to, gte, init });

        if (routes && routes.length > 0) {
          routes.forEach((route) => { params.append('routes', route); });
        }

        appendTagsToParams(params, tags);

        if (page !== undefined) {
          params.append('_page', page);
        }

        if (limit !== undefined) {
          params.append('_limit', limit);
        }

        return { url: `/projects/${projectUuid}/usage/mcp/keys?${params.toString()}` };
      },
    }),

    getA2aAgentsChartSse: builder.query({
      keepUnusedDataFor: 0,
      queryFn: () => ({ data: DEFAULT_A2A_AGENTS_CHART_STATE }),
      async onCacheEntryAdded(
        {
          projectUuid, routes, tags, groupBy, from, to, gte,
        },
        { cacheDataLoaded, cacheEntryRemoved, updateCachedData },
      ) {
        try {
          await cacheDataLoaded;

          const init = { group_by: groupBy };

          const params = timeFiltersQueryParamFactory({ from, to, gte, init });

          if (routes && routes.length > 0) {
            routes.forEach((route) => { params.append('routes', route); });
          }

          appendTagsToParams(params, tags);

          const url = `${API_BASE_URL}/projects/${projectUuid}/routes/a2a/agents/stream?${params.toString()}`;
          const subscription = eventSourceWithBackoff({
            url,
            onMessage: (parsed) => {
              updateCachedData(() => ({
                chart: parsed,
                isSseLoading: false,
                isSseError: false,
                isSseSuccess: true,
                sseErrorMessage: null,
              }));
            },
            onStreamError: () => {
              updateCachedData((draft) => {
                draft.isSseLoading = false;
                draft.isSseError = true;
                draft.isSseSuccess = false;
                draft.sseErrorMessage = 'Unable to stream A2A agent invocations';
              });
            },
          });

          await cacheEntryRemoved;
          subscription.close();
        } catch (error) {
          console.error(error);

          updateCachedData((draft) => {
            draft.isSseLoading = false;
            draft.isSseError = true;
            draft.isSseSuccess = false;
            draft.sseErrorMessage = error?.message ?? null;
          });
        }
      },
    }),

    getA2aInvocationsByAgentStream: builder.query({
      keepUnusedDataFor: 0,
      queryFn: () => ({ data: DEFAULT_A2A_BY_AGENT_STATE }),
      async onCacheEntryAdded(
        {
          projectUuid, agentAlias, routes, tags, from, to, gte,
        },
        { cacheDataLoaded, cacheEntryRemoved, updateCachedData },
      ) {
        try {
          await cacheDataLoaded;

          const params = timeFiltersQueryParamFactory({ from, to, gte, init: {} });

          if (routes && routes.length > 0) {
            routes.forEach((route) => { params.append('routes', route); });
          }

          appendTagsToParams(params, tags);

          const url = `${API_BASE_URL}/projects/${projectUuid}/routes/a2a/agents/agent/${encodeURIComponent(agentAlias)}/stream?${params.toString()}`;
          const subscription = eventSourceWithBackoff({
            url,
            onMessage: (parsed) => {
              updateCachedData(() => ({
                chart: parsed,
                isSseLoading: false,
                isSseError: false,
                isSseSuccess: true,
                sseErrorMessage: null,
              }));
            },
            onStreamError: () => {
              updateCachedData((draft) => {
                draft.isSseLoading = false;
                draft.isSseError = true;
                draft.isSseSuccess = false;
                draft.sseErrorMessage = 'Unable to stream A2A invocations by agent';
              });
            },
          });

          await cacheEntryRemoved;
          subscription.close();
        } catch (error) {
          console.error(error);

          updateCachedData((draft) => {
            draft.isSseLoading = false;
            draft.isSseError = true;
            draft.isSseSuccess = false;
            draft.sseErrorMessage = error?.message ?? null;
          });
        }
      },
    }),

    getA2aInvocationsByGroupStream: builder.query({
      keepUnusedDataFor: 0,
      queryFn: () => ({ data: DEFAULT_A2A_BY_GROUP_STATE }),
      async onCacheEntryAdded(
        {
          projectUuid, groupUuid, routes, tags, from, to, gte,
        },
        { cacheDataLoaded, cacheEntryRemoved, updateCachedData },
      ) {
        try {
          await cacheDataLoaded;

          const params = timeFiltersQueryParamFactory({ from, to, gte, init: {} });

          if (routes && routes.length > 0) {
            routes.forEach((route) => { params.append('routes', route); });
          }

          appendTagsToParams(params, tags);

          const url = `${API_BASE_URL}/projects/${projectUuid}/routes/a2a/agents/group/${encodeURIComponent(groupUuid)}/stream?${params.toString()}`;
          const subscription = eventSourceWithBackoff({
            url,
            onMessage: (parsed) => {
              updateCachedData(() => ({
                chart: parsed,
                isSseLoading: false,
                isSseError: false,
                isSseSuccess: true,
                sseErrorMessage: null,
              }));
            },
            onStreamError: () => {
              updateCachedData((draft) => {
                draft.isSseLoading = false;
                draft.isSseError = true;
                draft.isSseSuccess = false;
                draft.sseErrorMessage = 'Unable to stream A2A invocations by group';
              });
            },
          });

          await cacheEntryRemoved;
          subscription.close();
        } catch (error) {
          console.error(error);

          updateCachedData((draft) => {
            draft.isSseLoading = false;
            draft.isSseError = true;
            draft.isSseSuccess = false;
            draft.sseErrorMessage = error?.message ?? null;
          });
        }
      },
    }),

    getA2aInvocationsByKeyStream: builder.query({
      keepUnusedDataFor: 0,
      queryFn: () => ({ data: DEFAULT_A2A_BY_KEY_STATE }),
      async onCacheEntryAdded(
        {
          projectUuid, keyUuid, routes, tags, from, to, gte,
        },
        { cacheDataLoaded, cacheEntryRemoved, updateCachedData },
      ) {
        try {
          await cacheDataLoaded;

          const params = timeFiltersQueryParamFactory({ from, to, gte, init: {} });

          if (routes && routes.length > 0) {
            routes.forEach((route) => { params.append('routes', route); });
          }

          appendTagsToParams(params, tags);

          const url = `${API_BASE_URL}/projects/${projectUuid}/routes/a2a/agents/key/${encodeURIComponent(keyUuid)}/stream?${params.toString()}`;
          const subscription = eventSourceWithBackoff({
            url,
            onMessage: (parsed) => {
              updateCachedData(() => ({
                chart: parsed,
                isSseLoading: false,
                isSseError: false,
                isSseSuccess: true,
                sseErrorMessage: null,
              }));
            },
            onStreamError: () => {
              updateCachedData((draft) => {
                draft.isSseLoading = false;
                draft.isSseError = true;
                draft.isSseSuccess = false;
                draft.sseErrorMessage = 'Unable to stream A2A invocations by key';
              });
            },
          });

          await cacheEntryRemoved;
          subscription.close();
        } catch (error) {
          console.error(error);

          updateCachedData((draft) => {
            draft.isSseLoading = false;
            draft.isSseError = true;
            draft.isSseSuccess = false;
            draft.sseErrorMessage = error?.message ?? null;
          });
        }
      },
    }),

    getA2aKeyUsage: builder.query({
      query: ({
        projectUuid, routes, tags, from, to, gte, page, limit,
      }) => {
        const init = {};

        const params = timeFiltersQueryParamFactory({ from, to, gte, init });

        if (routes && routes.length > 0) {
          routes.forEach((route) => { params.append('routes', route); });
        }

        appendTagsToParams(params, tags);

        if (page !== undefined) {
          params.append('_page', page);
        }

        if (limit !== undefined) {
          params.append('_limit', limit);
        }

        return { url: `/projects/${projectUuid}/usage/a2a/keys?${params.toString()}` };
      },
    }),

    getCostsModelBreakdown: builder.query({
      query: ({
        projectUuid, entityId, timestamp, granularity, routes, tags,
      }) => {
        const params = new URLSearchParams({ timestamp, granularity });

        if (routes && routes.length > 0) {
          routes.forEach((route) => { params.append('routes', route); });
        }

        appendTagsToParams(params, tags);

        return { url: `/projects/${projectUuid}/routes/costs/model/${encodeURIComponent(entityId)}/breakdown?${params.toString()}` };
      },
    }),

    getCostsGroupBreakdown: builder.query({
      query: ({
        projectUuid, entityId, timestamp, granularity, routes, tags,
      }) => {
        const params = new URLSearchParams({ timestamp, granularity });

        if (routes && routes.length > 0) {
          routes.forEach((route) => { params.append('routes', route); });
        }

        appendTagsToParams(params, tags);

        return { url: `/projects/${projectUuid}/routes/costs/group/${encodeURIComponent(entityId)}/breakdown?${params.toString()}` };
      },
    }),

    getCostsKeyBreakdown: builder.query({
      query: ({
        projectUuid, entityId, timestamp, granularity, routes, tags,
      }) => {
        const params = new URLSearchParams({ timestamp, granularity });

        if (routes && routes.length > 0) {
          routes.forEach((route) => { params.append('routes', route); });
        }

        appendTagsToParams(params, tags);

        return { url: `/projects/${projectUuid}/routes/costs/key/${encodeURIComponent(entityId)}/breakdown?${params.toString()}` };
      },
    }),
  }),
});

export const {
  useGetCostsSummaryStreamQuery,
  useGetTokensChartStreamQuery,
  useGetInvocationsChartStreamQuery,
  useGetLimitsStreamQuery,
  useGetCostsChartStreamQuery,
  useGetMcpServersChartSseQuery,
  useGetMcpInvocationsByServiceStreamQuery,
  useGetMcpInvocationsByGroupStreamQuery,
  useGetMcpInvocationsByKeyStreamQuery,
  useGetMcpKeyUsageQuery,
  useGetA2aAgentsChartSseQuery,
  useGetA2aInvocationsByAgentStreamQuery,
  useGetA2aInvocationsByGroupStreamQuery,
  useGetA2aInvocationsByKeyStreamQuery,
  useGetA2aKeyUsageQuery,
  useGetCostsByModelStreamQuery,
  useGetCostsByGroupStreamQuery,
  useGetCostsByKeyStreamQuery,
  useLazyGetCostsModelBreakdownQuery,
  useLazyGetCostsGroupBreakdownQuery,
  useLazyGetCostsKeyBreakdownQuery,
} = usageApiSlice;
