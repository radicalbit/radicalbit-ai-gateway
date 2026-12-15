import { API_TAGS, apiService } from '@Src/store/apis';

export const a2aApiSlice = apiService.injectEndpoints({
  endpoints: (builder) => ({
    getA2aAgents: builder.query({
      providesTags: () => [API_TAGS.ROUTES],
      query: ({ projectUuid }) => ({
        url: `/projects/${projectUuid}/a2a/agents`,
        method: 'get',
      }),
    }),

    getA2aTasks: builder.query({
      providesTags: () => [API_TAGS.TRACING],
      query: ({
        projectUuid, routes, agent, state, page, limit,
      }) => {
        const params = new URLSearchParams();

        routes.forEach((route) => {
          params.append('routes', route);
        });

        if (agent) {
          params.append('agent', agent);
        }

        if (state) {
          params.append('state', state);
        }

        params.append('_page', page);
        params.append('_limit', limit);

        return ({
          url: `/projects/${projectUuid}/a2a/tasks?${params.toString()}`,
          method: 'get',
        });
      },
    }),

    getA2aRefusedCalls: builder.query({
      providesTags: () => [API_TAGS.TRACING],
      query: ({ projectUuid, routes, agent, page, limit }) => {
        const params = new URLSearchParams();

        routes.forEach((route) => {
          params.append('routes', route);
        });

        if (agent) {
          params.append('agent', agent);
        }

        params.append('_page', page);
        params.append('_limit', limit);

        return ({
          url: `/projects/${projectUuid}/a2a/refused-calls?${params.toString()}`,
          method: 'get',
        });
      },
    }),

    getA2aTaskById: builder.query({
      providesTags: () => [API_TAGS.TRACING],
      query: ({ projectUuid, routeName, agentAlias, taskId }) => ({
        url: `/projects/${projectUuid}/a2a/tasks/${encodeURIComponent(routeName)}/${encodeURIComponent(agentAlias)}/${encodeURIComponent(taskId)}`,
        method: 'get',
      }),
    }),
  }),
});

export const { useGetA2aAgentsQuery,
  useGetA2aRefusedCallsQuery,
  useGetA2aTaskByIdQuery,
  useGetA2aTasksQuery } = a2aApiSlice;
